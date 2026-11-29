"""Knowledge base port — document indexing, local search, and file reading."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class KnowledgeBase(ABC):
  @abstractmethod
  def add(self, path: str, *, index: bool = True) -> Any:
    """Add a folder or file to the knowledge base (indexed in the background)."""

  @abstractmethod
  def remove(self, source_id: str) -> bool:
    """Forget a source and everything indexed from it."""

  @abstractmethod
  def reindex(self, source_id: str | None = None) -> None:
    """Re-read changed files of one source, or of all sources."""

  @abstractmethod
  def search(self, query: str, k: int = 5) -> list[Any]:
    """Best-matching passages for a query."""

  @abstractmethod
  def context_for(self, question: str, *, explicit: bool = False, voice: bool = False) -> Any:
    """Prompt text with passages that help answer the question, or None."""
