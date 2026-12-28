"""Thông báo Slack: engine gửi một tin tới Incoming Webhook của chủ máy (SLACK_WEBHOOK_URL trong Cài đặt) khi nguồn
theo dõi có video mới hoặc project Content đánh dấu một video đã làm. Chạy trong engine nên vẫn báo khi app đã đóng.

Chỉ nhận link https://hooks.slack.com/…: engine không bị dùng để gọi tới địa chỉ khác. Gửi lỗi (mất mạng, link bị
thu hồi…) chỉ ghi log, không làm hỏng việc đang chạy; nút "Send a test message" trong Cài đặt báo lỗi thật.
"""
import logging
from urllib.parse import urlparse

import httpx

from . import settings
from .i18n import tr

log = logging.getLogger("motio.notify")

HOST = "hooks.slack.com"
_transport: httpx.BaseTransport | None = None  # test thay bằng httpx.MockTransport


class NotifyError(Exception):
    pass


def webhook() -> str:
    return (settings.get("SLACK_WEBHOOK_URL") or "").strip()


def valid(url: str) -> bool:
    """Link Incoming Webhook của Slack: https, đúng host, có đường dẫn."""
    try:
        u = urlparse(url)
        return u.scheme == "https" and u.hostname == HOST and u.port is None and len(u.path) > 1
    except ValueError:
        return False


def enabled() -> bool:
    return valid(webhook())


def escape(text: str) -> str:
    """Slack đọc & < > là cú pháp (link, @channel…): tiêu đề lấy từ nguồn bên ngoài nên phải che đi."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def send(text: str) -> None:
    """Gửi một tin tới webhook đã lưu. Ném NotifyError (đã dịch) khi chưa cấu hình hoặc Slack từ chối."""
    url = webhook()
    if not valid(url):
        raise NotifyError(tr("Slack webhook is not set, or is not a https://hooks.slack.com/… link"))
    try:
        with httpx.Client(timeout=10, transport=_transport) as c:
            r = c.post(url, json={"text": text})
    except httpx.HTTPError as e:
        raise NotifyError(tr("Could not reach Slack: {error}", error=str(e)[:200])) from e
    if r.status_code != 200:  # Slack trả chữ ngắn: invalid_token, no_service, channel_is_archived…
        raise NotifyError(tr("Slack refused the message: {error}", error=f"{r.status_code} {r.text[:120]}".strip()))


def _line(c: dict) -> str:
    """One video as a Slack line: hotness, linked title, channel. The title is someone else's text: escaped."""
    title = escape((c.get("title") or c.get("id") or "")[:120])
    url = c.get("url") or ""
    link = f"<{url}|{title}>" if url.startswith("https://") and "|" not in url and ">" not in url else title
    hot = f"🔥{c['hot']} " if c.get("hot") is not None else ""
    who = f" · {escape(str(c['uploader'])[:60])}" if c.get("uploader") else ""
    return f"• {hot}{link}{who}"


def new_videos(clips: list[dict], top: int = 5) -> None:
    """A scheduled check found new videos on followed sources: one message with the hottest few. Never raises."""
    if not clips or not enabled():
        return
    best = sorted(clips, key=lambda c: -(c.get("hot") or 0))[:top]
    text = "\n".join([tr("Motio: {n} new videos on the sources you follow", n=len(clips)), *map(_line, best)])
    try:
        send(text)
    except NotifyError as e:
        log.warning("Slack alert not sent: %s", e)


def idea_done(c: dict) -> None:
    """Content says it made a video from a picked idea (the connector's mark_done). Never raises."""
    if not enabled():
        return
    text = tr("Content made a video from this idea:") + "\n" + _line(c)
    url = c.get("done_url") or ""
    if url.startswith("https://") and "|" not in url and ">" not in url:
        text += "\n" + tr("Its video: {url}", url=url)
    try:
        send(text)
    except NotifyError as e:
        log.warning("Slack alert not sent: %s", e)
