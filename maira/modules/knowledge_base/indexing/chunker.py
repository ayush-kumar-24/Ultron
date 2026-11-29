"""Split document text into overlapping passages that fit in a prompt."""

from __future__ import annotations

import re
from dataclasses import dataclass

from maira.modules.knowledge_base.indexing.extract import Section

TARGET_CHARS = 900
OVERLAP_CHARS = 150
MAX_CHUNKS_PER_DOCUMENT = 4000

# Sentence ends: . ! ? and the Hindi danda । followed by space.
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
_BLANK_LINES = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Chunk:
  ord: int
  text: str
  location: str = ""


def _pieces(text: str, target: int) -> list[str]:
  """Paragraphs, then sentences, then hard cuts — each at most ``target`` chars."""
  pieces: list[str] = []
  for para in _BLANK_LINES.split(text):
    para = re.sub(r"[ \t]+", " ", para).strip()
    if not para:
      continue
    if len(para) <= target:
      pieces.append(para)
      continue
    for sentence in _SENTENCE_END.split(para):
      sentence = sentence.strip()
      while len(sentence) > target:
        cut = sentence.rfind(" ", 0, target)
        cut = cut if cut > target // 2 else target
        pieces.append(sentence[:cut].strip())
        sentence = sentence[cut:].strip()
      if sentence:
        pieces.append(sentence)
  return pieces


def _tail(text: str, size: int) -> str:
  """The last ~``size`` characters, starting at a word boundary."""
  if len(text) <= size:
    return text
  tail = text[-size:]
  space = tail.find(" ")
  return tail[space + 1:] if 0 <= space < size // 2 else tail


def chunk_sections(
  sections: list[Section],
  *,
  target: int = TARGET_CHARS,
  overlap: int = OVERLAP_CHARS,
) -> list[Chunk]:
  chunks: list[Chunk] = []
  for section in sections:
    current = ""
    fresh = 0  # characters in ``current`` that are not overlap from the last chunk
    for piece in _pieces(section.text, target):
      if current and fresh and len(current) + 1 + len(piece) > target:
        chunks.append(Chunk(len(chunks), current, section.location))
        if len(chunks) >= MAX_CHUNKS_PER_DOCUMENT:
          return chunks
        current = _tail(current, overlap) if overlap else ""
        fresh = 0
      current = f"{current}\n{piece}" if current else piece
      fresh += len(piece)
    if current and fresh:
      chunks.append(Chunk(len(chunks), current, section.location))
  return chunks
