"""Sign-in for the Motio connector: a small OAuth 2.1 server for one person (the owner).

claude.ai adds a custom connector with OAuth: it registers itself (dynamic client registration), sends the owner to
`/authorize`, and gets a code it exchanges for tokens (PKCE, checked by the MCP SDK). Motio is its own authorization
server here: the page the owner lands on asks for the connector password (setting `CONNECTOR_PASSWORD`), nothing else.

- Only clients whose redirect addresses are claude.ai / claude.com (or this computer, for tests and the MCP inspector)
  can register, so a stranger's app cannot collect a code even if the owner signs in on a link it sent.
- Codes live 5 minutes and work once. Access tokens live 1 hour, refresh tokens 30 days and are replaced at each use.
- The database keeps only the sha256 of each code and token. "Sign out everywhere" deletes them all with the clients.
- Wrong passwords: after 5 in 15 minutes the page refuses every try for 15 minutes.
"""
import hashlib
import html
import secrets
import threading
import time
from urllib.parse import urlsplit

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from . import config, db
from .i18n import tr

CODE_TTL = 300
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
PENDING_TTL = 600  # the sign-in page stays valid 10 minutes
MAX_FAILS = 5
FAIL_WINDOW = 900
SCOPE = "motio"
REDIRECT_HOSTS = ("claude.ai", "claude.com")  # claude.ai's connector callback: https://claude.ai/api/mcp/auth_callback
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
SIGN_IN_PATH = "/connector/sign-in"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def redirect_allowed(uri: str) -> bool:
    u = urlsplit(str(uri))
    if u.scheme == "https" and u.hostname in REDIRECT_HOSTS:
        return True
    return u.scheme in ("http", "https") and u.hostname in LOCAL_HOSTS


def password() -> str:
    return (config.env("CONNECTOR_PASSWORD") or "").strip()


class Provider:
    """`OAuthAuthorizationServerProvider` for the MCP SDK, backed by SQLite (db.connector_*)."""

    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self._pending: dict[str, dict] = {}  # sign-in page id → client and request, in memory only
        self._fails: list[float] = []
        self._lock = threading.Lock()

    # ---------- clients ----------
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        data = db.connector_client_get(client_id)
        return OAuthClientInformationFull.model_validate(data) if data else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(u) for u in client_info.redirect_uris or []]
        if not uris or not all(redirect_allowed(u) for u in uris):
            raise RegistrationError("invalid_redirect_uri",
                                    "Motio only signs in Claude (claude.ai, claude.com) or this computer")
        db.connector_client_put(client_info.client_id, client_info.model_dump(mode="json", exclude_none=True))

    # ---------- the sign-in page ----------
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if not redirect_allowed(str(params.redirect_uri)):
            raise AuthorizeError("invalid_request", "redirect address not allowed")
        rid = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            self._pending = {k: v for k, v in self._pending.items() if v["at"] > now - PENDING_TTL}
            self._pending[rid] = {"at": now, "client_id": client.client_id,
                                  "client_name": client.client_name or "", "params": params}
        return f"{self.base}{SIGN_IN_PATH}?request={rid}"

    def pending(self, rid: str) -> dict | None:
        with self._lock:
            p = self._pending.get(rid or "")
        return p if p and p["at"] > time.time() - PENDING_TTL else None

    def locked(self) -> bool:
        now = time.time()
        with self._lock:
            self._fails = [t for t in self._fails if t > now - FAIL_WINDOW]
            return len(self._fails) >= MAX_FAILS

    def sign_in(self, rid: str, given: str) -> str:
        """Checks the password; returns the address to send the browser back to (with the code), or raises
        ValueError with the message to show."""
        if self.locked():
            raise ValueError(tr("Too many wrong passwords: try again in 15 minutes"))
        p = self.pending(rid)
        if not p:
            raise ValueError(tr("This sign-in page has expired: start again from Claude"))
        want = password()
        if not want:
            raise ValueError(tr("Set a connector password in Motio's Settings first"))
        if not secrets.compare_digest(given.encode(), want.encode()):
            with self._lock:
                self._fails.append(time.time())
            raise ValueError(tr("Wrong password"))
        with self._lock:
            self._pending.pop(rid, None)
        params: AuthorizationParams = p["params"]
        code = secrets.token_urlsafe(32)
        ac = AuthorizationCode(code=code, scopes=params.scopes or [SCOPE], expires_at=time.time() + CODE_TTL,
                               client_id=p["client_id"], code_challenge=params.code_challenge,
                               redirect_uri=params.redirect_uri,
                               redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                               resource=params.resource, subject="owner")
        db.connector_token_put(_hash(code), "code", p["client_id"], ac.model_dump(mode="json", exclude={"code"}),
                               ac.expires_at)
        return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    def deny(self, rid: str) -> str | None:
        with self._lock:
            p = self._pending.pop(rid, None)
        if not p:
            return None
        params: AuthorizationParams = p["params"]
        return construct_redirect_uri(str(params.redirect_uri), error="access_denied", state=params.state)

    # ---------- codes and tokens ----------
    async def load_authorization_code(self, client: OAuthClientInformationFull, code: str) -> AuthorizationCode | None:
        data = db.connector_token_get(_hash(code), "code")
        if not data or data.get("client_id") != client.client_id:
            return None
        return AuthorizationCode(code=code, **data)

    def _issue(self, client_id: str, scopes: list[str], resource: str | None, grant: str) -> OAuthToken:
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = time.time()
        base = {"client_id": client_id, "scopes": scopes, "resource": resource, "grant": grant}
        db.connector_token_put(_hash(access), "access", client_id, {**base, "expires_at": int(now + ACCESS_TTL)},
                               now + ACCESS_TTL)
        db.connector_token_put(_hash(refresh), "refresh", client_id, {**base, "expires_at": int(now + REFRESH_TTL)},
                               now + REFRESH_TTL)
        return OAuthToken(access_token=access, expires_in=ACCESS_TTL, scope=" ".join(scopes), refresh_token=refresh)

    async def exchange_authorization_code(self, client: OAuthClientInformationFull,
                                          authorization_code: AuthorizationCode) -> OAuthToken:
        if not db.connector_token_del(_hash(authorization_code.code)):  # used once only
            raise TokenError("invalid_grant", "authorization code already used")
        return self._issue(client.client_id, authorization_code.scopes, authorization_code.resource,
                           secrets.token_hex(8))

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        data = db.connector_token_get(_hash(refresh_token), "refresh")
        if not data or data.get("client_id") != client.client_id:
            return None
        return RefreshToken(token=refresh_token, client_id=data["client_id"], scopes=data["scopes"],
                            expires_at=data.get("expires_at"), resource=data.get("resource"), subject="owner")

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken,
                                     scopes: list[str]) -> OAuthToken:
        data = db.connector_token_get(_hash(refresh_token.token), "refresh")
        if not data or not db.connector_token_del(_hash(refresh_token.token)):
            raise TokenError("invalid_grant", "refresh token already used")
        db.connector_tokens_del_grant(data["grant"])  # the old access token goes with it
        return self._issue(client.client_id, scopes or refresh_token.scopes, refresh_token.resource, data["grant"])

    async def load_access_token(self, token: str) -> AccessToken | None:
        data = db.connector_token_get(_hash(token), "access")
        if not data:
            return None
        return AccessToken(token=token, client_id=data["client_id"], scopes=data["scopes"],
                           expires_at=data.get("expires_at"), resource=data.get("resource"), subject="owner")

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        kind = "refresh" if isinstance(token, RefreshToken) else "access"
        data = db.connector_token_get(_hash(token.token), kind)
        if data:
            db.connector_tokens_del_grant(data["grant"])


def page(title: str, body: str) -> str:
    """The sign-in page: plain HTML, no script, nothing loaded from elsewhere."""
    return (f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title><style>"
            "body{font:16px/1.5 system-ui,sans-serif;background:#f4f4f5;color:#18181b;margin:0;display:grid;"
            "place-items:center;min-height:100vh}main{background:#fff;border-radius:14px;padding:28px;max-width:380px;"
            "width:calc(100% - 40px);box-shadow:0 2px 12px #0001}h1{font-size:20px;margin:0 0 8px}"
            "p{color:#52525b;margin:0 0 16px}input{width:100%;box-sizing:border-box;font:inherit;padding:10px;"
            "border:1px solid #d4d4d8;border-radius:8px;margin-bottom:12px}button{font:inherit;padding:10px 16px;"
            "border-radius:8px;border:0;background:#18181b;color:#fff;cursor:pointer}button.no{background:#e4e4e7;"
            "color:#18181b;margin-left:8px}.err{color:#b91c1c}</style></head><body><main>"
            f"<h1>{html.escape(title)}</h1>{body}</main></body></html>")


def sign_in_form(rid: str, client_name: str, error: str = "") -> str:
    name = (client_name or "Claude")[:80]
    err = f"<p class='err'>{html.escape(error)}</p>" if error else ""
    return page(tr("Sign in to Motio"), (
        f"<p>{html.escape(tr('{app} asks to see your new videos and download the ones you pick.', app=name))}</p>"
        f"{err}<form method='post'><input type='hidden' name='request' value='{html.escape(rid)}'>"
        f"<input type='password' name='password' autocomplete='current-password' autofocus required "
        f"placeholder='{html.escape(tr('Connector password'))}'>"
        f"<button name='action' value='allow'>{html.escape(tr('Allow'))}</button>"
        f"<button class='no' name='action' value='deny' formnovalidate>{html.escape(tr('Deny'))}</button>"
        "</form>"))
