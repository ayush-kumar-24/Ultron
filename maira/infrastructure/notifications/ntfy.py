"""ntfy client: push notifications to the user's phone, now or at a later time.

ntfy (https://ntfy.sh, open source) keeps a scheduled message on its server and
delivers it at the set time, so the phone is reminded even when this PC is off.

- schedule: POST {server} with JSON {topic, message, title, delay, sequence_id}
- cancel:   DELETE {server}/{topic}/{sequence_id}  (only before delivery matters)

Publishing as JSON keeps Hindi / emoji intact (HTTP headers are ASCII-only).
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from loguru import logger

DEFAULT_SERVER = "https://ntfy.sh"
_TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TIMEOUT = 10.0


def new_topic() -> str:
  """A private, hard-to-guess topic name. Whoever knows it can read the pushes."""
  return "ultron-" + secrets.token_urlsafe(15).replace("_", "x").replace("-", "y")


def is_valid_topic(topic: str) -> bool:
  return bool(_TOPIC_RE.match(topic or ""))


@dataclass(frozen=True)
class PushResult:
  ok: bool
  detail: str = ""


class NtfyClient:
  def __init__(
    self,
    server: str = DEFAULT_SERVER,
    topic: str = "",
    *,
    token: str = "",
    transport: httpx.BaseTransport | None = None,
    timeout: float = _TIMEOUT,
  ) -> None:
    self.server = (server or DEFAULT_SERVER).strip().rstrip("/")
    self.topic = (topic or "").strip()
    self._token = (token or "").strip()
    self._client = httpx.Client(timeout=timeout, transport=transport)

  def is_configured(self) -> bool:
    return self.server.startswith(("http://", "https://")) and is_valid_topic(self.topic)

  def _headers(self) -> dict[str, str]:
    headers = {"User-Agent": "Ultron-assistant"}
    if self._token:
      headers["Authorization"] = f"Bearer {self._token}"
    return headers

  def publish(
    self,
    title: str,
    message: str,
    *,
    at: datetime | None = None,
    sequence_id: str | None = None,
    priority: int = 4,
    tags: tuple[str, ...] = ("alarm_clock",),
  ) -> PushResult:
    """Send now, or at ``at`` (ntfy.sh allows 10 seconds to 3 days ahead).

    Publishing again with the same ``sequence_id`` replaces a scheduled message.
    """
    if not self.is_configured():
      return PushResult(False, "phone not set up")
    body: dict = {
      "topic": self.topic,
      "title": title[:250],
      "message": message[:4000] or title,
      "priority": priority,
      "tags": list(tags),
    }
    if sequence_id:
      body["sequence_id"] = sequence_id
    if at is not None:
      if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
      body["delay"] = str(int(at.timestamp()))
    try:
      response = self._client.post(self.server, json=body, headers=self._headers())
    except httpx.HTTPError as exc:
      return PushResult(False, f"no connection to {self.server} ({type(exc).__name__})")
    if response.status_code >= 400:
      return PushResult(False, f"{self.server} said {response.status_code}: {_error_text(response)}")
    return PushResult(True, "sent")

  def cancel(self, sequence_id: str) -> PushResult:
    """Delete a message that has not been delivered yet (no-op once it is gone)."""
    if not self.is_configured():
      return PushResult(False, "phone not set up")
    url = f"{self.server}/{self.topic}/{sequence_id}"
    try:
      response = self._client.delete(url, headers=self._headers())
    except httpx.HTTPError as exc:
      return PushResult(False, f"no connection to {self.server} ({type(exc).__name__})")
    if response.status_code == 404:
      return PushResult(True, "already gone")
    if response.status_code >= 400:
      return PushResult(False, f"{self.server} said {response.status_code}: {_error_text(response)}")
    return PushResult(True, "cancelled")

  def close(self) -> None:
    try:
      self._client.close()
    except Exception:  # noqa: BLE001
      logger.debug("ntfy client close failed", exc_info=True)


def _error_text(response: httpx.Response) -> str:
  try:
    data = response.json()
    if isinstance(data, dict) and data.get("error"):
      return str(data["error"])[:200]
  except ValueError:
    pass
  return (response.text or "").strip()[:200] or response.reason_phrase
