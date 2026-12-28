import unicodedata

from motio import language, scan


def test_titles_in_each_language():
    cases = {
        "Món ăn đường phố Sài Gòn ngon nhất": "vi", "Cách làm bánh mì": "vi", "Thịt kho": "vi", "Bún bò Huế": "vi",
        "Recette facile de crêpes pour les enfants": "fr", "Crème brûlée": "fr", "Le meilleur gâteau": "fr",
        "Das beste Rezept für Kartoffelsalat": "de", "Schnelle Küche": "de",
        "How to make the best pizza": "en", "Amazing street food": "en", "Pho in Hanoi is the best": "en",
        "Just give me 5 more minutes 😭#learnfromkhaby": "en",
        unicodedata.normalize("NFD", "Hao cơm nhất vẫn là thịt kho tiêu"): "vi",
        "Hao cơm nhất vẫn là thịt kho tiêu. #reelschallenge #fb #nauan #reelsvideoシ": "vi",
        "街头美食 一定要试试": "zh", "为什么凌晨3点没有高铁": "zh",
    }
    for title, lang in cases.items():
        assert language.detect(title) == lang, title


def test_unsure_titles_are_empty():
    for title in ("", None, "😂😂", "#nauan #xuhuong", "ラーメン", "김치찌개", "Cómo hacer una paella", "12345"):
        assert language.detect(title) == "", title


def test_scan_rows_carry_the_language():
    clip = {"id": "tiktok:1", "site": "tiktok", "url": "https://t/1", "title": "Nấu ăn ngon mỗi ngày"}
    row = scan._row(clip, "#nauan")
    assert row["language"] == "vi"
