"""Step 5: post to YouTube Shorts via the official YouTube Data API."""
import logging
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

log = logging.getLogger(__name__)
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def get_service(client_secret: Path, token_path: Path, interactive: bool = True):
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        elif interactive:
            if not client_secret.exists():
                raise FileNotFoundError(f"Missing {client_secret} - see README 'YouTube setup'")
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), SCOPES)
            creds = flow.run_local_server(port=0)  # opens your browser once
        else:
            raise RuntimeError("YouTube login expired. Run: python -m clipper auth")
        token_path.write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds)


def upload(service, path: Path, title: str, description: str, tags, category_id="22",
           privacy="public") -> str:
    if "#shorts" not in title.lower():
        title = f"{title} #Shorts"
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=-1, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()
    log.info("Uploaded: https://youtube.com/shorts/%s", response["id"])
    return response["id"]
