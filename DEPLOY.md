# Deploy guide (Windows)

## Part A: GitHub

```
cd /d D:\agent\clip-agent
git add .
git status            # must NOT list .env, config.yaml, client_secret*.json, token.json, data/
git commit -m "your message"
git push
```
(First-time setup — `git init`, `git remote add origin ...` — is already done.)

---

## Part B: Google sign-in (so users post to THEIR OWN channel)

**1. Create a Web client** at https://console.cloud.google.com/auth/clients → **+ Create client**
- Application type: **Web application** (not Desktop)
- Name: `clip-agent-web`
- **Authorised redirect URIs** → add both:
  ```
  http://127.0.0.1:7860/oauth2callback
  https://YOUR_HF_USERNAME-clip-agent.hf.space/oauth2callback
  ```
- **Create** → copy the **Client ID** and **Client secret**.

**2. Add your testers** at https://console.cloud.google.com/auth/audience → **Test users** → **+ Add users** →
add the Gmail of everyone who should be able to post (max 100). Others can't sign in.

**3. Try it locally** — add to your `.env`:
```
GOOGLE_CLIENT_ID=xxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxx
```
Run `python app.py`, open http://127.0.0.1:7860, click **Sign in with Google**.

---

## Part C: Hugging Face Space (public link)

**1.** huggingface.co → **New Space** → name `clip-agent` · SDK **Gradio** · Hardware **CPU basic (free)** · **Public** → Create.

**2. Settings → Variables and secrets**

| Type | Name | Value |
|---|---|---|
| Secret | `LLM_API_KEY` | your Groq key |
| Secret | `GOOGLE_CLIENT_ID` | from Part B |
| Secret | `GOOGLE_CLIENT_SECRET` | from Part B |
| Secret | `YOUTUBE_API_KEY` | API key for the Trending tab |
| Variable | `PUBLIC_URL` | `https://YOUR_HF_USERNAME-clip-agent.hf.space` |
| Variable | `DEMO_MODE` | `0` |
| Variable | `WHISPER_MODEL` | `base` |
| Variable | `MAX_VIDEO_MINUTES` | `20` |

**3. Access token:** huggingface.co → Settings → Access Tokens → **Create new token** → type **Write** → copy.

**4. Push:**
```
git remote add space https://huggingface.co/spaces/YOUR_HF_USERNAME/clip-agent
git push space main --force
```
Username = your HF username, password = the **access token**.

**5.** Wait 3–5 min for "Running".

**Share this link with users** (the direct one — sign-in doesn't work inside the huggingface.co page frame):
```
https://YOUR_HF_USERNAME-clip-agent.hf.space
```

---

## Updating later
```
git add .
git commit -m "what changed"
git push
git push space main
```

## Limits to know
- Only Gmail accounts added as **Test users** can sign in (max 100) until Google verifies the app.
- Users see "Google hasn't verified this app" → **Advanced → Continue**.
- Uploads are **private** until the YouTube API audit is approved; users can make them public in YouTube Studio.
- All users share one quota: about **6 uploads per day in total**.
- Upload a video **file**; YouTube links often fail from cloud servers.
- A Space restart signs everyone out (they just sign in again).
