"""Which language a video's title is in, from its letters and its most common words: no model, no download.

The Feed and Scan filter on it so a scan of Facebook or TikTok is not drowned in other countries' videos (owner,
2026-12-28: "không nhiều quá sẽ bị loãng"); no site lets a visitor choose a country, so the title's language is the
filter that works on every platform. It knows the languages Motio's sources and Content's videos are in:

- zh: Chinese characters make up a third of the letters (no Japanese kana, no Korean hangul).
- vi: letters only Vietnamese uses (ơ ư ă đ, tones under or over a vowel such as ạ ả ế ộ), else á í ó ú and its
  common words.
- fr, de, en: common short words, plus é è ç œ for French and ä ö ü ß for German. Spanish words count too, so a
  Spanish title is "" rather than Vietnamese.

A title it is not sure of (a few words with none of these, emoji, another language) is "": the filter hides it, so
choosing a language keeps fewer videos rather than wrong ones. Titles are short: expect some misses, never a crash.
"""
import re
import unicodedata

LANGUAGES = ("vi", "fr", "de", "en", "zh")

_VI = set("ơưăđạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịĩọỏốồổỗộớờởỡợụủũứừửữựỳỵỷỹ")
_VI_SOFT = set("áíóúýìò")  # Vietnamese tones French does not use (Spanish does: its words compete below)
_FR = set("èêçœàùûôîïëÿ")  # é is Vietnamese too, so it only counts once Vietnamese is ruled out
_DE = set("äöüß")
_WORDS = {
    "vi": {"của", "và", "là", "làm", "cách", "món", "ngon", "không", "người", "có", "những", "này", "một", "cho",
           "với", "ăn", "đi", "nhà", "các", "được", "trong", "khi", "mà", "thì", "rất", "quá", "nấu", "cơm", "mì"},
    "es": {"el", "los", "las", "y", "en", "con", "para", "por", "una", "es", "cómo", "qué", "más", "receta", "muy"},
    "fr": {"le", "la", "les", "des", "du", "un", "une", "et", "est", "pour", "avec", "dans", "sur", "pas", "qui",
           "que", "ce", "cette", "mon", "ma", "mes", "vous", "nous", "je", "tu", "il", "elle", "au", "aux", "comment",
           "recette", "très", "plus", "c'est", "j'ai", "d'un", "d'une", "l'", "chez", "sans", "tout", "voici"},
    "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "für", "ein", "eine", "einen", "ich", "du", "wir",
           "sie", "es", "auf", "den", "dem", "von", "zu", "wie", "was", "so", "auch", "nur", "noch", "mein", "dein",
           "rezept", "schnell", "einfach", "heute", "beim", "zum", "zur", "aus", "bei"},
    "en": {"the", "and", "of", "to", "in", "is", "you", "your", "how", "my", "with", "for", "this", "what", "why",
           "best", "new", "it", "on", "that", "are", "was", "at", "from", "i", "we", "they", "can", "make", "made",
           "easy", "day", "life", "food", "recipe", "world", "most", "first", "ever", "when", "who", "will", "get",
           "just", "me", "more", "not", "be", "all", "out", "up", "one", "like", "time", "love", "go", "have", "our",
           "if", "but", "or", "an", "no", "too", "really", "been", "got", "getting", "gonna", "don't", "i'm"},
}
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")


def _han(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf"


def detect(text: str | None) -> str:
    """One of LANGUAGES, or "" when the text does not say clearly."""
    text = unicodedata.normalize("NFC", text or "").lower()  # some sites send ơ as o + a combining mark
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return ""
    kana = sum("\u3040" <= ch <= "\u30ff" or "\uac00" <= ch <= "\ud7af" for ch in letters)
    if kana * 5 >= len(letters):
        return ""  # Japanese or Korean (one シ used as a smiley does not count)
    han = sum(_han(ch) for ch in letters)
    if han >= 2 and han * 3 >= len(letters):
        return "zh"
    vi = sum(ch in _VI for ch in letters)
    if vi >= 2 or (vi and len(letters) < 25):
        return "vi"
    words = [w.strip("'") for w in _WORD.findall(text)]
    score = {lang: sum(w in common for w in words) for lang, common in _WORDS.items()}
    score["vi"] += sum(ch in _VI_SOFT for ch in letters)
    score["fr"] += sum(ch in _FR for ch in letters) + (1 if "é" in text and not score["en"] else 0)
    score["de"] += 2 * sum(ch in _DE for ch in letters)
    best = max(score, key=lambda k: score[k])
    if not score[best] or list(score.values()).count(score[best]) > 1 or best not in LANGUAGES:
        return ""
    return best
