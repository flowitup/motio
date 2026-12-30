import os
import tempfile

# Dữ liệu test nằm trong thư mục tạm, không đụng data/ thật. Phải đặt trước khi import motio.
os.environ["MOTIO_DATA"] = tempfile.mkdtemp(prefix="motio-test-")

import pytest  # noqa: E402

from motio import settings  # noqa: E402


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    """Mỗi test bắt đầu không có settings.json và không có key trong môi trường."""
    settings.path().unlink(missing_ok=True)
    for k in settings.KEYS:
        monkeypatch.delenv(k, raising=False)
    yield
    settings.path().unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def no_douyin_network(monkeypatch):
    """f2 asks Douyin for a token as soon as it is imported, so no test loads it: a Douyin link falls back to the
    (faked) yt-dlp. tests/test_douyin.py fakes douyin._fetch and the CDN instead."""
    from motio import douyin

    def off():
        raise RuntimeError("f2 is switched off in tests")

    monkeypatch.setattr(douyin, "_f2", off)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """With NO_SKIP=1 (CI on Linux) a skipped test counts as a failure."""
    report = yield
    if os.environ.get("NO_SKIP") and report.skipped and not hasattr(report, "wasxfail"):
        report.outcome, report.longrepr = "failed", f"skipped, but CI must run it: {report.longrepr}"
    return report
