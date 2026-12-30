"""Builds `motio-asr`, the program the dub listens with (asr/, around github.com/dkaraush/tinyasr), and copies it
to a folder.

uv run python tools/build_asr.py [<out_dir>]      (default: asr/bin)
→ <out_dir>/motio-asr[.exe]
uv run python tools/build_asr.py --smoke [<out_dir>]
→ then downloads the files of a first dub into a temporary data folder and runs both commands on 2 s of silence (CI)

The library comes at the commit pinned in motio/asr.py (TINYASR_REV), fetched without its models (the repository is
1.3 GB, mostly models): only src/, include/, Cargo.toml and LICENSE. Needs git and Rust (cargo). The engine downloads
the model files it needs at first use, checked against the SHA-256 in motio/asr.py.
"""
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRATE = ROOT / "asr"
SRC = CRATE / ".tinyasr"
sys.path.insert(0, str(ROOT))


def _pin(name: str) -> str:
    """A constant of motio/asr.py, read as text: the Docker build has only the standard library, not the engine's."""
    m = re.search(rf'^{name} = "([^"]+)"', (ROOT / "motio/asr.py").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit(f"{name} not found in motio/asr.py")
    return m.group(1)


TINYASR_REPO, TINYASR_REV = _pin("TINYASR_REPO"), _pin("TINYASR_REV")


def git(*args: str, cwd: Path = SRC) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def fetch() -> None:
    """The library's sources at TINYASR_REV in asr/.tinyasr (kept between builds; fetched again when the pin moves)."""
    if (SRC / ".git").is_dir():
        try:
            if git("rev-parse", "HEAD") == TINYASR_REV:
                return
        except subprocess.CalledProcessError:
            pass
        shutil.rmtree(SRC)
    SRC.mkdir(parents=True)
    git("init", "-q")
    git("remote", "add", "origin", TINYASR_REPO)
    git("sparse-checkout", "set", "--no-cone", "/src/", "/include/", "/Cargo.toml", "/LICENSE")
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", TINYASR_REV)
    git("checkout", "-q", "FETCH_HEAD")
    if git("rev-parse", "HEAD") != TINYASR_REV:
        raise SystemExit(f"tinyasr: fetched {git('rev-parse', 'HEAD')}, wanted {TINYASR_REV}")


def build(out: Path) -> Path:
    fetch()
    cargo = shutil.which("cargo")
    if not cargo:
        raise SystemExit("cargo not found: install Rust (https://rustup.rs) to build tinyasr")
    subprocess.run([cargo, "build", "--release", "--locked", "--manifest-path", str(CRATE / "Cargo.toml")], check=True)
    name = "motio-asr.exe" if platform.system() == "Windows" else "motio-asr"
    out.mkdir(parents=True, exist_ok=True)
    dest = out / name
    shutil.copy2(CRATE / "target/release" / name, dest)
    print(subprocess.run([str(dest), "version"], check=True, capture_output=True, text=True).stdout.strip())
    return dest


def smoke(exe: Path) -> None:
    """The real program on the real model files (VAD, language ID, Chinese), over silence: no language, no words."""
    import json
    import tempfile
    import wave

    with tempfile.TemporaryDirectory() as tmp:
        from motio import asr, config
        config.DATA = Path(tmp)
        asr.tinyasr_bin = lambda: str(exe)
        wav = Path(tmp) / "silence.16k.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\0\0" * 32000)
        asr.download_tinyasr()
        assert asr.detect_language(wav) is None, "speech heard in silence"
        out = asr._run(["transcribe", "--model", str(asr.tinyasr_file("zh.tzf")), "--vad",
                        str(asr.tinyasr_file("silero_vad.onnx")), "--lang", "zh", str(wav)], 300)
        assert not [json.loads(r) for r in out.splitlines() if r.strip()], out
        print("smoke: the models load, silence gives no language and no words")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--smoke"]
    exe = build(Path(args[0]) if args else CRATE / "bin")
    print(exe)
    if "--smoke" in sys.argv:
        smoke(exe)
