"""Where indexed documents live: SQLite tables + a full-text index (FTS5).

Kept in its own database file (data/knowledge.db) so a big index never slows
the main one, and deleting that file simply resets the knowledge base.
If this SQLite build has no FTS5, search falls back to a slower LIKE scan.
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from loguru import logger

from maira.infrastructure.persistence.sqlite.connection import SqliteStorage
from maira.modules.knowledge_base.indexing import Chunk

_SCHEMA = [
  """
  CREATE TABLE IF NOT EXISTS kb_sources (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    added_at TEXT NOT NULL,
    indexed_at TEXT,
    error TEXT
  )
  """,
  """
  CREATE TABLE IF NOT EXISTS kb_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES kb_sources(id) ON DELETE CASCADE,
    path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    mtime REAL NOT NULL,
    size INTEGER NOT NULL,
    indexed_at TEXT NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    error TEXT
  )
  """,
  "CREATE INDEX IF NOT EXISTS idx_kb_documents_source ON kb_documents (source_id)",
  """
  CREATE TABLE IF NOT EXISTS kb_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL
  )
  """,
  "CREATE INDEX IF NOT EXISTS idx_kb_chunks_document ON kb_chunks (document_id)",
]
_FTS = (
  "CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5("
  "text, tokenize = 'unicode61 remove_diacritics 2')"
)


def _now() -> str:
  return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Source:
  id: str
  path: str
  kind: str  # folder | file
  added_at: str
  indexed_at: str | None
  error: str | None
  documents: int = 0
  chunks: int = 0
  failed: int = 0


@dataclass(frozen=True)
class StoredDocument:
  id: int
  path: str
  mtime: float
  size: int
  error: str | None


@dataclass(frozen=True)
class Hit:
  chunk_id: int
  document_path: str
  title: str
  location: str
  text: str
  rank: float  # lower = better (bm25)


class KnowledgeStore:
  def __init__(self, storage: SqliteStorage) -> None:
    self._storage = storage
    for statement in _SCHEMA:
      storage.execute(statement)
    try:
      storage.execute(_FTS)
      self.has_fts = True
    except sqlite3.OperationalError:
      logger.warning("SQLite has no FTS5; knowledge search uses a slower scan")
      self.has_fts = False

  def close(self) -> None:
    self._storage.close()

  # --- sources ---------------------------------------------------------------------

  def add_source(self, path: str, kind: str) -> Source:
    source_id = uuid.uuid4().hex
    self._storage.execute(
      "INSERT INTO kb_sources (id, path, kind, added_at) VALUES (?, ?, ?, ?)",
      (source_id, path, kind, _now()),
    )
    return self.get_source(source_id)  # type: ignore[return-value]

  def get_source(self, source_id: str) -> Source | None:
    return next((s for s in self.list_sources() if s.id == source_id), None)

  def list_sources(self) -> list[Source]:
    rows = self._storage.fetchall(
      """
      SELECT s.id, s.path, s.kind, s.added_at, s.indexed_at, s.error,
             COUNT(d.id), COALESCE(SUM(d.chunk_count), 0),
             COALESCE(SUM(CASE WHEN d.error IS NOT NULL THEN 1 ELSE 0 END), 0)
      FROM kb_sources s LEFT JOIN kb_documents d ON d.source_id = s.id
      GROUP BY s.id ORDER BY s.added_at
      """
    )
    return [Source(*row[:6], documents=int(row[6]), chunks=int(row[7]), failed=int(row[8])) for row in rows]

  def mark_source(self, source_id: str, *, error: str | None) -> None:
    self._storage.execute(
      "UPDATE kb_sources SET indexed_at = ?, error = ? WHERE id = ?", (_now(), error, source_id)
    )

  def remove_source(self, source_id: str) -> None:
    with self._storage.transaction():
      for (doc_id,) in self._storage.fetchall(
        "SELECT id FROM kb_documents WHERE source_id = ?", (source_id,)
      ):
        self._delete_document_rows(int(doc_id))
      self._storage.execute("DELETE FROM kb_sources WHERE id = ?", (source_id,))

  # --- documents ---------------------------------------------------------------------

  def documents_of(self, source_id: str) -> dict[str, StoredDocument]:
    rows = self._storage.fetchall(
      "SELECT id, path, mtime, size, error FROM kb_documents WHERE source_id = ?", (source_id,)
    )
    return {row[1]: StoredDocument(int(row[0]), row[1], float(row[2]), int(row[3]), row[4]) for row in rows}

  def save_document(
    self,
    source_id: str,
    path: str,
    title: str,
    mtime: float,
    size: int,
    chunks: list[Chunk],
    *,
    error: str | None = None,
  ) -> None:
    """Replace a document's passages (or record why it could not be read)."""
    with self._storage.transaction():
      row = self._storage.fetchone("SELECT id FROM kb_documents WHERE path = ?", (path,))
      if row is not None:
        self._delete_document_rows(int(row[0]))
      self._storage.execute(
        """
        INSERT INTO kb_documents (source_id, path, title, mtime, size, indexed_at, chunk_count, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (source_id, path, title, mtime, size, _now(), len(chunks), error),
      )
      doc_id = int(self._storage.fetchone("SELECT last_insert_rowid()")[0])
      for chunk in chunks:
        self._storage.execute(
          "INSERT INTO kb_chunks (document_id, ord, location, text) VALUES (?, ?, ?, ?)",
          (doc_id, chunk.ord, chunk.location, chunk.text),
        )
        if self.has_fts:
          chunk_id = int(self._storage.fetchone("SELECT last_insert_rowid()")[0])
          # The title is indexed too, so a file name in the question finds the file.
          self._storage.execute(
            "INSERT INTO kb_fts (rowid, text) VALUES (?, ?)", (chunk_id, f"{title}\n{chunk.text}")
          )

  def remove_document(self, doc_id: int) -> None:
    with self._storage.transaction():
      self._delete_document_rows(doc_id)

  def _delete_document_rows(self, doc_id: int) -> None:
    if self.has_fts:
      self._storage.execute(
        "DELETE FROM kb_fts WHERE rowid IN (SELECT id FROM kb_chunks WHERE document_id = ?)", (doc_id,)
      )
    self._storage.execute("DELETE FROM kb_chunks WHERE document_id = ?", (doc_id,))
    self._storage.execute("DELETE FROM kb_documents WHERE id = ?", (doc_id,))

  def failed_documents(self, source_id: str, limit: int = 20) -> list[tuple[str, str]]:
    rows = self._storage.fetchall(
      "SELECT path, error FROM kb_documents WHERE source_id = ? AND error IS NOT NULL LIMIT ?",
      (source_id, limit),
    )
    return [(row[0], row[1]) for row in rows]

  def totals(self) -> tuple[int, int]:
    row = self._storage.fetchone("SELECT COUNT(*), COALESCE(SUM(chunk_count), 0) FROM kb_documents")
    return (int(row[0]), int(row[1])) if row else (0, 0)

  # --- search -----------------------------------------------------------------------------

  def search(self, terms: list[str], *, limit: int = 30) -> list[Hit]:
    if not terms:
      return []
    if self.has_fts:
      query = " OR ".join(f'"{t}"*' if len(t) >= 4 else f'"{t}"' for t in terms)
      try:
        rows = self._storage.fetchall(
          """
          SELECT c.id, d.path, d.title, c.location, c.text, bm25(kb_fts) AS rank
          FROM kb_fts JOIN kb_chunks c ON c.id = kb_fts.rowid
          JOIN kb_documents d ON d.id = c.document_id
          WHERE kb_fts MATCH ? ORDER BY rank LIMIT ?
          """,
          (query, limit),
        )
        return [Hit(int(r[0]), r[1], r[2], r[3], r[4], float(r[5])) for r in rows]
      except sqlite3.OperationalError:
        logger.exception("Knowledge FTS query failed; using a scan")
    return self._scan(terms, limit)

  def _scan(self, terms: list[str], limit: int) -> list[Hit]:
    where = " OR ".join("lower(c.text) LIKE ?" for _ in terms)
    rows = self._storage.fetchall(
      f"""
      SELECT c.id, d.path, d.title, c.location, c.text
      FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id
      WHERE {where} LIMIT 2000
      """,  # noqa: S608 — only placeholders are interpolated
      [f"%{t}%" for t in terms],
    )
    scored = []
    for row in rows:
      lowered = f"{row[2]}\n{row[4]}".lower()
      score = sum(lowered.count(t) for t in terms)
      scored.append(Hit(int(row[0]), row[1], row[2], row[3], row[4], -float(score)))
    scored.sort(key=lambda h: h.rank)
    return scored[:limit]
