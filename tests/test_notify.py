"""Thông báo Slack (motio/notify.py): link hợp lệ, gửi / lỗi, nội dung từng loại tin, nút gửi thử."""
import httpx
import pytest

from motio import notify, settings

URL = "https://hooks.slack.com/services/T0/B0/xyz"
H = {"Authorization": "Bearer t"}


@pytest.mark.parametrize("url,ok", [
    (URL, True),
    ("https://hooks.slack.com/triggers/T0/1/abc", True),
    ("", False),
    ("http://hooks.slack.com/services/T0/B0/xyz", False),  # không https
    ("https://hooks.slack.com/", False),  # thiếu đường dẫn
    ("https://hooks.slack.com:8443/services/T0/B0/xyz", False),
    ("https://hooks.slack.com.evil.test/services/T0/B0/xyz", False),
    ("https://evil.test/hooks.slack.com/services/T0/B0/xyz", False),
    ("https://user@hooks.slack.com@evil.test/services/T0/B0/xyz", False),
    ("http://127.0.0.1:8765/api", False),
])
def test_only_slack_incoming_webhook_links_are_accepted(url, ok):
    assert notify.valid(url) is ok


def test_settings_reject_a_bad_link_and_mask_the_good_one():
    with pytest.raises(ValueError, match="hooks.slack.com"):
        settings.update({"SLACK_WEBHOOK_URL": "http://127.0.0.1:8765/api"})
    assert not notify.enabled()
    pub = settings.update({"SLACK_WEBHOOK_URL": URL})["SLACK_WEBHOOK_URL"]
    assert pub["secret"] and pub["value"] == "••••" + URL[-4:] and notify.enabled()
    settings.update({"SLACK_WEBHOOK_URL": "••••" + URL[-4:]})  # giá trị đã che: giữ nguyên, không kiểm tra lại
    assert notify.webhook() == URL
    settings.update({"SLACK_WEBHOOK_URL": ""})  # xoá = tắt
    assert not notify.enabled()


def test_escape_keeps_titles_from_pinging_the_channel():
    assert notify.escape("<!channel> A & B <https://x|y>") == "&lt;!channel&gt; A &amp; B &lt;https://x|y&gt;"


def test_send_posts_the_text_and_reports_slack_errors(monkeypatch):
    seen = []
    status = [200]

    def handler(req):
        seen.append((str(req.url), req.content))
        return httpx.Response(status[0], text="ok" if status[0] == 200 else "no_service")

    monkeypatch.setattr(notify, "_transport", httpx.MockTransport(handler))
    with pytest.raises(notify.NotifyError, match="not set"):
        notify.send("x")
    assert not seen
    settings.update({"SLACK_WEBHOOK_URL": URL})
    notify.send("Bonjour")
    assert seen == [(URL, b'{"text":"Bonjour"}')]
    status[0] = 404
    with pytest.raises(notify.NotifyError, match="404 no_service"):
        notify.send("x")

    def down(req):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(notify, "_transport", httpx.MockTransport(down))
    with pytest.raises(notify.NotifyError, match="Could not reach Slack"):
        notify.send("x")


def test_nothing_happens_without_a_webhook(monkeypatch):
    def boom(req):
        raise AssertionError("no request expected")

    monkeypatch.setattr(notify, "_transport", httpx.MockTransport(boom))
    assert not notify.enabled()  # không có webhook: không gửi gì
