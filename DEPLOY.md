# Put it on GitHub + deploy it (Windows)

## Part A — GitHub

**1. Install Git** (once), then close and reopen cmd:
```
winget install --id Git.Git -e --source winget
```

**2. Tell Git who you are** (once):
```
git config --global user.name "Ved Kalantri"
git config --global user.email "your-github-email@example.com"
```

**3. Create an empty repo** on github.com → **New repository** → name `clip-agent` → Public →
do **NOT** tick "Add a README" → **Create repository**.

**4. Push the code** — in cmd, inside `D:\clip-agent\clip-agent`:
```
git init
git add .
git status
```
⚠️ **Check the `git status` list.** It must **NOT** show `.env`, `client_secret.json`, `token.json`,
`config.yaml` or `data/`. (`.gitignore` hides them — if you see one, stop and ask.)

```
git commit -m "Clip agent: AI Shorts generator with web UI"
git branch -M main
git remote add origin https://github.com/VedKalantri/clip-agent.git
git push -u origin main
```
A browser window asks you to log in to GitHub the first time — approve it.

---

## Part B — Hugging Face Spaces (free hosting for your test user)

**1. Account + Space**
- Sign up at huggingface.co
- Top right → **New → Space**
- Name: `clip-agent` · SDK: **Gradio** · Hardware: **CPU basic (free)** · Visibility: **Public** → **Create Space**

**2. Add secrets** — in the Space → **Settings → Variables and secrets**:

| Type | Name | Value |
|---|---|---|
| Secret | `LLM_API_KEY` | your Groq key |
| Secret | `APP_USERNAME` | a username for your test user |
| Secret | `APP_PASSWORD` | a password for your test user |
| Variable | `DEMO_MODE` | `1` |
| Variable | `WHISPER_MODEL` | `base` (faster on the free CPU) |
| Variable | `MAX_VIDEO_MINUTES` | `20` |

The username/password stops strangers from using up your Groq key.

**3. Make an access token** — huggingface.co → avatar → **Settings → Access Tokens → Create new token** →
type **Write** → copy it.

**4. Push the same code to the Space:**
```
git remote add space https://huggingface.co/spaces/YOUR_HF_USERNAME/clip-agent
git push space main --force
```
When it asks for a password, paste the **access token** (not your HF password).

**5. Wait for the build** — the Space page shows "Building" for ~3–5 min, then "Running".
Share the link `https://huggingface.co/spaces/YOUR_HF_USERNAME/clip-agent` + the username/password with your test user.

---

## Updating later
After changing code:
```
git add .
git commit -m "what you changed"
git push              # GitHub
git push space main   # Hugging Face
```

## Tips for your test user
- **Upload a video file** — YouTube links often fail on cloud servers (YouTube blocks them).
- Keep test videos **5–15 min**; the free CPU transcribes slower than a laptop.
- Free Spaces **sleep after ~48h without visitors**; opening the link wakes it up (takes a minute).
