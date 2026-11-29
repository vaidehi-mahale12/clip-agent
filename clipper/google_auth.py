"""'Sign in with Google' so every visitor can post to THEIR OWN YouTube channel.

Needs a Google OAuth client of type "Web application" (not Desktop):
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET   from Google Cloud -> Clients
  PUBLIC_URL   where the app is reachable, e.g. https://you-clip-agent.hf.space
               (default http://127.0.0.1:7860). PUBLIC_URL + /oauth2callback must be
               listed under "Authorised redirect URIs" in the client.

Logins are kept in server memory, keyed by a random cookie. A restart signs everyone out.
"""
import os
import secrets
from http.cookies import SimpleCookie

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",  # only to show the channel name
]
COOKIE = "clipagent_sid"
TOKEN_URI = "https://oauth2.googleapis.com/token"

PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://127.0.0.1:7860").rstrip("/")
REDIRECT_URI = PUBLIC_URL + "/oauth2callback"
if PUBLIC_URL.startswith("http://"):
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")  # allow plain http on localhost
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

_pending = {}  # sid -> {"state", "verifier"}
_users = {}    # sid -> {"token", "refresh_token", "channel"}


def enabled() -> bool:
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def _flow(**kw):
    config = {
        "web": {
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": TOKEN_URI,
            "redirect_uris": [REDIRECT_URI],
        }
    }
    return Flow.from_client_config(config, scopes=SCOPES, redirect_uri=REDIRECT_URI, **kw)


def sid_from_cookie_header(header: str | None):
    if not header:
        return None
    jar = SimpleCookie()
    try:
        jar.load(header)
    except Exception:
        return None
    return jar[COOKIE].value if COOKIE in jar else None


def user_for(sid):
    return _users.get(sid) if sid else None


def credentials_for(sid):
    u = user_for(sid)
    if not u:
        return None
    creds = Credentials(
        token=u["token"], refresh_token=u.get("refresh_token"), token_uri=TOKEN_URI,
        client_id=os.environ["GOOGLE_CLIENT_ID"], client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        scopes=SCOPES,
    )
    if not creds.valid and creds.refresh_token:
        creds.refresh(GoogleRequest())
        u["token"] = creds.token
    return creds


def _set_cookie(resp, sid):
    resp.set_cookie(COOKIE, sid, httponly=True, samesite="lax",
                    secure=PUBLIC_URL.startswith("https://"), max_age=7 * 24 * 3600)


def add_routes(app: FastAPI):
    @app.get("/login")
    def login(request: Request):
        if not enabled():
            return HTMLResponse("Google sign-in is not configured on this server.", status_code=503)
        sid = request.cookies.get(COOKIE) or secrets.token_urlsafe(24)
        flow = _flow()
        url, state = flow.authorization_url(access_type="offline", prompt="consent",
                                            include_granted_scopes="true")
        _pending[sid] = {"state": state, "verifier": flow.code_verifier}
        resp = RedirectResponse(url)
        _set_cookie(resp, sid)
        return resp

    @app.get("/oauth2callback")
    def callback(request: Request):
        sid = request.cookies.get(COOKIE)
        pend = _pending.pop(sid, None) if sid else None
        if not pend or request.query_params.get("state") != pend["state"]:
            return HTMLResponse('Sign-in expired. <a href="/login">Try again</a>', status_code=400)
        if request.query_params.get("error"):
            return RedirectResponse("/")
        flow = _flow(state=pend["state"], code_verifier=pend["verifier"])
        flow.fetch_token(code=request.query_params["code"])
        creds = flow.credentials
        channel = "your channel"
        try:
            yt = build("youtube", "v3", credentials=creds)
            items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
            if items:
                channel = items[0]["snippet"]["title"]
            else:
                channel = "(no YouTube channel on this account)"
        except Exception:
            pass
        _users[sid] = {"token": creds.token, "refresh_token": creds.refresh_token, "channel": channel}
        return RedirectResponse("/")

    @app.get("/logout")
    def logout(request: Request):
        sid = request.cookies.get(COOKIE)
        _users.pop(sid, None)
        resp = RedirectResponse("/")
        resp.delete_cookie(COOKIE)
        return resp
