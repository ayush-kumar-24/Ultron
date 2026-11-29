"""Ultron's own manual: it answers questions about its features and settings."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

import pytest

from maira.app.settings_schema import CATEGORIES, FIELDS
from maira.core.bus.event_bus import EventBus
from maira.infrastructure.persistence.sqlite.connection import SqliteStorage
from maira.infrastructure.persistence.sqlite.migrations import apply_migrations
from maira.infrastructure.persistence.sqlite.repositories import ConversationRepository
from maira.modules.brain.service import BrainService
from maira.modules.brain.streaming import TOPIC_COMPLETE
from maira.modules.manual import HelpChat, ManualService, manual_path, parse_manual
from maira.shared.utils.paths import project_root
from tests.unit.test_brain_service import FakeLLM


class Config:
  def __init__(self, values: dict) -> None:
    self.values = values

  def get(self, path: str):
    return self.values.get(path)


@pytest.fixture(scope="module")
def manual() -> ManualService:
  service = ManualService(config=lambda: Config({"briefing.time": "07:15", "phone.enabled": True,
                                                  "phone.token": "secret-token"}))
  yield service
  service.close()


# --- the manual stays true to the app ---------------------------------------------------

def test_manual_file_has_sections() -> None:
  sections = parse_manual(manual_path().read_text(encoding="utf-8"))
  assert sections[0].title.startswith("What Ultron can do")
  assert len(sections) >= 15 and all(s.text.strip() for s in sections)


def test_every_keyboard_shortcut_is_in_the_manual() -> None:
  window = (project_root() / "maira/ui/prototype/shell/main_window.py").read_text(encoding="utf-8")
  text = manual_path().read_text(encoding="utf-8")
  for shortcut in re.findall(r'QKeySequence\("([^"]+)"\)', window):
    assert shortcut in text, f"Add {shortcut} to docs/ULTRON_MANUAL.md (Keyboard shortcuts)"


def test_every_sidebar_screen_is_in_the_manual() -> None:
  sidebar = (project_root() / "maira/ui/prototype/shell/sidebar.py").read_text(encoding="utf-8")
  text = manual_path().read_text(encoding="utf-8")
  for label in re.findall(r'^\s*\("[a-z]+", "([A-Za-z]+)", "[A-Za-z]+"\),', sidebar, re.MULTILINE):
    assert f"**{label}**" in text, f"Describe the {label} screen in docs/ULTRON_MANUAL.md"


def test_every_settings_page_and_control_is_covered(manual) -> None:
  titles = {s.title for s in manual.sections}
  for _key, label in CATEGORIES:
    assert f"Settings → {label}" in titles
  settings_text = "\n".join(s.text for s in manual.sections if s.category)
  for field in FIELDS:
    assert field.label in settings_text and field.path in settings_text


# --- finding the right section ---------------------------------------------------------------

@pytest.mark.parametrize(
  ("question", "expected"),
  [
    ("phone reminder kaise lagaun?", "Phone reminders"),
    ("how do I change the voice?", "Settings → Voice"),
    ("where can I change briefing time", "Daily briefing"),
    ("ultron ka shortcut kya hai voice ke liye", "Keyboard shortcuts"),
    ("knowledge base me folder kaise add karu", "Knowledge base"),
    ("skill install kaise karte hain", "Skills"),
    ("tum youtube pe gaana chala sakte ho?", "Desktop control"),
    ("laptop 24 ghante kaise chalau", "24/7"),
  ],
)
def test_questions_about_ultron_find_their_section(manual, question, expected) -> None:
  context = manual.context_for(question)
  assert context is not None and any(expected in title for title in context.titles)
  assert "<<<ULTRON_MANUAL>>>" in context.prompt


@pytest.mark.parametrize(
  "question", ["how are you", "what is the capital of France", "how to change a car tyre", "write a poem on rain"]
)
def test_other_questions_do_not_use_the_manual(manual, question) -> None:
  assert manual.context_for(question) is None


def test_settings_answers_show_current_values_but_hide_secrets(manual) -> None:
  context = manual.context_for("where do I change the briefing time?")
  assert "Time: 07:15" in context.prompt
  phone = manual.context_for("how to set a phone reminders access token")
  assert "Send reminders to my phone: on" in phone.prompt
  assert "secret-token" not in phone.prompt and "Access token (optional): (set)" in phone.prompt


# --- local help commands -------------------------------------------------------------------------

def test_help_commands(manual) -> None:
  chat = HelpChat(manual)
  overview = chat.handle("help")
  assert overview.startswith("Ultron is an offline-first") and "Topics:" in overview
  assert chat.handle("tum kya kya kar sakte ho") == overview
  assert chat.handle("What can you do?") == overview
  briefing = chat.handle("help briefing")
  assert briefing.startswith("Daily briefing") and "Settings → Daily briefing" in briefing
  assert "Time: 07:15" in briefing
  # Not help topics: the AI answers these.
  assert chat.handle("help me write an email to my boss") is None
  assert chat.handle("help quantum physics") is None
  assert "no help on" in chat.handle("/help quantum physics")
  assert chat.handle("what is pending") is None


# --- through the brain -----------------------------------------------------------------------------

class RecordingLLM(FakeLLM):
  def __init__(self) -> None:
    super().__init__()
    self.options: list[dict | None] = []

  def chat_stream(self, messages: Sequence[dict[str, str]], *, options: dict | None = None) -> Iterator[str]:
    self.calls.append(list(messages))
    self.options.append(options)
    yield "Settings → Phone reminders kholo aur Send reminders to my phone on karo."


@pytest.fixture
def brain(tmp_path, manual):
  storage = SqliteStorage(tmp_path / "b.db")
  apply_migrations(storage)
  bus = EventBus()
  done: list[str] = []
  used: list = []
  bus.subscribe(TOPIC_COMPLETE, lambda p: done.append(p["content"]))
  bus.subscribe("manual.used", lambda p: used.append(p["sections"]))
  llm = RecordingLLM()
  yield BrainService(llm, bus, ConversationRepository(storage), manual=manual), llm, done, used
  storage.close()


def test_brain_answers_about_itself_from_the_manual(brain) -> None:
  service, llm, done, used = brain
  service.send_message("phone pe reminder kaise milega jab laptop band ho?")
  system = llm.calls[0][0]["content"]
  assert "<<<ULTRON_MANUAL>>>" in system and "ntfy" in system
  assert llm.options[0]["num_ctx"] >= 8192
  assert used and any("Phone reminders" in t for t in used[0])


def test_brain_help_is_local_and_general_chat_is_untouched(brain) -> None:
  service, llm, done, used = brain
  service.send_message("help")
  assert llm.calls == [] and done[-1].startswith("Ultron is an offline-first")
  service.send_message("tell me a joke")
  assert "<<<ULTRON_MANUAL>>>" not in llm.calls[0][0]["content"] and used == []
