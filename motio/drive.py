"""Downloaded videos go into the owner's Google Drive (owner, 2026-12-28: "thêm chức năng tải video về là vào google
drive mà tôi setup", then "dùng Drive API đi").

Motio talks to the Drive API itself (httpx, no extra package, no mount), so it works the same on Windows, macOS and a
server. The owner signs in once with Google's device flow, with the client ID and secret of their own OAuth client
(type "TVs and Limited Input devices"), scope `drive.file`: Motio sees only the files it made. Runbook:
docs/GOOGLE_DRIVE.md.

- Each finished download (connector.py) is uploaded to `Motio/<date> <site> <title> - <hash>/` in My Drive: the video,
  the source's subtitles and an `info.json`. Resumable upload, then Drive's size and md5 are compared with the file's;
  a copy that differs goes to Drive's bin and the upload fails.
- The download stays in `<data>/connector/` too: the connector's links serve it from there.
- Folder names come from other people's titles: they are cut to letters, digits and a few signs, and a Drive search
  query escapes them.
- The refresh token lives in `settings.json` (`DRIVE_REFRESH_TOKEN`, masked by the API like every secret); never in
  the repo, a log or a message.
"""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

import httpx

from . import config
from .i18n import tr

SCOPE = "https://www.googleapis.com/auth/drive.file"
DEVICE_URL = "https://oauth2.googleapis.com/device/code"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
FIELDS = "id,size,md5Checksum"
CHUNK = 16 * 1024 * 1024  # a multiple of 256 KiB, as the resumable upload wants
ROOT = "Motio"
_UNSAFE = re.compile(r"[^\w\s\-.,()\[\]!&+#]", re.UNICODE)

_transport: httpx.BaseTransport | None = None  # tests swap in an httpx.MockTransport
_sleep = time.sleep  # tests make it instant
_token = {"value": None, "expires": 0.0}
_token_lock = threading.Lock()
_pending: dict = {}  # a sign-in waiting for the owner: device_code, interval, expires
_folders: dict[str, str] = {}  # Drive folder ids by path, found or made
_folder_lock = threading.Lock()
_about: dict = {"at": 0.0, "data": {}}


class DriveError(RuntimeError):
    """Drive refused, or could not be reached, with a message the app shows."""

    partial: dict | None = None  # copy_in: what is already up, so the next try sends only the rest


# ---------- settings ----------
def client_ready() -> bool:
    return bool(config.env("DRIVE_CLIENT_ID") and config.env("DRIVE_CLIENT_SECRET"))


def enabled() -> bool:
    """Signed in: downloads are uploaded to Drive."""
    return client_ready() and bool(config.env("DRIVE_REFRESH_TOKEN"))


# ---------- HTTP ----------
def _client(timeout: float = 60) -> httpx.Client:
    return httpx.Client(transport=_transport, timeout=timeout, follow_redirects=True)


def _err(r: httpx.Response | None) -> str:
    if r is None:
        return "no answer"
    try:
        j = r.json()
    except ValueError:
        return (r.text or "").strip()[:200] or str(r.status_code)
    if not isinstance(j, dict):
        return str(r.status_code)
    e = j.get("error")
    if isinstance(e, dict):
        return str(e.get("message") or e.get("status") or r.status_code)[:200]
    return str(j.get("error_description") or e or r.status_code)[:200]


def reset() -> None:
    with _token_lock:
        _token.update(value=None, expires=0.0)
    with _folder_lock:
        _folders.clear()
    _about.update(at=0.0, data={})


def access_token(force: bool = False) -> str:
    with _token_lock:
        if not force and _token["value"] and _token["expires"] > time.time() + 60:
            return _token["value"]
        if not enabled():
            raise DriveError(tr("Google Drive is not signed in: add the client ID and secret, then sign in in "
                                "Settings"))
        try:
            with _client(30) as c:
                r = c.post(TOKEN_URL, data={"client_id": config.env("DRIVE_CLIENT_ID"),
                                            "client_secret": config.env("DRIVE_CLIENT_SECRET"),
                                            "refresh_token": config.env("DRIVE_REFRESH_TOKEN"),
                                            "grant_type": "refresh_token"})
        except httpx.HTTPError as e:
            raise DriveError(tr("Could not connect to Google: {error}", error=e)) from e
        if r.status_code != 200:
            raise DriveError(tr("Google refused the saved sign-in ({error}): sign in again in Settings", error=_err(r)))
        j = r.json()
        _token.update(value=j["access_token"], expires=time.time() + int(j.get("expires_in") or 3600))
        return _token["value"]


def _send(method: str, url: str, *, ok: tuple[int, ...] = (200,), headers: dict | None = None, retries: int = 4,
          **kw) -> httpx.Response:
    """One authorised call. Retries a dropped connection, 429 and 5xx with a pause; a 401 gets a fresh token once."""
    refreshed = False
    for attempt in range(retries + 1):
        try:
            with _client() as c:
                r = c.request(method, url, headers={"Authorization": f"Bearer {access_token()}", **(headers or {})},
                              **kw)
        except httpx.HTTPError as e:
            if attempt == retries:
                raise DriveError(tr("Could not connect to Google: {error}", error=e)) from e
            _sleep(2 ** attempt)
            continue
        if r.status_code in ok:
            return r
        if r.status_code == 401 and not refreshed:
            refreshed = True
            access_token(force=True)
            continue
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            _sleep(2 ** attempt)
            continue
        raise DriveError(tr("Google Drive error {status}: {error}", status=r.status_code, error=_err(r)))
    raise DriveError(tr("Google Drive error {status}: {error}", status=0, error="retries"))  # pragma: no cover


# ---------- sign-in (device flow) ----------
def sign_in_start() -> dict:
    """Asks Google for a code. The owner enters it at the returned address, on any device, with the Drive account."""
    if not client_ready():
        raise DriveError(tr("Fill in the Google client ID and secret first"))
    try:
        with _client(30) as c:
            r = c.post(DEVICE_URL, data={"client_id": config.env("DRIVE_CLIENT_ID"), "scope": SCOPE})
    except httpx.HTTPError as e:
        raise DriveError(tr("Could not connect to Google: {error}", error=e)) from e
    if r.status_code != 200:
        raise DriveError(tr("Google refused the sign-in ({error})", error=_err(r)))
    j = r.json()
    _pending.clear()
    _pending.update(device_code=j["device_code"], interval=int(j.get("interval") or 5),
                    expires=time.time() + int(j.get("expires_in") or 1800))
    return {"code": j["user_code"], "url": j.get("verification_url") or "https://www.google.com/device",
            "interval": _pending["interval"], "expires_in": int(j.get("expires_in") or 1800)}


def sign_in_poll() -> str:
    """pending | ok | denied | expired. On ok the refresh token is saved in settings.json."""
    from . import settings

    if not _pending:
        return "expired"
    if time.time() > _pending["expires"]:
        _pending.clear()
        return "expired"
    try:
        with _client(30) as c:
            r = c.post(TOKEN_URL, data={"client_id": config.env("DRIVE_CLIENT_ID"),
                                        "client_secret": config.env("DRIVE_CLIENT_SECRET"),
                                        "device_code": _pending["device_code"],
                                        "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
    except httpx.HTTPError as e:
        raise DriveError(tr("Could not connect to Google: {error}", error=e)) from e
    if r.status_code == 200:
        token = r.json().get("refresh_token")
        if not token:
            raise DriveError(tr("Google gave no refresh token: remove Motio at myaccount.google.com/permissions and "
                                "sign in again"))
        settings.update({"DRIVE_REFRESH_TOKEN": token})
        _pending.clear()
        reset()
        return "ok"
    try:
        code = r.json().get("error", "")
    except ValueError:
        code = ""
    if code in ("authorization_pending", "slow_down"):
        return "pending"
    if code in ("access_denied", "expired_token"):
        _pending.clear()
        return "denied" if code == "access_denied" else "expired"
    raise DriveError(tr("Google refused the sign-in ({error})", error=_err(r)))


def sign_out() -> None:
    from . import settings

    settings.update({"DRIVE_REFRESH_TOKEN": None})
    _pending.clear()
    reset()


def status() -> dict:
    """For Settings: client filled in, signed in, a sign-in waiting, and the account (email, space) when known."""
    out: dict = {"client": client_ready(), "signed_in": enabled(), "pending": bool(_pending), "folder": ROOT}
    if out["signed_in"]:
        if time.time() - _about["at"] > 300:
            try:
                j = _send("GET", f"{API}/about", params={"fields": "user(emailAddress),storageQuota"},
                          retries=1).json()
                _about.update(at=time.time(), data={"email": (j.get("user") or {}).get("emailAddress"),
                                                    "quota": j.get("storageQuota") or {}})
            except DriveError as e:
                out["error"] = str(e)
                return out
        out |= _about["data"]
    return out


# ---------- folders ----------
def _q(name: str) -> str:
    return name.replace("\\", "\\\\").replace("'", "\\'")


def _folder(parts: tuple[str, ...]) -> str:
    """Id of the Drive folder at this path under My Drive, found or made."""
    key = "/".join(parts)
    with _folder_lock:
        if key in _folders:
            return _folders[key]
    parent = _folder(parts[:-1]) if len(parts) > 1 else "root"
    name = parts[-1]
    r = _send("GET", f"{API}/files", params={
        "q": f"name = '{_q(name)}' and '{parent}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
        "fields": "files(id)", "pageSize": 1})
    found = r.json().get("files") or []
    fid = found[0]["id"] if found else _send(
        "POST", f"{API}/files", params={"fields": "id"},
        json={"name": name, "parents": [parent], "mimeType": FOLDER_MIME}).json()["id"]
    with _folder_lock:
        _folders[key] = fid
    return fid


# ---------- upload ----------
def _md5(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 - Drive reports md5; a checksum for integrity, not security
    with path.open("rb") as f:
        while block := f.read(8 * 1024 * 1024):
            h.update(block)
    return h.hexdigest()


def _chunk(loc: str, data: bytes, offset: int, size: int) -> httpx.Response:
    end = offset + len(data) - 1
    last: Exception | None = None
    for attempt in range(5):
        try:
            with _client(300) as c:
                return c.put(loc, content=data, headers={"Content-Range": f"bytes {offset}-{end}/{size}"})
        except httpx.HTTPError as e:
            last = e
            _sleep(2 ** attempt)
            try:  # where did the session get to?
                with _client(60) as c:
                    r = c.put(loc, headers={"Content-Range": f"bytes */{size}"})
                if r.status_code in (200, 201, 308):
                    return r
            except httpx.HTTPError:
                pass
    raise DriveError(tr("Could not connect to Google: {error}", error=last))


def upload(path: Path, folder_id: str) -> dict:
    """Sends one file into a Drive folder. Returns Drive's answer ({id, size, md5Checksum}) once its size and md5 equal
    the file's; a copy that came back different goes to Drive's bin and this raises."""
    size = path.stat().st_size
    local_md5 = _md5(path)
    r = _send("POST", UPLOAD, params={"uploadType": "resumable", "fields": FIELDS},
              json={"name": path.name, "parents": [folder_id]}, headers={"X-Upload-Content-Length": str(size)})
    loc = r.headers["Location"]
    offset, done = 0, None
    with path.open("rb") as f:
        while done is None:
            f.seek(offset)
            res = _chunk(loc, f.read(CHUNK), offset, size)
            if res.status_code in (200, 201):
                done = res.json()
            elif res.status_code == 308:
                rng = res.headers.get("Range")  # "bytes=0-N": what Drive has
                offset = int(rng.rsplit("-", 1)[1]) + 1 if rng else 0
            else:
                raise DriveError(tr("Google Drive error {status}: {error}", status=res.status_code, error=_err(res)))
    if int(done.get("size") or -1) != size or (done.get("md5Checksum") or local_md5) != local_md5:
        _send("PATCH", f"{API}/files/{done['id']}", json={"trashed": True}, ok=(200, 404))
        raise DriveError(tr("Drive's copy of {name} does not match the file; kept it here", name=path.name))
    return done


# ---------- one downloaded video ----------
def safe_name(text: str, limit: int = 60) -> str:
    """A title as a folder name every system and Drive accept: no path signs, no control characters, short."""
    name = " ".join(_UNSAFE.sub(" ", text or "").split())
    name = name[:limit].strip(" .")
    return name or "video"


def video_folder_name(clip: dict, key: str, when: float | None = None) -> str:
    day = time.strftime("%Y-%m-%d", time.localtime(when or time.time()))
    site = safe_name(clip.get("site") or "", 20)
    return f"{day} {site} {safe_name(clip.get('title') or '')} - {key}"


def folder_link(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


def copy_in(clip: dict, key: str, src_dir: Path, st: dict) -> dict:
    """Uploads one downloaded video (with its subtitles and an info.json) to Motio/<video folder>/ in My Drive
    (Motio/<batch>/<video folder>/ when `st` names the bulk download it came with).
    `key` names the video uniquely (the connector folder's hash); `st` is the download's state. Files already up from
    an earlier try are not sent again. Returns {"status": "copied", "folder", "link", "files"} or raises a DriveError
    whose `partial` says what is already up."""
    if not enabled():
        raise DriveError(tr("Google Drive is not signed in: add the client ID and secret, then sign in in Settings"))
    before = st.get("drive") or {}
    name = before.get("folder") or video_folder_name(clip, key)
    files: dict[str, str] = dict(before.get("files") or {})
    batch = safe_name(st["batch"], 80) if st.get("batch") else ""  # a bulk download: Motio/<batch>/<video folder>/
    fid = _folder((ROOT, batch, name) if batch else (ROOT, name))
    sent = {"folder": name, "link": folder_link(fid), "files": files}
    try:
        for rel in [st["video"], *(st.get("subtitles") or [])]:
            src = src_dir / rel
            if src.name not in files:
                files[src.name] = upload(src, fid)["id"]
        if "info.json" not in files:
            info = {"id": clip.get("id"), "url": clip.get("url"), "platform": clip.get("site"),
                    "title": clip.get("title"), "channel": clip.get("uploader"),
                    "duration_s": st.get("duration") or clip.get("duration"), "views": clip.get("views"),
                    "likes": clip.get("likes"), "comments": clip.get("comments"), "hot": clip.get("hot"),
                    "note": clip.get("pick_note"), "lang": clip.get("target_lang"),
                    "video": Path(st["video"]).name, "subtitles": [Path(s).name for s in st.get("subtitles") or []],
                    "downloaded": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.get("at") or time.time()))}
            f = src_dir / "info.json"
            f.write_text(json.dumps({k: v for k, v in info.items() if v not in (None, "", [])}, ensure_ascii=False,
                                    indent=1), encoding="utf-8")
            files["info.json"] = upload(f, fid)["id"]
    except DriveError as e:
        e.partial = sent
        raise
    return {"status": "copied", "at": time.time(), **sent}
