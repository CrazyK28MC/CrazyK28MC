# Install guide (Windows-first, Linux/macOS also covered)

## Fastest path

```powershell
cd gaming-shorts-ai
.\scripts\install.ps1
```
(Linux/macOS: `bash scripts/install.sh`)

That script does steps 1-5 below automatically. Read on if you want to
understand or do them manually / something failed.

---

## 1. FFmpeg

Windows: `winget install --id Gyan.FFmpeg`
macOS: `brew install ffmpeg`
Linux: `sudo apt install ffmpeg`

Verify: `ffmpeg -version` and `ffprobe -version`.

## 2. Ollama (local LLM)

Windows: `winget install --id Ollama.Ollama`
macOS/Linux: `curl -fsSL https://ollama.com/install.sh | sh`

Then pull the model this project defaults to (config/config.yaml `llm.model`):
```
ollama pull llama3.1:8b-instruct-q4_K_M
```
Needs ~8GB RAM free. If your machine has a decent GPU and more RAM, you can
switch to a stronger model (e.g. `qwen2.5:14b-instruct`) by editing
`config/config.yaml` -> `llm.model` and pulling it instead.

Ollama runs as a background service after install; confirm with:
```
ollama list
```

## 3. Python environment

```
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
```

## 4. Voiceover models

```
python scripts/download_models.py
```
Downloads Kokoro's ONNX weights (primary voice engine) and a Piper voice
(fallback). If the Kokoro download fails (GitHub release URLs occasionally
move), the pipeline automatically falls back to Piper -- fix Kokoro later by
re-running this script once the correct release URL is confirmed at
https://github.com/thewh1teagle/kokoro-onnx/releases.

## 5. YouTube API setup

You need **two separate credentials** -- an API key (cheap, for research)
and an OAuth client (for uploading, since that requires acting as your
channel):

1. Go to https://console.cloud.google.com/ -> create a project.
2. APIs & Services -> Library -> enable **"YouTube Data API v3"** and
   **"YouTube Analytics API"**.
3. **API key** (for research/trend_youtube.py): APIs & Services ->
   Credentials -> Create Credentials -> API key. Paste it into `.env` as
   `YOUTUBE_API_KEY`.
4. **OAuth client** (for uploading): APIs & Services -> Credentials ->
   Create Credentials -> OAuth client ID -> Application type: **Desktop
   app**. Download the JSON, save it as
   `config/secrets/client_secret.json`.
5. OAuth consent screen: add your own Google account as a **Test user**
   (unless you've verified the app) -- this keeps you in "Testing" mode,
   which is fine for a single-owner automation tool and doesn't require
   Google's app review.
6. Authorize each channel once:
   ```
   python scripts/run.py auth --channel main
   ```
   This opens a browser, you approve access, and a refresh token is saved
   to `config/channels.yaml`'s `oauth_token_file` path for that channel
   (auto-refreshes after that -- you won't need to repeat this unless you
   revoke access).

## 6. Gameplay footage

Drop your own recorded or licensed clips into:
```
gameplay_footage/Minecraft/*.mp4
gameplay_footage/Roblox/*.mp4
...
```
Folder names must match the `footage_dir` values in `config/games.yaml`
(defaults already match the folder names `install.ps1`/`install.sh` create).
A few minutes of footage per game is enough to start -- more footage means
less clip reuse across videos. OBS Studio (free, https://obsproject.com) is
the standard free tool for recording your own gameplay.

## 7. Music & SFX

See `assets/README.md` for folder layout and a few genuinely royalty-free
sources. The pipeline renders without music/SFX (with a warning) if these
folders are empty, so you can test the rest of the pipeline before sourcing
audio.

## 8. Verify everything

```
python scripts/run.py doctor
```
Prints exactly what's installed/reachable and what's still missing.

## 9. First run

```
# Render one video without uploading, to check the output quality:
python scripts/run.py produce --channel main --no-publish

# Check renders/final/ for the mp4, and the .ffmpeg_command.log next to it
# if something looks wrong -- every render logs its exact ffmpeg command.
```

Once you're happy with the output:
```
python -m uvicorn dashboard.app:app --host 0.0.0.0 --port 8420
```
Open `http://localhost:8420` (or `http://<lan-ip>:8420` from your phone on
the same Wi-Fi) and tap **START AUTOMATION**.

## 10. Phone access from anywhere (optional)

```
winget install Tailscale.Tailscale     # or: brew install tailscale
tailscale up
```
Install Tailscale on your phone, sign into the same account, then visit
`http://<pc-tailscale-name>:8420` from anywhere.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `LLMError: Could not reach Ollama` | Ollama not running / model not pulled | `ollama serve` (usually auto-starts), `ollama pull llama3.1:8b-instruct-q4_K_M` |
| `No TTS engine is available` | Neither Kokoro nor Piper models downloaded | `python scripts/download_models.py` |
| `InsufficientFootageError` | No clips in `gameplay_footage/<Game>/` | Add at least one clip; the folder name must exactly match `games.yaml` |
| FFmpeg render fails | Corrupt/unsupported source footage, or an ffmpeg build without libass | Re-encode source with `ffmpeg -i in.mp4 -c:v libx264 out.mp4`; on Windows, the Gyan.FFmpeg winget build includes libass by default |
| Upload fails with 403 | OAuth consent screen not in Testing mode with you as test user, or scopes not granted | Re-run `python scripts/run.py auth --channel main` |
| Captions overlap game UI | Your footage's HUD sits higher/lower than the default safe zone | Adjust `SAFE_BOTTOM_MARGIN`/`SAFE_TOP_MARGIN` in `editing/captions.py` for your footage style |
