"""Đóng gói engine thành thư mục chạy được (PyInstaller onedir) + ffmpeg/ffprobe/deno trong bin/.

uv run --group build python tools/build_engine.py
→ app/src-tauri/resources/motio-engine/motio-engine[.exe]  (Tauri đưa cả thư mục vào bản cài)

"""
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app/src-tauri/resources"
WORK = ROOT / "build/pyinstaller"
NAME = "motio-engine"


def main() -> None:
    args = [sys.executable, "-m", "PyInstaller", str(ROOT / "tools/engine_entry.py"),
            "--name", NAME, "--onedir", "--console", "--noconfirm", "--clean",
            "--distpath", str(OUT), "--workpath", str(WORK), "--specpath", str(WORK),
            "--paths", str(ROOT),
            "--collect-submodules", "motio", "--collect-submodules", "yt_dlp",
            "--collect-submodules", "uvicorn", "--collect-all", "yt_dlp_ejs",
            # the connector for Claude (motio/connector.py) imports the MCP SDK lazily;
            # not all of `mcp`: mcp.cli needs typer, which is not installed
            "--collect-submodules", "mcp.server", "--collect-submodules", "mcp.shared",
            "--collect-submodules", "mcp.types",
            "--collect-all", "f2",  # f2 reads its yaml config and locale files from disk
            "--exclude-module", "tkinter"]
    if (OUT / NAME).exists():
        shutil.rmtree(OUT / NAME)
    subprocess.run(args, check=True, cwd=ROOT)
    subprocess.run([sys.executable, str(ROOT / "tools/fetch_ffmpeg.py"), str(OUT / NAME / "bin")], check=True)
    win = platform.system() == "Windows"
    subprocess.run([str(OUT / NAME / "bin" / ("deno.exe" if win else "deno")), "--version"], check=True)
    if not any("yt_dlp_ejs" in f.parts for f in (OUT / NAME).rglob("*.js")):
        raise SystemExit("yt-dlp-ejs scripts are missing from the bundle: YouTube downloads will fail")
    if not any(p.parent.parent.name == "f2" for p in (OUT / NAME).rglob("conf.yaml")):
        raise SystemExit("f2 config files are missing from the bundle: Douyin downloads will fall back to yt-dlp")
    exe = OUT / NAME / (NAME + (".exe" if win else ""))
    print(f"Engine: {exe}")


if __name__ == "__main__":
    main()
