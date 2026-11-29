"""Settings → Knowledge: the folders and files Ultron reads to answer questions."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
  QFileDialog,
  QFrame,
  QHBoxLayout,
  QLabel,
  QLineEdit,
  QMessageBox,
  QPlainTextEdit,
  QPushButton,
  QTreeWidget,
  QTreeWidgetItem,
  QVBoxLayout,
  QWidget,
)

from maira.modules.knowledge_base.indexing import supported_suffixes
from maira.modules.knowledge_base.service import KnowledgeService
from maira.ui.prototype.theme import tokens as t

_ROLE = Qt.ItemDataRole.UserRole


def _muted(text: str = "") -> QLabel:
  label = QLabel(text)
  label.setObjectName("Muted")
  label.setWordWrap(True)
  return label


def _card() -> tuple[QFrame, QVBoxLayout]:
  card = QFrame()
  card.setObjectName("Card")
  layout = QVBoxLayout(card)
  layout.setContentsMargins(20, 16, 20, 16)
  layout.setSpacing(10)
  return card, layout


def _button(text: str, handler) -> QPushButton:
  button = QPushButton(text)
  button.setObjectName("GhostButton")
  button.clicked.connect(handler)
  return button


class KnowledgePanel(QWidget):
  _changed = Signal()  # from the indexing thread
  _search_done = Signal(str)

  def __init__(self, service: KnowledgeService, parent=None) -> None:
    super().__init__(parent)
    self.service = service
    self._changed.connect(self.refresh, Qt.ConnectionType.QueuedConnection)
    self._search_done.connect(self._show_results)

    def notify() -> None:
      try:
        self._changed.emit()
      except RuntimeError:
        pass  # panel already closed

    service.on_change(notify)

    root = QVBoxLayout(self)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(12)

    add_card, add = _card()
    heading = QLabel("Your documents")
    heading.setObjectName("Secondary")
    add.addWidget(heading)
    add.addWidget(_muted(
      "Add folders or files. Ultron reads them on this PC (nothing is uploaded) and uses them "
      "to answer — e.g. “what is my car insurance policy number?”. Changed files are picked "
      "up automatically. In chat: “add D:\\Office\\Policies to knowledge”, “ask docs …”."
    ))
    row = QHBoxLayout()
    self.path = QLineEdit()
    self.path.setPlaceholderText("A folder or file, e.g. C:\\Users\\you\\Documents\\Notes")
    self.path.returnPressed.connect(self.add_typed)
    row.addWidget(self.path, stretch=1)
    row.addWidget(_button("Add", self.add_typed))
    row.addWidget(_button("Add folder…", self.add_folder))
    row.addWidget(_button("Add files…", self.add_files))
    add.addLayout(row)
    self.state = _muted("")
    add.addWidget(self.state)
    root.addWidget(add_card)

    list_card, listing = _card()
    self.summary = QLabel("")
    self.summary.setObjectName("Secondary")
    listing.addWidget(self.summary)
    self.tree = QTreeWidget()
    self.tree.setHeaderLabels(["Source", "Status"])
    self.tree.setColumnWidth(0, 380)
    self.tree.setRootIsDecorated(False)
    self.tree.setMinimumHeight(160)
    self.tree.setStyleSheet(
      f"QTreeWidget {{ background: {t.BG_INPUT}; border: 1px solid {t.BORDER}; border-radius: 8px;"
      f" color: {t.TEXT_PRIMARY}; }} QHeaderView::section {{ background: {t.BG_ELEVATED};"
      f" color: {t.TEXT_SECONDARY}; border: none; padding: 6px; }}"
    )
    self.tree.itemDoubleClicked.connect(lambda item, _c: self._open(item))
    listing.addWidget(self.tree)
    buttons = QHBoxLayout()
    buttons.addWidget(_button("Re-read all", self.reindex_all))
    buttons.addWidget(_button("Re-read selected", self.reindex_selected))
    buttons.addWidget(_button("Show unreadable files", self.show_failed))
    buttons.addWidget(_button("Remove", self.remove_selected))
    buttons.addStretch(1)
    listing.addLayout(buttons)
    self.failed = QPlainTextEdit()
    self.failed.setReadOnly(True)
    self.failed.setMaximumHeight(140)
    self.failed.hide()
    listing.addWidget(self.failed)
    root.addWidget(list_card)

    search_card, search = _card()
    search.addWidget(QLabel("Try a search"))
    search_row = QHBoxLayout()
    self.query = QLineEdit()
    self.query.setPlaceholderText("e.g. rent agreement end date")
    self.query.returnPressed.connect(self.search)
    search_row.addWidget(self.query, stretch=1)
    search_row.addWidget(_button("Search", self.search))
    search.addLayout(search_row)
    self.results = QPlainTextEdit()
    self.results.setReadOnly(True)
    self.results.setMaximumHeight(180)
    self.results.hide()
    search.addWidget(self.results)
    root.addWidget(search_card)
    self.refresh()

  # --- actions ---------------------------------------------------------------------

  def add_typed(self) -> None:
    text = self.path.text().strip()
    if text:
      self._add([text])
      self.path.clear()

  def add_folder(self) -> None:
    folder = QFileDialog.getExistingDirectory(self, "Add a folder", str(Path.home()))
    if folder:
      self._add([folder])

  def add_files(self) -> None:
    patterns = " ".join(f"*{s}" for s in sorted(supported_suffixes(ocr=self.service.ocr_images)))
    files, _ = QFileDialog.getOpenFileNames(self, "Add files", str(Path.home()), f"Documents ({patterns})")
    if files:
      self._add(files)

  def _add(self, paths: list[str]) -> None:
    # Adding indexes in the background, but the duplicate checks are quick.
    messages = [self.service.add(path).message for path in paths]
    self.state.setText(" ".join(messages))
    self.refresh()

  def _selected_id(self) -> str | None:
    item = self.tree.currentItem()
    return item.data(0, _ROLE) if item is not None else None

  def reindex_all(self) -> None:
    self.service.reindex()
    self.state.setText("Re-reading changed files in the background…")

  def reindex_selected(self) -> None:
    source_id = self._selected_id()
    if source_id:
      self.service.reindex(source_id)
      self.state.setText("Re-reading the selected source…")

  def remove_selected(self) -> None:
    item = self.tree.currentItem()
    if item is None:
      return
    answer = QMessageBox.question(self, "Remove", f"Stop using {item.text(0)}? (Your files are not deleted.)")
    if answer == QMessageBox.StandardButton.Yes:
      self.service.remove(item.data(0, _ROLE))
      self.refresh()

  def show_failed(self) -> None:
    source_id = self._selected_id()
    sources = [s for s in self.service.sources() if source_id in (None, s.id)]
    lines = []
    for source in sources:
      for path, error in self.service.store.failed_documents(source.id):
        lines.append(f"{Path(path).name} — {error}")
    self.failed.setPlainText("\n".join(lines) or "Every file could be read.")
    self.failed.show()

  def search(self) -> None:
    query = self.query.text().strip()
    if not query:
      return
    self.results.setPlainText("Searching…")
    self.results.show()

    def work() -> None:
      try:
        text = self.service.format_results(query, self.service.search(query, k=5))
      except Exception as exc:  # noqa: BLE001
        text = f"Search failed: {exc}"
      try:
        self._search_done.emit(text)
      except RuntimeError:
        pass

    threading.Thread(target=work, name="ultron-kb-search", daemon=True).start()

  def _show_results(self, text: str) -> None:
    self.results.setPlainText(text)

  def _open(self, item: QTreeWidgetItem) -> None:
    path = Path(item.text(0))
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent)))

  # --- list ------------------------------------------------------------------------------

  def refresh(self) -> None:
    selected = self._selected_id()
    sources = self.service.sources()
    docs, chunks = self.service.store.totals()
    self.summary.setText(
      f"{len(sources)} source(s) · {docs} file(s) · {chunks} passages"
      if sources else "Nothing added yet."
    )
    self.tree.clear()
    for source in sources:
      item = QTreeWidgetItem([source.path, self.service.state_of(source)])
      item.setData(0, _ROLE, source.id)
      item.setToolTip(0, source.path)
      self.tree.addTopLevelItem(item)
      if source.id == selected:
        self.tree.setCurrentItem(item)
