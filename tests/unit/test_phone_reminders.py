"""Phone reminders: scheduled on ntfy so they arrive even when the laptop is off."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from maira.core.domain.value_objects import AutomationActionType, AutomationRecurrence, TaskStatus
from maira.infrastructure.notifications.ntfy import NtfyClient, PushResult, is_valid_topic, new_topic
from maira.infrastructure.persistence.sqlite.connection import SqliteStorage
from maira.infrastructure.persistence.sqlite.migrations import apply_migrations
from maira.infrastructure.persistence.sqlite.repositories import (
  AutomationRepository,
  NoteRepository,
  TaskRepository,
)
from maira.modules.automation.executor import AutomationExecutor
from maira.modules.automation.parser import LOCAL_TZ
from maira.modules.automation.service import AutomationService
from maira.modules.notifications.phone import (
  MODE_ALWAYS,
  PhoneConfig,
  PhoneMirroredAutomation,
  PhonePushStore,
  PhoneReminderSync,
)
from maira.modules.planner.reminders import LinkedPlanner
from maira.modules.planner.service import PlannerService

NOW = datetime(2026, 9, 24, 10, 0, tzinfo=timezone.utc)


class FakeClient:
  """Records what would be sent to ntfy; can be told to fail."""

  def __init__(self, server: str, topic: str, log: list) -> None:
    self.server, self.topic, self.log = server, topic, log
    self.fail = False

  def publish(self, title, message, *, at=None, sequence_id=None, **_kw) -> PushResult:
    if self.fail:
      return PushResult(False, "offline")
    self.log.append(("publish", self.topic, sequence_id, title, message, at))
    return PushResult(True)

  def cancel(self, sequence_id) -> PushResult:
    if self.fail:
      return PushResult(False, "offline")
    self.log.append(("cancel", self.topic, sequence_id))
    return PushResult(True)

  def close(self) -> None:
    pass


class Clock:
  def __init__(self, now: datetime) -> None:
    self.now = now

  def __call__(self) -> datetime:
    return self.now


@pytest.fixture
def storage(tmp_path):
  storage = SqliteStorage(tmp_path / "phone.db")
  apply_migrations(storage)
  yield storage
  storage.close()


@pytest.fixture
def env(storage):
  clock = Clock(NOW)
  log: list = []
  clients: dict = {}

  def factory(server, topic, _token):
    clients[topic] = FakeClient(server, topic, log)
    return clients[topic]

  mirrored = PhoneMirroredAutomation(AutomationService(AutomationRepository(storage)))
  sync = PhoneReminderSync(
    mirrored,
    PhonePushStore(storage),
    PhoneConfig(enabled=True, topic="ultron-test"),
    client_factory=factory,
    local_tz=LOCAL_TZ,
    clock=clock,
  )
  mirrored.attach(sync)
  return mirrored, sync, clock, log, clients


def _reminder(automation, minutes: int, text: str = "Call mom", **kwargs):
  return automation.create(
    text, text, NOW + timedelta(minutes=minutes),
    action_type=AutomationActionType.NOTIFY,
    action_payload=json.dumps({"message": text}),
    **kwargs,
  )


def _kinds(log):
  return [entry[0] for entry in log]


def test_reminder_is_scheduled_on_the_phone_after_the_due_time(env) -> None:
  automation, sync, _clock, log, _ = env
  _reminder(automation, 60)
  report = sync.sync()
  assert report.scheduled == 1
  kind, topic, seq, title, message, at = log[0]
  assert (kind, topic, title) == ("publish", "ultron-test", "Call mom")
  # backup mode: the phone rings 2 minutes after the laptop would have.
  assert at == NOW + timedelta(minutes=62)
  assert "⏰" in message and seq.startswith("ultron-")
  # Nothing changed: a second sync sends nothing.
  assert sync.sync().changed is False
  assert len(log) == 1


def test_laptop_showing_the_reminder_cancels_the_phone_push(env) -> None:
  automation, sync, clock, log, _ = env
  job = _reminder(automation, 5)
  sync.sync()
  clock.now = NOW + timedelta(minutes=5, seconds=10)
  AutomationExecutor(automation, on_reminder=lambda *_: None).run(job)  # the laptop fires it
  report = sync.sync()
  assert report.cancelled == 1
  assert log[-1][0] == "cancel" and log[-1][2] == log[0][2]


def test_laptop_off_at_due_time_leaves_the_phone_push_alone(env) -> None:
  automation, sync, clock, log, _ = env
  _reminder(automation, 5)
  sync.sync()
  # Ultron is next running long after the phone push went out.
  clock.now = NOW + timedelta(hours=3)
  sync.sync()
  assert _kinds(log) == ["publish"]
  assert sync.scheduled_count() == 0


def test_always_mode_rings_at_the_due_time_and_keeps_it(env) -> None:
  automation, sync, clock, log, _ = env
  sync.update(mode=MODE_ALWAYS)
  job = _reminder(automation, 5)
  sync.sync()
  assert log[0][5] == NOW + timedelta(minutes=5)
  clock.now = NOW + timedelta(minutes=5, seconds=1)
  AutomationExecutor(automation, on_reminder=lambda *_: None).run(job)
  sync.sync()
  assert _kinds(log) == ["publish"]


def test_deleting_or_finishing_cancels(env, storage) -> None:
  automation, sync, _clock, log, _ = env
  planner = LinkedPlanner(
    PlannerService(TaskRepository(storage), NoteRepository(storage)), automation, clock=lambda: NOW
  )
  task = planner.add_task("Pay bill", due_at=NOW + timedelta(hours=2))
  other = _reminder(automation, 30, "Drink water")
  sync.sync()
  assert _kinds(log) == ["publish", "publish"]
  planner.set_task_status(task.id, TaskStatus.DONE)
  automation.delete(other.id)
  assert sync.sync().cancelled == 2


def test_snooze_and_reschedule_move_the_phone_push(env) -> None:
  automation, sync, _clock, log, _ = env
  job = _reminder(automation, 30)
  sync.sync()
  automation.set_enabled(job.id, False)
  assert sync.sync().cancelled == 1
  automation.set_enabled(job.id, True)
  assert sync.sync().scheduled == 1


def test_daily_reminder_schedules_every_day_within_three_days(env) -> None:
  automation, sync, _clock, log, _ = env
  _reminder(automation, 60, "Gym", recurrence=AutomationRecurrence.DAILY)
  sync.sync()
  times = [entry[5] for entry in log]
  assert times == [NOW + timedelta(days=d, minutes=62) for d in range(3)]


def test_far_reminder_waits_until_the_server_can_hold_it(env) -> None:
  automation, sync, clock, log, _ = env
  _reminder(automation, 5 * 24 * 60, "Renew passport")
  sync.sync()
  assert log == []
  clock.now = NOW + timedelta(days=3)
  sync.sync()
  assert _kinds(log) == ["publish"]


def test_offline_is_retried_later(env) -> None:
  automation, sync, _clock, log, clients = env
  _reminder(automation, 60)
  sync.sync()  # creates the client
  automation.delete(automation.list_jobs()[0].id)
  clients["ultron-test"].fail = True
  report = sync.sync()
  assert report.errors and sync.status()[0] is False
  clients["ultron-test"].fail = False
  assert sync.sync().cancelled == 1
  assert sync.status()[0] is True


def test_turning_off_or_changing_topic_moves_everything(env) -> None:
  automation, sync, _clock, log, _ = env
  _reminder(automation, 60)
  sync.sync()
  sync.update(topic="ultron-new")
  report = sync.sync()
  assert (report.cancelled, report.scheduled) == (1, 1)
  assert log[-2][:2] == ("cancel", "ultron-test")
  assert log[-1][:2] == ("publish", "ultron-new")
  sync.update(enabled=False)
  assert sync.sync().cancelled == 1
  assert sync.status() == (False, "off — Settings → Phone reminders")


def test_editing_text_replaces_the_scheduled_message(env, storage) -> None:
  automation, sync, _clock, log, _ = env
  job = _reminder(automation, 60)
  sync.sync()
  storage.execute("UPDATE automations SET title = 'Call papa' WHERE id = ?", (job.id,))
  report = sync.sync()
  assert report.replaced == 1
  assert log[-1][2] == log[0][2]  # same sequence id → ntfy replaces it


def test_only_reminders_go_to_the_phone(env) -> None:
  automation, sync, _clock, log, _ = env
  automation.create("Open YouTube", "open", NOW + timedelta(minutes=10),
                    action_type=AutomationActionType.OPEN_URL, action_payload='{"url": "https://youtube.com"}')
  assert sync.sync().scheduled == 0


def test_mirrored_automation_requests_a_sync_on_every_change(storage) -> None:
  calls = []

  class Spy:
    def request_sync(self):
      calls.append(1)

  mirrored = PhoneMirroredAutomation(AutomationService(AutomationRepository(storage)), Spy())
  job = _reminder(mirrored, 10)
  mirrored.set_enabled(job.id, False)
  mirrored.cancel(job.id)
  mirrored.mark_ran(job.id, ok=True)
  mirrored.delete(job.id)
  assert len(calls) == 5
  assert mirrored.next_run_after(job) is None  # extra methods still reach the service


# --- the ntfy client itself (HTTP mocked) ------------------------------------------------

def test_ntfy_client_sends_json_with_delay_and_cancels_by_sequence_id() -> None:
  seen = []

  def handler(request: httpx.Request) -> httpx.Response:
    seen.append(request)
    return httpx.Response(200, json={"id": "abc"})

  client = NtfyClient("https://ntfy.example/", "ultron-abc", token="tk_1",
                      transport=httpx.MockTransport(handler))
  at = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
  assert client.publish("दवाई", "लेनी है", at=at, sequence_id="ultron-1-2").ok
  body = json.loads(seen[0].content)
  assert str(seen[0].url) == "https://ntfy.example"
  assert body["topic"] == "ultron-abc" and body["title"] == "दवाई"
  assert body["delay"] == str(int(at.timestamp())) and body["sequence_id"] == "ultron-1-2"
  assert seen[0].headers["Authorization"] == "Bearer tk_1"
  assert client.cancel("ultron-1-2").ok
  assert seen[1].method == "DELETE" and str(seen[1].url) == "https://ntfy.example/ultron-abc/ultron-1-2"


def test_ntfy_client_reports_errors() -> None:
  def refuse(_request):
    return httpx.Response(400, json={"error": "invalid delay"})

  client = NtfyClient("https://ntfy.example", "ultron-abc", transport=httpx.MockTransport(refuse))
  result = client.publish("x", "y")
  assert not result.ok and "invalid delay" in result.detail

  def down(_request):
    raise httpx.ConnectError("no route")

  offline = NtfyClient("https://ntfy.example", "ultron-abc", transport=httpx.MockTransport(down))
  assert not offline.publish("x", "y").ok
  assert NtfyClient("https://ntfy.example", "").publish("x", "y").detail == "phone not set up"


def test_new_topics_are_private_and_valid() -> None:
  first, second = new_topic(), new_topic()
  assert first != second and is_valid_topic(first) and len(first) > 20
  assert not is_valid_topic("has space") and not is_valid_topic("")


def test_reminder_typed_in_chat_reaches_the_phone(env, storage) -> None:
  from maira.core.bus.event_bus import EventBus  # noqa: PLC0415
  from maira.infrastructure.persistence.sqlite.repositories import ConversationRepository  # noqa: PLC0415
  from maira.modules.brain.service import BrainService  # noqa: PLC0415
  from tests.unit.test_brain_service import FakeLLM  # noqa: PLC0415

  automation, sync, clock, log, _ = env
  clock.now = datetime.now(timezone.utc)  # the chat parser uses the real clock
  brain = BrainService(FakeLLM(), EventBus(), ConversationRepository(storage), automation=automation)
  brain.send_message("remind me in 30 minutes to take medicine")
  sync.sync()
  assert _kinds(log) == ["publish"]
  assert "medicine" in log[0][3].lower() or "medicine" in log[0][4].lower()
