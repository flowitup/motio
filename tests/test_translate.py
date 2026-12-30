"""Vietnamese titles for Douyin and Bilibili videos (motio/translate.py). Claude is faked: no request leaves."""
import time

from motio import db, llm, market, translate


def _row(site: str, vid: str, title: str, rank: int = 1) -> dict:
    return {"id": f"{site}:{vid}", "site": site, "url": f"https://example.com/{vid}", "title": title, "rank": rank}


def test_titles_are_translated_once_for_douyin_and_bilibili_only(monkeypatch):
    rows = [_row("douyin", "d1", "一口气看完8部《鬼吹灯》"), _row("douyin", "d2", "打铁")]
    db.market_save("douyin:featured", rows, None)
    db.market_save("youtube:FR:0", [_row("youtube", "y1", "Recette")], None)
    asked = []

    def ask(prompt, system, **kw):
        asked.append((prompt, kw))
        return ["Xem liền 8 phần Ma Thổi Đèn", "  Rèn   sắt "]

    monkeypatch.setattr(translate, "ready", lambda: True)
    monkeypatch.setattr(llm, "ask_json", ask)
    assert translate.vietnamese(["douyin:d1", "youtube:y1", "douyin:d2"]) == 2
    assert asked[0][0] == '["一口气看完8部《鬼吹灯》", "打铁"]' and asked[0][1]["light"]  # Haiku, YouTube left out
    assert db.get_clip("douyin:d2")["title_vi"] == "Rèn sắt"
    assert db.get_clip("youtube:y1")["title_vi"] is None
    assert translate.vietnamese(["douyin:d1", "douyin:d2"]) == 0 and len(asked) == 1  # kept: never asked again
    assert db.market_clips("douyin:featured")[0]["title_vi"] == "Xem liền 8 phần Ma Thổi Đèn"  # the app gets it


def test_no_key_or_a_bad_answer_translates_nothing(monkeypatch):
    db.market_save("bilibili:popular", [_row("bilibili", "b1", "原神")], None)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: ["Genshin", "extra"])
    monkeypatch.setattr(translate, "ready", lambda: False)
    assert translate.vietnamese(["bilibili:b1"]) == 0
    monkeypatch.setattr(translate, "ready", lambda: True)
    assert translate.vietnamese(["bilibili:b1"]) == 0  # two answers for one title: left for the next read

    def down(*a, **k):
        raise llm.LLMError("No Anthropic API key")

    monkeypatch.setattr(llm, "ask_json", down)
    assert translate.vietnamese(["bilibili:b1"]) == 0
    assert db.get_clip("bilibili:b1")["title_vi"] is None


def test_a_market_read_of_a_chinese_list_translates_it(monkeypatch):
    from motio import trending
    monkeypatch.setattr(trending, "market_pool", lambda: [{**_row("bilibili", "b7", "原神"), "pubdate": time.time()}])
    seen = []
    monkeypatch.setattr(translate, "vietnamese", lambda ids: seen.append(ids) or 0)
    market.refresh("bilibili:popular")
    assert seen == [["bilibili:b7"]]
    monkeypatch.setattr(translate, "vietnamese", lambda ids: 1 / 0)  # a failure never loses the list
    market.refresh("bilibili:popular")
    assert [c["id"] for c in db.market_clips("bilibili:popular")] == ["bilibili:b7"]
    assert not (db.market_meta(["bilibili:popular"])["bilibili:popular"]["error"])
