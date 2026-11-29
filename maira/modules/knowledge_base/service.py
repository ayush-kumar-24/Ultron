"""Knowledge base facade — add folders/files, keep them indexed, search them.

Indexing runs on one background thread: adding a big folder never blocks the
chat. Unchanged files (same size and modified time) are skipped on re-index,
deleted files are dropped, and a timer re-checks every ``rescan_minutes``.

Answering uses retrieval: the passages that best match the question are put
into the prompt with their file name, and the reply lists those sources.
"""

from __future__ import annotations

import math
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from maira.core.interfaces.embeddings import EmbeddingEncoder
from maira.core.interfaces.knowledge import KnowledgeBase
from maira.modules.knowledge_base.indexing import (
  ExtractError,
  chunk_sections,
  extract_sections,
  is_supported,
)
from maira.modules.knowledge_base.store import Hit, KnowledgeStore, Source

# Folders that never hold the user's documents.
SKIP_DIRS = {
  ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", ".idea", ".vscode",
  "dist", "build", ".cache", ".pytest_cache", ".mypy_cache", "site-packages", "$recycle.bin",
  "appdata", "windows", "program files", "program files (x86)", "programdata",
}
MAX_FILES_PER_SOURCE = 20_000
MAX_SOURCES = 50

# Words that carry no meaning for search (English + everyday Hindi/Hinglish).
STOPWORDS = {
  "a", "an", "the", "is", "are", "was", "were", "be", "been", "am", "do", "does", "did", "of", "to",
  "in", "on", "at", "for", "from", "by", "with", "about", "and", "or", "but", "if", "then", "so",
  "it", "its", "this", "that", "these", "those", "there", "here", "what", "which", "who", "whom",
  "when", "where", "why", "how", "i", "me", "my", "mine", "we", "our", "you", "your", "he", "she",
  "they", "them", "their", "can", "could", "would", "should", "will", "shall", "may", "might",
  "please", "tell", "show", "give", "find", "know", "say", "said", "any", "all", "some", "much",
  "many", "more", "most", "also", "just", "only", "very", "not", "no", "yes", "does", "has", "have",
  "had", "get", "got", "according", "based", "using", "document", "documents", "docs", "file",
  "files", "knowledge", "base", "kb", "ask",
  "kya", "hai", "hain", "ka", "ki", "ke", "ko", "se", "me", "mein", "mai", "main", "mera", "meri",
  "mere", "tum", "aap", "yeh", "ye", "woh", "wo", "kaise", "kab", "kahan", "kyun", "kaun", "aur",
  "bhi", "toh", "to", "par", "pe", "ho", "hota", "hoti", "tha", "thi", "batao", "bata", "bolo",
  "kar", "karo", "kitna", "kitni", "kitne", "wala", "wali", "liye", "lie", "naam", "se",
  "क्या", "है", "हैं", "का", "की", "के", "को", "से", "में", "मेरा", "मेरी", "मेरे", "और", "भी",
  "तो", "पर", "यह", "वह", "कैसे", "कब", "कहाँ", "क्यों", "कौन", "था", "थी", "बताओ",
}
# \w alone splits Hindi at vowel signs (ि ी ा are not "alphanumeric"): include the Indic blocks.
_WORD = re.compile(r"[\w\u0900-\u0DFF]+", re.UNICODE)


def query_terms(text: str) -> list[str]:
  """Meaningful words of a question, lower-cased, in order, without repeats."""
  seen: list[str] = []
  for word in _WORD.findall(text.lower()):
    if word in STOPWORDS or word in seen:
      continue
    if len(word) < 2 and not word.isdigit():
      continue
    seen.append(word)
  return seen[:24]


@dataclass(frozen=True)
class Passage:
  document_path: str
  title: str
  location: str
  text: str
  score: float  # 0..1, higher is better
  coverage: float  # share of the question's words found in it

  @property
  def citation(self) -> str:
    return f"{self.title} ({self.location})" if self.location else self.title


@dataclass(frozen=True)
class KnowledgeContext:
  prompt: str
  passages: tuple[Passage, ...]

  @property
  def sources_line(self) -> str:
    seen: list[str] = []
    for passage in self.passages:
      if passage.citation not in seen:
        seen.append(passage.citation)
    return "📄 Sources: " + ", ".join(seen)


@dataclass(frozen=True)
class AddResult:
  ok: bool
  message: str
  source: Source | None = None


def _norm(path: str | Path) -> str:
  return os.path.normcase(os.path.abspath(os.path.expanduser(str(path).strip().strip('"').strip("'"))))


class KnowledgeService(KnowledgeBase):
  def __init__(
    self,
    store: KnowledgeStore,
    *,
    enabled: bool = True,
    auto_use: bool = True,
    max_passages: int = 4,
    max_chars: int = 3500,
    context_window: int = 8192,
    rescan_minutes: int = 30,
    max_file_mb: int = 25,
    ocr_images: bool = False,
    encoder: EmbeddingEncoder | None = None,
  ) -> None:
    self.store = store
    self.enabled = enabled
    self.auto_use = auto_use
    self.max_passages = max_passages
    self.max_chars = max_chars
    self.context_window = context_window
    self.rescan_minutes = rescan_minutes
    self.max_file_mb = max_file_mb
    self.ocr_images = ocr_images
    self._encoder = encoder
    self._listeners: list[Callable[[], None]] = []
    self._queue: list[str | None] = []  # source ids to index; None = all
    self._queue_lock = threading.Lock()
    self._wake = threading.Event()
    self._stop = threading.Event()
    self._thread: threading.Thread | None = None
    self.busy_source: str | None = None
    self.progress: str = ""

  # --- listeners (Settings panel refresh) ----------------------------------------------

  def on_change(self, callback: Callable[[], None]) -> None:
    self._listeners.append(callback)

  def _changed(self) -> None:
    for callback in list(self._listeners):
      try:
        callback()
      except Exception:  # noqa: BLE001
        logger.debug("Knowledge listener failed", exc_info=True)

  # --- sources ------------------------------------------------------------------------

  def sources(self) -> list[Source]:
    return self.store.list_sources()

  def add(self, path: str, *, index: bool = True) -> AddResult:
    raw = str(path or "").strip().strip('"').strip("'")
    if not raw:
      return AddResult(False, "Which folder or file? e.g. add C:\\Users\\me\\Documents to knowledge")
    target = Path(os.path.expanduser(raw))
    if not target.exists():
      return AddResult(False, f"I can't find {raw}")
    if target.is_file() and not is_supported(target, ocr=self.ocr_images):
      return AddResult(False, f"I can't read {target.suffix or 'this kind of'} files yet.")
    normalized = _norm(target)
    existing = self.store.list_sources()
    for source in existing:
      known = _norm(source.path)
      if known == normalized:
        return AddResult(False, f"{target.name or raw} is already in your knowledge base.", source)
      if normalized.startswith(known.rstrip(os.sep) + os.sep):
        return AddResult(False, f"{target.name} is already covered by {source.path}.", source)
    if len(existing) >= MAX_SOURCES:
      return AddResult(False, f"You already have {MAX_SOURCES} sources — remove one first.")
    kind = "folder" if target.is_dir() else "file"
    source = self.store.add_source(str(target.resolve()), kind)
    logger.info("Knowledge source added: {}", source.path)
    if index:
      self.reindex(source.id)
    self._changed()
    return AddResult(True, f"Added {source.path}. Reading it now — ask me about it in a minute.", source)

  def find_source(self, ref: str) -> Source | None:
    """By number (as listed), exact path, or a name fragment."""
    sources = self.store.list_sources()
    ref = ref.strip().strip('"').strip("'")
    if ref.isdigit():
      index = int(ref) - 1
      return sources[index] if 0 <= index < len(sources) else None
    normalized = _norm(ref)
    for source in sources:
      if _norm(source.path) == normalized:
        return source
    lowered = ref.lower()
    matches = [s for s in sources if lowered in s.path.lower()]
    return matches[0] if len(matches) == 1 else None

  def remove(self, source_id: str) -> bool:
    source = self.store.get_source(source_id)
    if source is None:
      return False
    self.store.remove_source(source_id)
    logger.info("Knowledge source removed: {}", source.path)
    self._changed()
    return True

  # --- indexing ---------------------------------------------------------------------------

  def start(self) -> None:
    if self._thread is None:
      self._thread = threading.Thread(target=self._loop, name="ultron-knowledge", daemon=True)
      self._thread.start()
      self.reindex()  # pick up changes made while Ultron was closed

  def stop(self) -> None:
    self._stop.set()
    self._wake.set()
    if self._thread is not None:
      self._thread.join(timeout=5)
      self._thread = None

  def reindex(self, source_id: str | None = None) -> None:
    """Queue a (re-)index; runs on the background thread, or now if none runs."""
    with self._queue_lock:
      if source_id not in self._queue and None not in self._queue:
        self._queue.append(source_id)
    if self._thread is None:
      self.run_pending()
    else:
      self._wake.set()

  def run_pending(self) -> None:
    while True:
      with self._queue_lock:
        if not self._queue:
          return
        item = self._queue.pop(0)
      targets = self.store.list_sources() if item is None else [s for s in self.store.list_sources() if s.id == item]
      for source in targets:
        if self._stop.is_set():
          return
        self.index_source(source)

  def _loop(self) -> None:
    while not self._stop.is_set():
      minutes = self.rescan_minutes
      timeout = minutes * 60 if minutes > 0 else None
      woke = self._wake.wait(timeout=timeout)
      if self._stop.is_set():
        break
      self._wake.clear()
      if not woke:
        self.reindex_all_quietly()
      try:
        self.run_pending()
      except Exception:  # noqa: BLE001
        logger.exception("Knowledge indexing failed")

  def reindex_all_quietly(self) -> None:
    with self._queue_lock:
      if None not in self._queue:
        self._queue.append(None)

  def index_source(self, source: Source) -> tuple[int, int, int]:
    """Index one source. Returns (updated, removed, failed) document counts."""
    root = Path(source.path)
    self.busy_source = source.id
    self.progress = f"Reading {root.name or root}…"
    self._changed()
    updated = removed = failed = 0
    try:
      if not root.exists():
        self.store.mark_source(source.id, error="not found (moved, deleted or drive not connected)")
        return 0, 0, 0
      known = self.store.documents_of(source.id)
      seen: set[str] = set()
      for index, file in enumerate(self._files(root)):
        if self._stop.is_set():
          break
        key = str(file)
        seen.add(key)
        try:
          stat = file.stat()
        except OSError:
          continue
        stored = known.get(key)
        if stored is not None and stored.size == stat.st_size and abs(stored.mtime - stat.st_mtime) < 1e-3:
          continue
        if stat.st_size > self.max_file_mb * 1024 * 1024:
          self.store.save_document(source.id, key, file.name, stat.st_mtime, stat.st_size, [],
                                   error=f"bigger than {self.max_file_mb} MB")
          failed += 1
          continue
        try:
          chunks = chunk_sections(extract_sections(file, ocr=self.ocr_images))
          self.store.save_document(source.id, key, file.name, stat.st_mtime, stat.st_size, chunks)
          updated += 1
        except (ExtractError, OSError, ValueError) as exc:
          self.store.save_document(source.id, key, file.name, stat.st_mtime, stat.st_size, [], error=str(exc)[:200])
          failed += 1
        except Exception as exc:  # noqa: BLE001 — one bad file must not stop the folder
          logger.warning("Could not read {}: {}", file, exc)
          self.store.save_document(source.id, key, file.name, stat.st_mtime, stat.st_size, [], error=str(exc)[:200])
          failed += 1
        if updated and updated % 25 == 0:
          self.progress = f"Reading {root.name}: {index + 1} files checked…"
          self._changed()
      if not self._stop.is_set():
        for key, stored in known.items():
          if key not in seen:
            self.store.remove_document(stored.id)
            removed += 1
      self.store.mark_source(source.id, error=None)
      if updated or removed:
        logger.info("Knowledge '{}': {} updated, {} removed, {} unreadable", root.name, updated, removed, failed)
      return updated, removed, failed
    finally:
      self.busy_source = None
      self.progress = ""
      self._changed()

  def _files(self, root: Path):
    if root.is_file():
      if is_supported(root, ocr=self.ocr_images):
        yield root
      return
    count = 0
    for folder, dirs, files in os.walk(root):
      dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS)
      for name in sorted(files):
        if name.startswith(("~$", ".")):  # Office lock files, hidden files
          continue
        path = Path(folder) / name
        if is_supported(path, ocr=self.ocr_images):
          count += 1
          if count > MAX_FILES_PER_SOURCE:
            logger.warning("Knowledge: stopped at {} files in {}", MAX_FILES_PER_SOURCE, root)
            return
          yield path

  # --- search ------------------------------------------------------------------------------

  def search(self, query: str, k: int = 5) -> list[Passage]:
    terms = query_terms(query)
    if not terms:
      return []
    hits = self.store.search(terms, limit=max(30, k * 6))
    if not hits:
      return []
    passages = [self._score(hit, terms, hits) for hit in hits]
    passages = self._rerank(query, passages)
    passages.sort(key=lambda p: p.score, reverse=True)
    # At most two passages from one file, so several sources can be cited.
    picked: list[Passage] = []
    per_file: dict[str, int] = {}
    for passage in passages:
      if per_file.get(passage.document_path, 0) >= 2:
        continue
      per_file[passage.document_path] = per_file.get(passage.document_path, 0) + 1
      picked.append(passage)
      if len(picked) >= k:
        break
    return picked

  @staticmethod
  def _score(hit: Hit, terms: list[str], hits: list[Hit]) -> Passage:
    haystack = f"{hit.title}\n{hit.text}".lower()
    words = set(_WORD.findall(haystack))
    found = sum(1 for t in terms if t in words or (len(t) >= 4 and any(w.startswith(t) for w in words)))
    coverage = found / len(terms)
    best, worst = min(h.rank for h in hits), max(h.rank for h in hits)
    spread = (worst - best) or 1.0
    bm25 = 1.0 - (hit.rank - best) / spread  # 1 = best match in this result set
    return Passage(hit.document_path, hit.title, hit.location, hit.text, 0.6 * coverage + 0.4 * bm25, coverage)

  def _rerank(self, query: str, passages: list[Passage]) -> list[Passage]:
    """With an embedding model installed, meaning counts too (not only shared words)."""
    if self._encoder is None or not passages:
      return passages
    try:
      if not self._encoder.is_available():
        return passages
      vectors = self._encoder.encode_batch([query] + [p.text for p in passages])
    except Exception:  # noqa: BLE001
      logger.debug("Knowledge rerank unavailable", exc_info=True)
      return passages
    q = vectors[0]
    q_norm = math.sqrt(sum(x * x for x in q)) or 1.0
    ranked = []
    for passage, v in zip(passages, vectors[1:]):
      cosine = sum(a * b for a, b in zip(q, v)) / (q_norm * (math.sqrt(sum(x * x for x in v)) or 1.0))
      ranked.append(Passage(passage.document_path, passage.title, passage.location, passage.text,
                            0.5 * passage.score + 0.5 * max(0.0, cosine), passage.coverage))
    return ranked

  @staticmethod
  def is_relevant(passage: Passage, terms: list[str]) -> bool:
    """Strict enough that small talk ("hi, how are you") never pulls in documents."""
    if not terms:
      return False
    needed = 1 if len(terms) == 1 else 2
    found = round(passage.coverage * len(terms))
    if len(terms) == 1 and len(terms[0]) < 4 and not terms[0].isdigit():
      return False
    return found >= needed and passage.coverage >= 0.5

  def context_for(self, question: str, *, explicit: bool = False, voice: bool = False) -> KnowledgeContext | None:
    """Passages to answer ``question`` with, or None when the documents don't help."""
    if not self.enabled or (not explicit and not self.auto_use):
      return None
    limit = min(2, self.max_passages) if voice else self.max_passages
    budget = min(1200, self.max_chars) if voice else self.max_chars
    found = self.search(question, k=limit)
    terms = query_terms(question)
    if not explicit:
      found = [p for p in found if self.is_relevant(p, terms)]
    else:
      found = [p for p in found if p.coverage > 0]
    if not found:
      return None
    blocks: list[str] = []
    kept: list[Passage] = []
    used = 0
    for number, passage in enumerate(found, start=1):
      text = passage.text.strip()
      room = budget - used
      if room < 200:
        break
      if len(text) > room:
        text = text[: room - 3].rstrip() + "..."
      blocks.append(f"[{number}] {passage.citation}\n{text}")
      kept.append(passage)
      used += len(text)
    prompt = (
      "The user keeps personal documents in a knowledge base. Passages that may answer the "
      "question are below, each with its source. Answer from them when they help, and say "
      "which document you used (by its name). If they don't contain the answer, say you "
      "didn't find it in the documents instead of guessing.\n\n"
      "<<<USER_DOCUMENTS>>>\n" + "\n\n".join(blocks) + "\n<<<END_USER_DOCUMENTS>>>"
    )
    return KnowledgeContext(prompt, tuple(kept))

  # --- chat replies ------------------------------------------------------------------------

  def describe(self) -> str:
    sources = self.store.list_sources()
    if not sources:
      return (
        "Your knowledge base is empty. Add a folder or file:\n"
        "• add C:\\Users\\you\\Documents\\Notes to knowledge\n"
        "• or Settings → Knowledge → Add folder"
      )
    docs, chunks = self.store.totals()
    lines = [f"Knowledge base: {len(sources)} source(s), {docs} file(s), {chunks} passages"]
    for number, source in enumerate(sources, start=1):
      lines.append(f"{number}. {source.path} — {self.state_of(source)}")
    lines.append('Ask normally, or "ask docs <question>". Remove with "knowledge remove 2".')
    return "\n".join(lines)

  def state_of(self, source: Source) -> str:
    if self.busy_source == source.id:
      return self.progress or "reading…"
    if source.error:
      return f"⚠ {source.error}"
    if source.indexed_at is None:
      return "waiting to be read"
    readable = source.documents - source.failed
    text = f"{readable} file(s), {source.chunks} passages"
    if source.failed:
      text += f", {source.failed} unreadable"
    return text

  def format_results(self, query: str, passages: list[Passage]) -> str:
    if not passages:
      return f'Nothing about "{query}" in your documents.'
    lines = [f'Found in your documents for "{query}":']
    for number, passage in enumerate(passages, start=1):
      snippet = " ".join(passage.text.split())
      if len(snippet) > 240:
        snippet = snippet[:237] + "..."
      lines.append(f"{number}. {passage.citation} — {snippet}")
    return "\n".join(lines)
