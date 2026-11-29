"""Settings → Phone reminders and Settings → Knowledge."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from maira.infrastructure.notifications.ntfy import PushResult, is_valid_topic
from maira.infrastructure.persistence.sqlite.connection import SqliteStorage
from maira.modules.knowledge_base.service import KnowledgeService
from maira.modules.knowledge_base.store import KnowledgeStore
from maira.app.user_config import UserConfig
from maira.shared.utils.paths import default_config_path
from maira.ui.prototype.screens.live_settings import LiveSettingsScreen, SettingsActions


def _delivered() -> bool:
  # After some earlier tests, offscreen Qt is slow to wake for events posted from a
  # Python thread (test_live_settings' preview test sees the same); deliver them here.
  from PySide6.QtCore import QCoreApplication  # noqa: PLC0415

  QCoreApplication.sendPostedEvents()
  return True


@pytest.fixture
def config(tmp_path) -> UserConfig:
  return UserConfig(user_path=tmp_path / "config.yaml", default_path=default_config_path())


class FakePhone:
  def __init__(self) -> None:
    self.changes: list[dict] = []
    self.sent = 0

  def update(self, **changes) -> None:
    self.changes.append(changes)

  def send_test(self) -> PushResult:
    self.sent += 1
    return PushResult(True)

  def status(self):
    return True, "2 reminder(s) waiting on the phone server"


def test_turning_on_phone_reminders_makes_a_private_topic(qtbot, config) -> None:
  phone = FakePhone()
  live = {"phone.enabled": lambda v: phone.update(enabled=v), "phone.topic": lambda v: phone.update(topic=v)}
  screen = LiveSettingsScreen(config, SettingsActions(phone=phone, live=live))
  qtbot.addWidget(screen)
  screen.show_category("phone")
  toggle = screen._widgets["phone.enabled"]  # noqa: SLF001
  toggle.setChecked(True)
  toggle.toggled.emit(True)  # what a click does

  saved = yaml.safe_load(config.path.read_text(encoding="utf-8"))["phone"]
  assert saved["enabled"] is True and is_valid_topic(saved["topic"])
  assert screen._widgets["phone.topic"].text() == saved["topic"]  # noqa: SLF001
  assert phone.changes == [{"enabled": True}, {"topic": saved["topic"]}]
  assert screen.restart_bar.isHidden()  # applies at once
  assert "waiting on the phone server" in screen.phone_state.text()

  screen.phone_test_btn.click()
  qtbot.waitUntil(lambda: screen.phone_test_btn.isEnabled(), timeout=3000)
  assert phone.sent == 1 and screen.phone_state.text().startswith("✓ Sent")


def test_grace_minutes_only_shown_in_backup_mode(qtbot, config) -> None:
  screen = LiveSettingsScreen(config, SettingsActions())
  qtbot.addWidget(screen)
  screen.show_category("phone")
  grace = screen._widgets["phone.grace_minutes"]  # noqa: SLF001
  assert grace.isVisibleTo(screen)
  mode = screen._widgets["phone.mode"]  # noqa: SLF001
  mode.setCurrentIndex(mode.findData("always"))
  assert not grace.isVisibleTo(screen)


def test_knowledge_panel_adds_lists_searches_and_removes(qtbot, config, tmp_path, monkeypatch) -> None:
  docs = tmp_path / "Docs"
  docs.mkdir()
  (docs / "wifi.txt").write_text("Home wifi password is mango-tree-42.", encoding="utf-8")
  storage = SqliteStorage(tmp_path / "kb.db")
  service = KnowledgeService(KnowledgeStore(storage))
  screen = LiveSettingsScreen(config, SettingsActions(knowledge=service))
  qtbot.addWidget(screen)
  screen.show_category("knowledge")
  panel = screen.knowledge_panel
  assert panel.summary.text() == "Nothing added yet."

  panel.path.setText(str(docs))
  panel.add_typed()
  assert panel.state.text().startswith("Added")
  assert panel.tree.topLevelItemCount() == 1
  assert "1 file(s)" in panel.tree.topLevelItem(0).text(1)

  panel.query.setText("wifi password")
  panel.search()
  qtbot.waitUntil(lambda: _delivered() and "mango-tree-42" in panel.results.toPlainText(), timeout=3000)

  from PySide6.QtWidgets import QMessageBox  # noqa: PLC0415

  monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
  panel.tree.setCurrentItem(panel.tree.topLevelItem(0))
  panel.remove_selected()
  assert panel.tree.topLevelItemCount() == 0
  # storage is left open: queued refreshes may still run while the widget closes.


def test_knowledge_page_without_a_running_app(qtbot, config) -> None:
  screen = LiveSettingsScreen(config, SettingsActions())
  qtbot.addWidget(screen)
  assert not hasattr(screen, "knowledge_panel")
  assert Path(default_config_path()).exists()
