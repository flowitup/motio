"""CLI: uv run python -m motio [watch "<channel link | account link | keywords>" [site] | check | clips | engine ...]

watch: follow a source, then check it once. check: check every followed source. clips: the latest new videos.
engine: the JSON API for the app and the connector for Claude (see docs/CONNECTOR.md)."""
import argparse
import json
import os
import platform
import socket
import sys
import threading
import time

from . import db


def _utf8_console() -> None:
    """Console / pipe trên Windows mặc định cp1252: in tiếng Việt sẽ lỗi UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str]) -> None:
    _utf8_console()
    cmd = argv[0] if argv else "engine"
    if cmd == "engine":
        engine(argv[1:])
        return
    if cmd == "watch":  # watch "<link kênh / playlist | từ khoá>" [youtube | bilibili]: thêm nguồn rồi kiểm tra
        from . import watch
        try:
            wid = watch.add(argv[1] if len(argv) > 1 else "", argv[2] if len(argv) > 2 else "youtube")
        except ValueError as e:
            sys.exit(str(e))
        print(json.dumps(watch.check_all([wid]), ensure_ascii=False, indent=1))
        _print_clips(wid)
    elif cmd == "check":  # kiểm tra mọi nguồn theo dõi đang bật
        from . import watch
        print(json.dumps(watch.check_all(), ensure_ascii=False, indent=1))
    elif cmd == "clips":
        _print_clips()
    else:
        sys.exit(__doc__)


def _print_clips(watch_id: int | None = None) -> None:
    for c in db.list_clips("new", watch_id, 30):
        print(f"{c['id']:<28} {c['title']}  ({c['watch_name']})")


LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _work_in_data() -> None:
    """Run in the data folder. The desktop app starts the engine in C:\\Windows\\system32 (Windows) or / (macOS),
    where nothing may be written: a library that writes a temp file "here" (yt-dlp's format check) then fails, and on
    Windows CPython's tempfile even retries for ever, so a download stood at "downloading" (2026-12-29)."""
    from . import config
    try:
        config.DATA.mkdir(parents=True, exist_ok=True)
        os.chdir(config.DATA)
    except OSError as e:
        print(f"motio: cannot work in {config.DATA}: {e}", file=sys.stderr)


_DATA_LOCK = None  # the open engine.lock, held for the engine's whole life


def lock_data() -> bool:
    """Hold `engine.lock` in the data folder; False when another engine already holds it. Two engines on one data
    folder write to one SQLite file and run the same scheduled checks twice. On Windows the app that the installer
    reopens after an in-app update started its own engine next to the background one (2026-12-29)."""
    global _DATA_LOCK
    from . import config
    f = open(config.DATA / "engine.lock", "a+b")
    try:
        if platform.system() == "Windows":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _DATA_LOCK = f
    return True


def release_data() -> None:
    """Let go of engine.lock (the OS does it anyway when the process ends)."""
    global _DATA_LOCK
    if _DATA_LOCK:
        _DATA_LOCK.close()
        _DATA_LOCK = None


def engine(argv: list[str]) -> None:
    """Chạy engine API. In đúng một dòng JSON {"event":"ready",...} ra stdout khi đã nhận kết nối."""
    ap = argparse.ArgumentParser(prog="motio engine")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0, help="0 = pick a free port")
    ap.add_argument("--token", default=os.getenv("MOTIO_TOKEN", ""),
                    help="required when --host is not loopback; defaults to MOTIO_TOKEN (server, Docker)")
    ap.add_argument("--headless", action="store_true", help="run in the background 24/7 (Windows machine)")
    ap.add_argument("--exit-with-stdin", action="store_true",
                    help="exit when stdin closes (the parent app died); used when the desktop app starts the engine")
    a = ap.parse_args(argv)
    if a.host not in LOOPBACK and not a.token:
        sys.exit("--token is required when --host is not loopback")

    import secrets

    import uvicorn

    from . import __version__, api, config
    from .i18n import tr
    _work_in_data()
    if not lock_data():
        # Thay cho dòng ready: app đọc dòng này và hiện lỗi, rồi engine thoát.
        msg = tr("Another Motio engine is already using {folder}. Close the other one first, or point this app at it "
                 "in Settings → Remote engine.", folder=str(config.DATA))
        print(json.dumps({"event": "error", "message": msg}), flush=True)
        sys.exit(3)
    token = a.token or secrets.token_urlsafe(24)
    family = socket.AF_INET6 if ":" in a.host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((a.host, a.port))
    port = sock.getsockname()[1]

    server = uvicorn.Server(uvicorn.Config(api.create_app(token, headless=a.headless), log_level="warning",
                                           access_log=False))
    ready = {"event": "ready", "port": port, "version": __version__}
    if not a.token:
        ready["token"] = token  # tự sinh: người gọi cần biết để dùng

    def announce():
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.02)
        out = sys.stdout
        sys.stdout = sys.stderr  # sau dòng ready, mọi print lạc đều sang stderr
        out.write(json.dumps(ready) + "\n")
        out.flush()

    def watch_stdin():
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except (OSError, ValueError):
            pass
        server.should_exit = True

    threading.Thread(target=announce, daemon=True).start()
    if a.exit_with_stdin:
        threading.Thread(target=watch_stdin, daemon=True).start()
    server.run(sockets=[sock])


if __name__ == "__main__":
    main(sys.argv[1:])
