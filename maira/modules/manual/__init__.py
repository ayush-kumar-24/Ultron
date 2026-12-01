"""Ultron's own user manual — so it can answer "how do I …" about itself.

Two parts, indexed together for search:

- docs/ULTRON_MANUAL.md: one ``##`` section per feature (commands, shortcuts, limits);
- the Settings screen itself (``settings_schema``): one section per Settings page,
  with every control, its help text and — when asked — its current value, so the
  settings part can never go out of date.

``ManualService.context_for`` returns the sections that answer a question about
Ultron (for the prompt), or None for anything else. ``HelpChat`` answers
"help", "what can you do" and "help <topic>" locally, without the AI.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from maira.app.settings_schema import CATEGORIES, Field, fields_for
from maira.infrastructure.persistence.sqlite.connection import SqliteStorage
from maira.modules.knowledge_base.indexing import Section, chunk_sections
from maira.modules.knowledge_base.service import KnowledgeService, query_terms
from maira.modules.knowledge_base.store import KnowledgeStore
from maira.shared.utils.paths import project_root

# Returns something with .get("a.b.c") — e.g. UserConfig — read fresh for each answer.
ConfigReader = Callable[[], Any]

# Words every question about Ultron shares; they say nothing about the topic.
_MANUAL_STOPWORDS = {
  "ultron", "help", "madad", "setting", "settings", "use", "using", "kaise", "karu", "karun",
  "karoon", "karna", "karne", "lagaun", "lagau", "lagana", "lagaye", "badlu", "badalna",
  "badle", "chahiye", "sakta", "sakte", "sakti", "hota", "hoti", "kahan", "kidhar", "work",
  "works", "working", "feature", "features", "option", "options", "app", "want", "need",
  "change", "changes", "changed", "karte", "karta", "karti", "chalau", "chalana", "lagate",
  "dekhu", "dekhna", "milega", "milta", "do", "does",
}
# The message is about Ultron or how to use it (not a general question).
_ABOUT_ULTRON = re.compile(
  r"\b(ultron|you|your|yourself|tum|tumhe|tumko|tumhara|tumhari|aap|aapko|aapka|setting|settings|"
  r"feature|features|option|options|shortcut|shortcuts|kaise|how\s+(?:do|can|to|does|should)|kahan|"
  r"kidhar|where|enable|disable|turn\s+(?:on|off)|switch\s+(?:on|off)|chalu|band|setup|set\s+up|"
  r"configure|change|badal\w*|install|help|madad|manual|guide)\b",
  re.IGNORECASE,
)


@dataclass(frozen=True)
class ManualSection:
  id: str
  title: str
  text: str
  category: str = ""  # Settings page key, for settings sections


@dataclass(frozen=True)
class ManualContext:
  prompt: str
  titles: tuple[str, ...]


def manual_path() -> Path:
  return project_root() / "docs" / "ULTRON_MANUAL.md"


def parse_manual(text: str) -> list[ManualSection]:
  sections: list[ManualSection] = []
  title, lines = "", []

  def flush() -> None:
    body = "\n".join(lines).strip()
    if title and body:
      slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
      sections.append(ManualSection(slug, title, body))

  for line in text.splitlines():
    if line.startswith("## "):
      flush()
      title, lines = line[3:].strip(), []
    elif title:
      lines.append(line)
  flush()
  return sections


def _option_text(f: Field) -> str:
  if not f.options:
    return ""
  return " Choices: " + "; ".join(label for _value, label in f.options) + "."


def settings_sections() -> list[ManualSection]:
  """One section per Settings page, straight from the Settings screen's own list."""
  pages = dict(CATEGORIES)
  extras = {
    "general": "Also here: Start with Windows (starts hidden in the tray when you sign in).",
    "voice": "Also here: Install (for Chatterbox / Indic Parler) and Preview to hear a voice.",
    "ai": "Also here: Refresh models (lists the models installed in Ollama).",
    "phone": "Also here: Send test to phone, Copy topic, New private topic, and setup steps.",
    "knowledge": "Also here: Add folder, Add files, Re-read, Show unreadable files, Remove, Try a search.",
    "skills": "Also here: the installed skills list, Install from a GitHub repo, allow scripts per skill.",
    "developer": "Also here: Open settings file, Open data folder, Open logs, Test notification, "
                 "Reset all settings, Diagnostics.",
    "status": "Shows whether Ollama, voice, speech recognition, microphone, notifications, phone "
              "reminders, the knowledge base and Start with Windows are working.",
  }
  sections: list[ManualSection] = []
  for key, page in CATEGORIES:
    lines = [f"Open Settings (sidebar gear) → {page}. Changes save at once."]
    for f in fields_for(key):
      timing = "applies at once" if not f.restart else "after Restart now"
      help_text = f" — {f.help}" if f.help else ""
      lines.append(f"- {f.label}{help_text}{_option_text(f)} ({timing}; config `{f.path}`)")
    if key in extras:
      lines.append(extras[key])
    sections.append(ManualSection(f"settings-{key}", f"Settings → {pages[key]}", "\n".join(lines), key))
  return sections


def _display(f: Field, value: Any) -> str:
  if f.path.endswith("token"):
    return "(set)" if value else "(empty)"
  if f.kind == "bool":
    return "on" if value else "off"
  for option, label in f.options:
    if option == value:
      return label
  return "(empty)" if value in (None, "") else str(value)


class ManualService:
  def __init__(self, path: Path | None = None, *, config: ConfigReader | None = None) -> None:
    self._config = config
    self._storage = SqliteStorage(":memory:")
    self._store = KnowledgeStore(self._storage)
    self._search = KnowledgeService(self._store, max_passages=3, max_chars=3000)
    text = ""
    try:
      text = (path or manual_path()).read_text(encoding="utf-8")
    except OSError:
      logger.warning("Ultron manual not found at {}", path or manual_path())
    self.sections = parse_manual(text) + settings_sections()
    self._by_title = {s.title: s for s in self.sections}
    source = self._store.add_source("ultron-manual", "folder")
    for section in self.sections:
      chunks = chunk_sections([Section(section.text)], target=1400, overlap=0)
      self._store.save_document(source.id, section.id, section.title, 0.0, len(section.text), chunks)

  def close(self) -> None:
    self._storage.close()

  # --- search --------------------------------------------------------------------------

  @staticmethod
  def terms(question: str) -> list[str]:
    return [t for t in query_terms(question) if t not in _MANUAL_STOPWORDS]

  def find(self, question: str, k: int = 3) -> list[ManualSection]:
    terms = self.terms(question)
    if not terms:
      return []
    found: list[ManualSection] = []
    for passage in self._search.search(" ".join(terms), k=k * 2):
      needed = min(2, len(terms))  # "car tyre" must not match "car number" in Memory
      if round(passage.coverage * len(terms)) < needed or passage.coverage < 0.5:
        continue
      section = self._by_title.get(passage.title)
      if section is not None and section not in found:
        found.append(section)
      if len(found) >= k:
        break
    return found

  @staticmethod
  def is_about_ultron(question: str) -> bool:
    return bool(_ABOUT_ULTRON.search(question))

  def context_for(self, question: str, *, voice: bool = False) -> ManualContext | None:
    """Manual sections for a question about Ultron itself, or None."""
    if not self.is_about_ultron(question):
      return None
    found = self.find(question, k=2 if voice else 3)
    if not found:
      return None
    blocks = [f"## {s.title}\n{self.render(s)}" for s in found]
    prompt = (
      "You are the Ultron app itself. Below are sections of your own user manual. When the "
      "user asks how to use you, what you can do, or about a setting, answer from them: give "
      "the exact chat command, shortcut or Settings path, briefly. If the manual does not "
      "cover it, say so instead of inventing a feature.\n\n"
      "<<<ULTRON_MANUAL>>>\n" + "\n\n".join(blocks) + "\n<<<END_ULTRON_MANUAL>>>"
    )
    return ManualContext(prompt, tuple(s.title for s in found))

  def render(self, section: ManualSection) -> str:
    """Section text; Settings pages also show what each control is set to now."""
    if not section.category or self._config is None:
      return section.text
    try:
      config = self._config()
    except Exception:  # noqa: BLE001
      return section.text
    current = []
    for f in fields_for(section.category):
      try:
        current.append(f"{f.label}: {_display(f, config.get(f.path))}")
      except Exception:  # noqa: BLE001
        continue
    if not current:
      return section.text
    return section.text + "\nSet now: " + "; ".join(current) + "."

  # --- local answers ----------------------------------------------------------------------

  def overview(self) -> str:
    first = self.sections[0] if self.sections and not self.sections[0].category else None
    body = first.text if first is not None else "I can chat, remind you, plan your day and more."
    topics = ", ".join(s.title for s in self.sections if not s.category and s is not first)
    return f"{body}\n\nTopics: {topics}.\nSettings pages: " + ", ".join(
      label for _key, label in CATEGORIES
    ) + '.\nAsk me anything about them, e.g. "phone reminder kaise lagaun?"'

  def topic(self, query: str) -> str | None:
    """The feature section for a topic, plus its Settings page. None = no such topic."""
    found = self.find(query, k=3)
    if not found:
      lowered = query.strip().lower()
      found = [s for s in self.sections if lowered and lowered in s.title.lower()]
    if not found:
      return None
    feature = next((s for s in found if not s.category), None)
    page = next((s for s in found if s.category), None)
    picked = [s for s in (feature, page) if s is not None]
    return "\n\n".join(f"{s.title}\n\n{self.render(s)}" for s in picked)


_HELP_ALL = re.compile(
  r"^(?:/help|help|ultron\s+help|help\s+me|manual|user\s+manual|features|"
  r"what\s+(?:all\s+)?can\s+you\s+do|what\s+are\s+your\s+features|what\s+do\s+you\s+do|"
  r"(?:ultron\s+|tum\s+|aap\s+)?kya\s+(?:kya\s+)?kar\s+(?:sakte|sakta|sakti)\s+(?:ho|hai|hain)|"
  r"(?:tumhare|aapke|ultron\s+ke)\s+features?(?:\s+kya\s+(?:hai|hain))?)\s*[?.!]*$",
  re.IGNORECASE,
)
_HELP_TOPIC = re.compile(r"^(?:/help|help|ultron\s+help|help\s+(?:on|with|about))\s+(?P<q>.+)$", re.IGNORECASE)


class HelpChat:
  """'help' and 'help <topic>' answered from the manual, without the AI."""

  def __init__(self, manual: ManualService) -> None:
    self._manual = manual

  def handle(self, text: str) -> str | None:
    message = " ".join(text.strip().split())
    if _HELP_ALL.match(message):
      return self._manual.overview()
    match = _HELP_TOPIC.match(message)
    if match:
      query = match.group("q").strip(" ?.!")
      if query.lower() in {"me", "please", "pls"}:
        return self._manual.overview()
      if re.match(r"(?i)^(?:me|us|karo|kar\s+do)\b", query):
        return None  # "help me write an email" is a request, not a help topic
      answer = self._manual.topic(query)
      if answer is None and message.startswith("/"):
        return f'I have no help on "{query}". Say "help" to see all topics.'
      return answer  # None: not a manual topic, so the AI answers it
    return None
