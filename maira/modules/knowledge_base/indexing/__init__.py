"""Document indexing pipeline — read files, split into passages for search."""

from maira.modules.knowledge_base.indexing.chunker import Chunk, chunk_sections
from maira.modules.knowledge_base.indexing.extract import (
  ExtractError,
  Section,
  extract_sections,
  is_supported,
  supported_suffixes,
)

__all__ = [
  "Chunk",
  "ExtractError",
  "Section",
  "chunk_sections",
  "extract_sections",
  "is_supported",
  "supported_suffixes",
]
