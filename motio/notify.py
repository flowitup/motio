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
