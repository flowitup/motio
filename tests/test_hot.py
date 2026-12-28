"""How hot a video is (motio/hot.py): from its own numbers only."""
from motio import hot

NOW = 1_800_000_000.0


def test_no_numbers_no_score():
    assert hot.score({}, NOW) is None
    assert hot.score({"views": 0, "likes": None}, NOW) is None


def test_faster_and_more_liked_is_hotter():
    fresh = hot.score({"views": 100_000, "pubdate": NOW - 3600}, NOW)
    old = hot.score({"views": 100_000, "pubdate": NOW - 30 * 86400}, NOW)
    liked = hot.score({"views": 100_000, "likes": 10_000, "comments": 1000, "pubdate": NOW - 30 * 86400}, NOW)
    assert 0 <= old < liked and old < fresh <= 100


def test_unknown_age_is_a_week_and_minutes_count_as_an_hour():
    week = hot.score({"views": 5000, "pubdate": NOW - 7 * 86400}, NOW)
    assert hot.score({"views": 5000}, NOW) == week
    just_posted = hot.score({"views": 5000, "pubdate": NOW - 60}, NOW)
    assert just_posted == hot.score({"views": 5000, "pubdate": NOW - 3600}, NOW)


def test_likes_only_and_bad_numbers():
    assert hot.score({"likes": 2000, "pubdate": NOW - 86400}, NOW) > 0
    assert hot.score({"views": "garbage", "likes": 10}, NOW) is not None
