"""Phone reminders that still arrive when the laptop is off.

Every reminder (chat "remind me…", a timed task, a snooze) is also scheduled on
an ntfy push server, which delivers it to the ntfy app on the phone at the due
time — whether or not Ultron or the PC is running then.

Two modes:

- ``backup`` (default): the phone push is set a little *after* the due time
  (``grace_minutes``). If Ultron shows the reminder on the laptop first, it
  cancels the phone push, so the phone only rings when the laptop could not
  (off, asleep, Ultron closed).
- ``always``: the phone is reminded at the due time as well as the laptop.

How it stays correct: ``PhoneReminderSync.sync()`` compares the reminders that
should be on the phone with the ones already scheduled there (``phone_pushes``
table) and schedules, replaces or cancels the difference. It runs after every
reminder change (``PhoneMirroredAutomation`` wraps the automation service) and
every few minutes, so failed requests are retried and reminders further out
than the server allows (3 days on ntfy.sh) are sent once they come into range.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from loguru import logger

from maira.core.domain.entities import AutomationJob
from maira.core.domain.value_objects import (
  AutomationActionType,
  AutomationRecurrence,
)
from maira.core.interfaces.automation import Automation
from maira.core.interfaces.storage import Storage
from maira.infrastructure.notifications.ntfy import DEFAULT_SERVER, NtfyClient, PushResult

MODE_BACKUP = "backup"
MODE_ALWAYS = "always"
# ntfy.sh refuses delays under 10 s; leave room for the request itself.
MIN_LEAD = timedelta(seconds=20)
SYNC_EVERY = timedelta(minutes=5)

Clock = Callable[[], datetime]
ClientFactory = Callable[[str, str, str], NtfyClient]  # server, topic, token


def _utc_now() -> datetime:
  return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
  return value.astimezone(timezone.utc).isoformat()


def _from_iso(value: str) -> datetime:
  parsed = datetime.fromisoformat(value)
  return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class PhoneConfig:
  enabled: bool = False
  server: str = DEFAULT_SERVER
  topic: str = ""
  token: str = ""
  mode: str = MODE_BACKUP
  grace_minutes: int = 2
  max_ahead_hours: int = 71  # ntfy.sh keeps scheduled messages up to 3 days

  @property
  def target(self) -> str:
    return f"{self.server.strip().rstrip('/')}|{self.topic.strip()}"

  @property
  def ready(self) -> bool:
    return self.enabled and bool(self.topic.strip())


@dataclass(frozen=True)
class PlannedPush:
  sequence_id: str
  job_id: str
  due_at: datetime
  push_at: datetime
  title: str
  message: str

  @property
  def fingerprint(self) -> str:
    raw = f"{self.title}\n{self.message}\n{_iso(self.push_at)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class ScheduledPush:
  sequence_id: str
  job_id: str
  due_at: datetime
  push_at: datetime
  fingerprint: str
  target: str


@dataclass
class SyncReport:
  scheduled: int = 0
  replaced: int = 0
  cancelled: int = 0
  errors: list[str] = field(default_factory=list)

  @property
  def changed(self) -> bool:
    return bool(self.scheduled or self.replaced or self.cancelled)


class PhonePushStore:
  def __init__(self, storage: Storage) -> None:
    self._storage = storage

  def all(self) -> list[ScheduledPush]:
    rows = self._storage.fetchall(
      "SELECT sequence_id, job_id, due_at, push_at, fingerprint, target FROM phone_pushes"
    )
    return [
      ScheduledPush(row[0], row[1], _from_iso(row[2]), _from_iso(row[3]), row[4], row[5])
      for row in rows
    ]

  def save(self, push: PlannedPush, target: str, now: datetime) -> None:
    self._storage.execute(
      """
      INSERT INTO phone_pushes (sequence_id, job_id, due_at, push_at, fingerprint, target, created_at)
      VALUES (?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(sequence_id) DO UPDATE SET
        job_id = excluded.job_id, due_at = excluded.due_at, push_at = excluded.push_at,
        fingerprint = excluded.fingerprint, target = excluded.target
      """,
      (push.sequence_id, push.job_id, _iso(push.due_at), _iso(push.push_at),
       push.fingerprint, target, _iso(now)),
    )

  def remove(self, sequence_id: str) -> None:
    self._storage.execute("DELETE FROM phone_pushes WHERE sequence_id = ?", (sequence_id,))


def _default_client(server: str, topic: str, token: str) -> NtfyClient:
  return NtfyClient(server, topic, token=token)


def _message_of(job: AutomationJob) -> str:
  try:
    payload = json.loads(job.action_payload or "{}")
  except json.JSONDecodeError:
    payload = {}
  text = payload.get("message") if isinstance(payload, dict) else None
  return str(text or job.instruction or job.title).strip()


def _step(job: AutomationJob) -> timedelta | None:
  if job.recurrence == AutomationRecurrence.DAILY:
    return timedelta(days=1)
  if job.recurrence == AutomationRecurrence.WEEKLY:
    return timedelta(weeks=1)
  return None


class PhoneReminderSync:
  def __init__(
    self,
    automation: Automation,
    store: PhonePushStore,
    config: PhoneConfig,
    *,
    client_factory: ClientFactory = _default_client,
    local_tz: Any = None,
    clock: Clock = _utc_now,
  ) -> None:
    self._automation = automation
    self._store = store
    self._config = config
    self._client_factory = client_factory
    self._local_tz = local_tz
    self._clock = clock
    self._clients: dict[tuple[str, str, str], NtfyClient] = {}
    self._sync_lock = threading.Lock()
    self._wake = threading.Event()
    self._stop = threading.Event()
    self._thread: threading.Thread | None = None
    self.last_sync_at: datetime | None = None
    self.last_error: str = ""
    self.last_report = SyncReport()

  # --- configuration --------------------------------------------------------------

  @property
  def config(self) -> PhoneConfig:
    return self._config

  def update(self, **changes: Any) -> None:
    """Apply a Settings change at once (e.g. topic or mode) and resync."""
    allowed = {k: v for k, v in changes.items() if hasattr(self._config, k)}
    self._config = replace(self._config, **allowed)
    self.request_sync()

  # --- background loop ------------------------------------------------------------

  def start(self) -> None:
    if self._thread is not None:
      return
    self._thread = threading.Thread(target=self._loop, name="ultron-phone-sync", daemon=True)
    self._thread.start()
    self.request_sync()

  def stop(self) -> None:
    self._stop.set()
    self._wake.set()
    if self._thread is not None:
      self._thread.join(timeout=5)
      self._thread = None
    for client in self._clients.values():
      client.close()
    self._clients.clear()

  def request_sync(self) -> None:
    """Ask the background thread to sync soon (cheap; safe from any thread)."""
    self._wake.set()

  def _loop(self) -> None:
    while not self._stop.is_set():
      self._wake.wait(timeout=SYNC_EVERY.total_seconds())
      if self._stop.is_set():
        break
      # A burst of changes (e.g. a snooze also edits the task) becomes one sync.
      self._stop.wait(0.5)
      self._wake.clear()
      try:
        self.sync()
      except Exception:  # noqa: BLE001
        logger.exception("Phone reminder sync failed")

  # --- the sync itself --------------------------------------------------------------

  def planned(self, now: datetime | None = None) -> list[PlannedPush]:
    """Reminders that should be scheduled on the phone right now."""
    config = self._config
    if not config.ready:
      return []
    moment = now or self._clock()
    horizon = moment + timedelta(hours=max(1, config.max_ahead_hours))
    grace = timedelta(minutes=max(0, config.grace_minutes)) if config.mode == MODE_BACKUP else timedelta(0)
    plans: list[PlannedPush] = []
    for job in self._automation.list_jobs(include_done=False):
      if not job.enabled or job.action_type != AutomationActionType.NOTIFY:
        continue
      step = _step(job)
      due = job.run_at if job.run_at.tzinfo else job.run_at.replace(tzinfo=timezone.utc)
      while due <= horizon:
        if due > moment:
          plans.append(self._plan(job, due, max(due + grace, moment + MIN_LEAD)))
        if step is None:
          break
        due += step
    return plans

  def _plan(self, job: AutomationJob, due: datetime, push_at: datetime) -> PlannedPush:
    compact = job.id.replace("-", "")[:12]
    message = _message_of(job)
    title = job.title or "Reminder"
    when = self._format_time(due)
    body = f"{message}\n⏰ {when}" if message and message != title else f"⏰ {when}"
    return PlannedPush(f"ultron-{compact}-{int(due.timestamp())}", job.id, due, push_at, title, body)

  def sync(self, now: datetime | None = None) -> SyncReport:
    with self._sync_lock:
      return self._sync(now or self._clock())

  def _sync(self, now: datetime) -> SyncReport:
    config = self._config
    report = SyncReport()
    wanted = {plan.sequence_id: plan for plan in self.planned(now)}
    existing = {push.sequence_id: push for push in self._store.all()}
    still_on_old_topic: set[str] = set()

    for sequence_id, push in existing.items():
      plan = wanted.get(sequence_id)
      if push.push_at <= now:
        # Delivered (or about to be) — nothing left to manage.
        if plan is None:
          self._store.remove(sequence_id)
        continue
      if plan is not None and push.target == config.target:
        continue  # still wanted on the same topic; replaced below if changed
      if plan is None and push.due_at <= now and config.mode == MODE_ALWAYS and push.target == config.target:
        continue  # the laptop showed it; in "always" mode the phone rings too
      # Reminder deleted / done / paused, the laptop already showed it (backup mode),
      # the feature was turned off, or the topic changed: take it off the phone.
      result = self._client_for(push.target).cancel(sequence_id)
      if result.ok:
        self._store.remove(sequence_id)
        report.cancelled += 1
      else:
        still_on_old_topic.add(sequence_id)
        report.errors.append(result.detail)

    for sequence_id, plan in wanted.items():
      push = existing.get(sequence_id)
      if push is not None and push.target == config.target:
        if push.fingerprint == plan.fingerprint or push.push_at <= now:
          continue
        result = self._publish(plan)  # same sequence id: ntfy replaces the scheduled one
        if result.ok:
          self._store.save(plan, config.target, now)
          report.replaced += 1
        else:
          report.errors.append(result.detail)
        continue
      if sequence_id in still_on_old_topic:
        continue  # cancel on the old topic first (next sync), or it would be lost track of
      result = self._publish(plan)
      if result.ok:
        self._store.save(plan, config.target, now)
        report.scheduled += 1
      else:
        report.errors.append(result.detail)

    self.last_sync_at = now
    self.last_report = report
    self.last_error = report.errors[0] if report.errors else ""
    if report.changed:
      logger.info(
        "Phone reminders: {} scheduled, {} updated, {} cancelled",
        report.scheduled, report.replaced, report.cancelled,
      )
    if report.errors:
      logger.warning("Phone reminders: {} request(s) failed: {}", len(report.errors), report.errors[0])
    return report

  def _publish(self, plan: PlannedPush) -> PushResult:
    client = self._client_for(self._config.target)
    return client.publish(plan.title, plan.message, at=plan.push_at, sequence_id=plan.sequence_id)

  def _client_for(self, target: str) -> NtfyClient:
    server, _, topic = target.partition("|")
    key = (server, topic, self._config.token)
    client = self._clients.get(key)
    if client is None:
      client = self._client_factory(server, topic, self._config.token)
      self._clients[key] = client
    return client

  # --- for Settings ----------------------------------------------------------------

  def send_test(self) -> PushResult:
    config = self._config
    if not config.topic.strip():
      return PushResult(False, "Set a topic first")
    client = self._client_for(config.target)
    return client.publish(
      "Ultron is connected ✓",
      "Reminders will reach this phone even when the laptop is off.",
      tags=("white_check_mark",),
      priority=3,
    )

  def scheduled_count(self) -> int:
    now = self._clock()
    return sum(1 for push in self._store.all() if push.push_at > now)

  def status(self) -> tuple[bool, str]:
    """(ok, one-line summary) for Settings → System status."""
    config = self._config
    if not config.enabled:
      return False, "off — Settings → Phone reminders"
    if not config.topic.strip():
      return False, "no topic yet — Settings → Phone reminders"
    if self.last_error:
      return False, f"last sync failed: {self.last_error}"
    count = self.scheduled_count()
    return True, f"{count} reminder(s) waiting on the phone server"

  def _format_time(self, moment: datetime) -> str:
    local = moment.astimezone(self._local_tz) if self._local_tz else moment.astimezone()
    return local.strftime("%d %b, %I:%M %p").replace(" 0", " ").lstrip("0")


class PhoneMirroredAutomation(Automation):
  """The automation service, plus a phone sync after every change."""

  def __init__(self, inner: Automation, sync: PhoneReminderSync | None = None) -> None:
    self._inner = inner
    self.phone = sync

  def attach(self, sync: PhoneReminderSync) -> None:
    self.phone = sync

  def _changed(self) -> None:
    if self.phone is not None:
      self.phone.request_sync()

  def create(self, title, instruction, run_at, **kwargs) -> AutomationJob:  # type: ignore[override]
    job = self._inner.create(title, instruction, run_at, **kwargs)
    self._changed()
    return job

  def list_jobs(self, *, include_done: bool = True) -> list[AutomationJob]:
    return self._inner.list_jobs(include_done=include_done)

  def get(self, job_id: str) -> AutomationJob | None:
    return self._inner.get(job_id)

  def set_enabled(self, job_id: str, enabled: bool) -> AutomationJob | None:
    job = self._inner.set_enabled(job_id, enabled)
    self._changed()
    return job

  def cancel(self, job_id: str) -> AutomationJob | None:
    job = self._inner.cancel(job_id)
    self._changed()
    return job

  def delete(self, job_id: str) -> None:
    self._inner.delete(job_id)
    self._changed()

  def due_jobs(self, now: datetime | None = None) -> list[AutomationJob]:
    return self._inner.due_jobs(now)

  def mark_ran(self, job_id: str, **kwargs) -> AutomationJob | None:  # type: ignore[override]
    job = self._inner.mark_ran(job_id, **kwargs)
    self._changed()
    return job

  def __getattr__(self, name: str) -> Any:
    # next_run_after and anything else the plain service offers.
    return getattr(self._inner, name)
