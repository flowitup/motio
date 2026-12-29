"""Vietnamese titles for Douyin and Bilibili videos: a small line under each title in the app (owner, 2026-12-29: "Trên
tab douyin và bilibili, bạn thêm cho tôi phần dịch phụ đề sang tiếng việt, sẽ có dòng chữ nhỏ tiếng việt dưới titre mỗi
video").

Claude Haiku translates them with the dub's Anthropic key (the owner's pick, 2026-12-29: "Claude Haiku, dùng khoá lồng
tiếng"). It only translates: what a video is worth is still the Content project's call. Without a key nothing is
translated and the app shows the title alone. Each title is translated once and kept (`clip.title_vi`); about 40 titles
go in one request, a few thousandths of a dollar.
"""
import json
import logging

from . import config, db, llm

log = logging.getLogger("motio.translate")
BATCH = 40
SYSTEM = (
    "You translate short Chinese video titles from Douyin and Bilibili into natural, everyday Vietnamese for a "
    "Vietnamese reader skimming a list. Keep people, shows, films and games recognisable: their usual Vietnamese name "
    "when there is one, else the Hán-Việt reading or the original. Translate hashtag words without the # sign and drop "
    "hashtags that only repeat the title. One short line per title, no notes. Answer with a JSON array of strings "
    "only: one translation per title, in the same order, as many as there are titles.")


def ready() -> bool:
    return bool((config.env("ANTHROPIC_API_KEY") or "").strip())


def vietnamese(ids: list[str]) -> int:
    """Translate the titles of the Douyin and Bilibili videos among `ids` that have none yet; how many were. A failed
    request is logged and the rest left for the next read: the list never waits on it."""
    if not ready():
        return 0
    todo = db.titles_to_translate(ids)
    done = 0
    for i in range(0, len(todo), BATCH):
        part = todo[i:i + BATCH]
        try:
            out = llm.ask_json(json.dumps([title for _, title in part], ensure_ascii=False), SYSTEM, light=True,
                               effort="low")
        except (llm.LLMError, json.JSONDecodeError) as e:
            log.warning("Vietnamese titles failed: %s", e)
            break
        if not isinstance(out, list) or len(out) != len(part):
            log.warning("Vietnamese titles: %d answers for %d titles", len(out) if isinstance(out, list) else -1,
                        len(part))
            continue
        titles = {cid: " ".join(str(vi).split())[:300] for (cid, _), vi in zip(part, out, strict=True)
                  if isinstance(vi, str) and vi.strip()}
        db.set_titles_vi(titles)
        done += len(titles)
    return done
