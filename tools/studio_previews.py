"""Make the style posters shown in the Studio picker: one still of each style's demo page (9:16), 270x480 JPEG, in
`motio/assets/studio/previews/<id>.jpg`. Needs Node.js and a Chrome / Chromium / Edge (MOTIO_CHROME). Re-run after the
styles change; styles that already have a poster are skipped unless `--force`.

    uv run python tools/studio_previews.py [--force] [style-id ...]
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motio import chrome, studio  # noqa: E402


def one(style_id: str, force: bool) -> str:
    dest = studio.ASSETS / "previews" / f"{style_id}.jpg"
    if dest.exists() and not force:
        return f"skip {style_id}"
    dest.parent.mkdir(exist_ok=True)
    tmp = studio.work() / "scenes" / f"_poster_{style_id}.jpg"
    tmp.parent.mkdir(exist_ok=True)
    try:
        page = f"styles/{style_id}/demo/index.html"
        studio._node("render.mjs", [page, "--aspect", "9:16", "--poster", str(tmp)], 240)
        with Image.open(tmp) as im:
            im.convert("RGB").resize((270, 480), Image.LANCZOS).save(dest, quality=80, optimize=True)
        return f"ok   {style_id}"
    except Exception as e:  # one broken style must not stop the rest
        return f"FAIL {style_id}: {str(e)[:120]}"
    finally:
        tmp.unlink(missing_ok=True)


def main(argv: list[str]) -> None:
    force = "--force" in argv
    ids = [a for a in argv if not a.startswith("--")] or [s["id"] for s in studio.catalog() if not s["heavy"]]
    if not chrome.find():
        sys.exit("No Chrome / Chromium / Edge found (set MOTIO_CHROME).")
    studio.work()
    with ThreadPoolExecutor(3) as pool:
        for line in pool.map(lambda i: one(i, force), ids):
            print(line, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
