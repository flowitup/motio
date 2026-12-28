"""Engine messages in the UI language (motio/i18n.py): every English message has its Vietnamese."""
import ast
import string
from pathlib import Path

import pytest

from motio import accounts, facebook, i18n, settings, watch, youtube_api
from motio.i18n import VI, tr

ENGINE = Path(i18n.__file__).parent


def _literals(node: ast.AST) -> list[str]:
    """String literal(s) a message argument can be: "x", or "a" if c else "b"."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _literals(node.body) + _literals(node.orelse)
    return []


def _messages() -> dict[str, str]:
    """English messages the engine passes to tr(), with where they are."""
    found: dict[str, str] = {}
    for path in sorted(ENGINE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if name == "tr":
                args = [node.args[0]]
            else:
                continue
            for arg in args:
                for s in _literals(arg):
                    found.setdefault(s, f"{path.name}:{node.lineno}")
    for s in [watch.NOT_A_LIST, watch.UNSUPPORTED, watch.BILI_BLOCKED, watch.DROPPED_SITE, facebook.NEEDS_COOKIES,
              accounts.ONLY_DOUYIN, facebook.NEEDS_REELS_COOKIES, youtube_api.NO_KEY]:
        found.setdefault(s, "constant")
    return found


def _fields(s: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(s) if f is not None}


def test_every_message_has_vietnamese():
    missing = {s: where for s, where in _messages().items() if s not in VI}
    assert not missing, "add these to motio/i18n.py VI:\n" + "\n".join(f"{w}: {s!r}" for s, w in missing.items())


def test_no_unused_vietnamese():
    unused = set(VI) - set(_messages())
    assert not unused, f"VI entries no code uses (typo, or the English changed): {sorted(unused)}"


def test_vietnamese_keeps_the_fields():
    wrong = {en: vi for en, vi in VI.items() if _fields(en) != _fields(vi)}
    assert not wrong


def test_english_by_default():
    assert i18n.lang() == "en"
    assert tr("Source not found") == "Source not found"


def test_vietnamese_when_the_app_says_so():
    settings.update({"UI_LANG": "vi"})
    assert i18n.lang() == "vi"
    assert tr("Source not found") == VI["Source not found"]
    assert tr("not in the catalog") == "not in the catalog"  # thiếu bản dịch: giữ tiếng Anh
    settings.update({"UI_LANG": None})
    assert i18n.lang() == "en"


def test_ui_lang_is_validated():
    with pytest.raises(ValueError):
        settings.update({"UI_LANG": "fr"})
    settings.update({"UI_LANG": ""})  # trống = mặc định (tiếng Anh)
    assert i18n.lang() == "en"


def test_api_errors_follow_the_saved_language():
    from fastapi.testclient import TestClient

    from motio import api

    h = {"Authorization": "Bearer t"}
    with TestClient(api.create_app("t")) as c:
        assert c.patch("/api/watches/999999", headers=h, json={}).json()["detail"] == "Source not found"
        r = c.put("/api/settings", headers=h, json={"UI_LANG": "vi"})
        assert r.status_code == 200 and r.json()["UI_LANG"]["value"] == "vi"
        assert c.patch("/api/watches/999999", headers=h, json={}).json()["detail"] == VI["Source not found"]
        assert c.put("/api/settings", headers=h, json={"UI_LANG": "de"}).status_code == 400
