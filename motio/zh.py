"""Keywords in another language: a Scan keyword into Chinese before Douyin or Bilibili is searched, and the Trending
tab's Chinese keywords into Vietnamese (owner, 2026-12-29: "nếu ở platform trung quốc thì phải dịch sang tiếng trung
rồi hẵng quét", with a switch to keep the words as typed: "có option dịch hay không, chả hạn nhiều từ tiếng anh mà có
trên douyin thì không cần").

Claude Haiku with the dub's Anthropic key (the owner's pick for translations, 2026-12-29). It only translates words: it
never judges a video or an idea (CLAUDE.md). Each word is asked once and kept in the `word_tr` table, so scanning the
same keyword again costs nothing.
"""
import re
import time

from . import db, llm
from .i18n import tr

LANGS = {"zh": "Simplified Chinese (as typed in the Douyin or Bilibili search box)", "vi": "Vietnamese"}
MAX_WORDS = 60
MAX_LEN = 120
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
SYSTEM = ("You translate short search keywords for a video search box. Answer with JSON only: a list with one string "
          "per keyword, in the same order. Keep each answer as short as a search keyword (no explanation, no quotes, "
          "no hashtag sign). Keep names, brands and words that are used as they are in the target language.")


class TranslateError(Exception):
    pass


def is_chinese(text: str) -> bool:
    """The keyword already has Chinese characters: Douyin and Bilibili can be searched with it as it is."""
    return bool(_HAN.search(text or ""))


def ready() -> bool:
    from . import config
    return bool((config.env("ANTHROPIC_API_KEY") or "").strip())


def _cached(words: list[str], lang: str) -> dict[str, str]:
    if not words:
        return {}
    with db.conn() as c:
        rows = c.execute(f"SELECT src, out FROM word_tr WHERE lang=? AND src IN ({','.join('?' * len(words))})",
                         (lang, *words)).fetchall()
    return {r[0]: r[1] for r in rows}


def _ask(words: list[str], lang: str) -> list[str]:
    """Claude's translations of `words`, in order. Tests fake this."""
    prompt = (f"Translate each keyword into {LANGS[lang]}.\n\n" +
              "\n".join(f"{i + 1}. {w}" for i, w in enumerate(words)))
    out = llm.ask_json(prompt, SYSTEM, light=True, effort="low")
    if not isinstance(out, list) or len(out) != len(words):
        raise TranslateError(tr("Claude gave {n} translations for {total} keywords", n=len(out or []),
                                total=len(words)))
    return [" ".join(str(x or "").split())[:MAX_LEN] for x in out]


def translate(words: list[str], lang: str = "zh") -> dict[str, str]:
    """keyword → its translation, from the cache or one Claude call for the missing ones. TranslateError when no
    key is set or Claude cannot be reached."""
    if lang not in LANGS:
        raise ValueError(lang)
    clean = []
    for w in words:
        w = " ".join(str(w or "").split())[:MAX_LEN]
        if w and w not in clean:
            clean.append(w)
    clean = clean[:MAX_WORDS]
    known = _cached(clean, lang)
    todo = [w for w in clean if w not in known and not (lang == "zh" and is_chinese(w))]
    if todo:
        if not ready():
            raise TranslateError(tr("Translating keywords needs an Anthropic API key: add one in Settings → Dubbing"))
        try:
            got = _ask(todo, lang)
        except llm.LLMError as e:
            raise TranslateError(str(e)) from e
        now = time.time()
        with db._lock, db.conn() as c:
            c.executemany("INSERT OR REPLACE INTO word_tr (src, lang, out, at) VALUES (?, ?, ?, ?)",
                          [(w, lang, o, now) for w, o in zip(todo, got, strict=True) if o])
        known.update({w: o for w, o in zip(todo, got, strict=True) if o})
    return {w: (w if lang == "zh" and is_chinese(w) else known.get(w, w)) for w in clean}


def cached(words: list[str], lang: str = "vi") -> dict[str, str]:
    """The translations already kept, no Claude call."""
    return _cached([" ".join(str(w or "").split())[:MAX_LEN] for w in words][:500], lang)
