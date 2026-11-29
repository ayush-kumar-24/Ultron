"""Chat commands for the knowledge base (typed or spoken).

- add C:\\Docs\\Notes to knowledge     · knowledge add D:\\office\\policy.pdf
- my documents / knowledge list        · knowledge remove 2
- reindex knowledge                    · search docs rent agreement
- ask docs what is my policy number?   · /docs ... · mere documents me ...

``handle`` returns None when the message is not about the knowledge base.
A reply with ``ask`` set means: answer this question from the documents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from maira.modules.knowledge_base.service import KnowledgeService

_F = re.IGNORECASE
_KB = r"(?:knowledge(?:\s*base)?|kb|documents?|docs)"

_ADD = [
  re.compile(r"^(?:please\s+)?(?:add|index|learn|read)\s+(?P<path>.+?)\s+(?:to|in|into)\s+(?:my\s+|the\s+)?"
             + _KB + r"$", _F),
  re.compile(r"^(?:knowledge|kb|docs?)\s+add\s+(?P<path>.+)$", _F),
  re.compile(r"^(?P<path>.+?)\s+(?:ko\s+)?(?:knowledge(?:\s*base)?|kb)\s+(?:me|mein|main)\s+"
             r"(?:add|daal|dal)(?:\s*(?:karo|kar\s+do|do|dena))?$", _F),
]
_LIST = re.compile(
  r"^(?:(?:show|list|see)\s+)?(?:my\s+|the\s+)?(?:knowledge(?:\s*base)?|kb)(?:\s+(?:sources|list|status|folders))?$"
  r"|^(?:(?:show|list)\s+)?my\s+(?:documents|docs)$|^(?:show|list)\s+(?:the\s+)?(?:documents|docs)$"
  r"|^(?:what(?:'s|\s+is)\s+in\s+my\s+(?:knowledge(?:\s*base)?|kb|documents))$"
  r"|^(?:knowledge|kb|docs?)\s+(?:list|sources|status)$"
  r"|^mere\s+(?:documents|docs)(?:\s+(?:dikhao|batao))?$",
  _F,
)
_REMOVE = [
  re.compile(r"^(?:knowledge|kb|docs?)\s+(?:remove|delete|forget)\s+(?P<ref>.+)$", _F),
  re.compile(r"^(?:please\s+)?(?:remove|delete|forget)\s+(?P<ref>.+?)\s+from\s+(?:my\s+|the\s+)?" + _KB + r"$", _F),
]
_REINDEX = re.compile(
  r"^(?:re-?index|refresh|update|rescan|re-?read)\s+(?:my\s+|the\s+)?" + _KB + r"$"
  r"|^(?:knowledge|kb|docs?)\s+(?:re-?index|refresh|update|rescan)$",
  _F,
)
_SEARCH = [
  re.compile(r"^(?:search|find|look\s+up)\s+(?:in\s+)?(?:my\s+|the\s+)?(?:knowledge(?:\s*base)?|kb|documents|docs|files)"
             r"\s*(?:for\s+)?[:\-]?\s+(?P<q>.+)$", _F),
  re.compile(r"^(?:knowledge|kb|docs?)\s+(?:search|find)\s+(?P<q>.+)$", _F),
]
_ASK = [
  re.compile(r"^(?:ask|from)\s+(?:my\s+|the\s+)?(?:knowledge(?:\s*base)?|kb|documents|docs|files)\s*[:,\-]?\s+(?P<q>.+)$", _F),
  re.compile(r"^(?:according\s+to|based\s+on|using|check)\s+my\s+(?:documents|docs|files|knowledge(?:\s*base)?)"
             r"\s*[:,\-]?\s+(?P<q>.+)$", _F),
  re.compile(r"^(?:mere|meri)\s+(?:documents?|files?|docs)\s+(?:me|mein|main|se)\s+(?P<q>.+)$", _F),
  re.compile(r"^/(?:docs?|kb|knowledge)\s+(?P<q>.+)$", _F),
]
# Something that looks like a path, so "add milk to my documents" is not a command.
_PATHLIKE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/|~|\.{1,2}[\\/])|[\\/]")


@dataclass(frozen=True)
class KnowledgeReply:
  text: str = ""
  ask: str | None = None  # answer this question from the documents


class KnowledgeChat:
  def __init__(self, service: KnowledgeService) -> None:
    self._kb = service

  def handle(self, text: str) -> KnowledgeReply | None:
    message = " ".join(text.strip().split())
    if not message or not self._kb.enabled:
      return None
    for pattern in _ADD:
      match = pattern.match(message)
      if match and _PATHLIKE.search(match.group("path").strip().strip('"')):
        return KnowledgeReply(self._kb.add(match.group("path")).message)
    if _LIST.match(message):
      return KnowledgeReply(self._kb.describe())
    for pattern in _REMOVE:
      match = pattern.match(message)
      if match:
        return KnowledgeReply(self._remove(match.group("ref")))
    if _REINDEX.match(message):
      if not self._kb.sources():
        return KnowledgeReply(self._kb.describe())
      self._kb.reindex()
      return KnowledgeReply("Re-reading your documents in the background — changed files will be picked up.")
    for pattern in _SEARCH:
      match = pattern.match(message)
      if match:
        query = match.group("q").strip(" ?")
        return KnowledgeReply(self._kb.format_results(query, self._kb.search(query, k=5)))
    for pattern in _ASK:
      match = pattern.match(message)
      if match:
        return KnowledgeReply(ask=match.group("q").strip())
    return None

  def _remove(self, ref: str) -> str:
    source = self._kb.find_source(ref)
    if source is None:
      return f'No knowledge source matches "{ref}". Say "my documents" to see the list.'
    self._kb.remove(source.id)
    return f"Removed {source.path} from your knowledge base."
