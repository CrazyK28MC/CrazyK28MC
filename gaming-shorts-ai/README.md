# Gaming Shorts AI Factory

An end-to-end, self-hosted pipeline that turns "trending gaming topic" into a
published, captioned, scored YouTube Short — with a phone-friendly dashboard
to start/stop jobs, approve renders, and watch performance feed back into
future videos.

This system is **inspired by the retention techniques used by fast-paced
gaming Shorts channels** (e.g. `@DiamondBIock`, a Minecraft-focused
Shorts channel built on quick hooks, escalating "wait, what?" moments, and a
payoff before the viewer can swipe). It does not reuse their footage, scripts,
voice, branding, or titles — it encodes the *structural pattern* those videos
share into a reusable formula (`config/formula.yaml`) and applies it to
100% original scripts, original narration, and gameplay footage you own or
record yourself.

**No cloud subscriptions are required to run the core loop.** Every model in
the default configuration is free, open-weight, and runs on your own machine
(or via the free tier of the one required cloud API: YouTube's own Data API,
which has no alternative — you can't upload to YouTube without it).

---

## 1. The extracted "Gaming Shorts Viral Formula"

You cannot scrape a channel's actual scripts/footage through this tool (and
shouldn't — that's the thing this project explicitly avoids), so the formula
below is a **structural pattern**, derived from what is publicly documented
about high-retention gaming Shorts as a genre and about fast-cut
Minecraft/Roblox Shorts channels specifically: sub-60s length, near-zero
setup time, one escalating question, a visual payoff, loop-baiting endings.
Treat `config/formula.yaml` as the living version of this — the learning
loop rewrites its weights over time based on *your* channel's analytics, so
it stops being "my best guess" and becomes "what your audience actually
rewatches."

| Element | Rule | Why it matters |
|---|---|---|
| **Hook (0–1.5s)** | A claim, a question, or an on-screen anomaly — never a greeting, never a channel intro | Shorts autoplay; you lose ~25% of viewers per second of setup |
| **Setup (1.5–8s)** | Show, don't explain, what's strange/at-stake. One sentence of narration max | Establishes the open loop the video will close later |
| **Escalation (8–65% of runtime)** | Stack 2–4 "and then—" beats, each stranger than the last, cut every 1–3s | Matches the "new visual stimulus every 1-3s" pacing that keeps swipe-away rate low |
| **Surprise (65–90%)** | Subvert the expectation set in setup | This is the retention cliff-saver — most swipe-aways happen right before this point if it's late |
| **Payoff (final 10–15%)** | Resolve the open loop concretely; end on the *result*, not a fade-out | Shorts with a concrete last frame get rewatched (the algorithm rewards loop/rewatch rate) |
| **Replay hook (optional, last 1s)** | A line/visual that only makes sense on a second watch, or a "wait—" cut back to frame 1 | Directly targets the "replays" analytics signal |

Captions, zooms, and SFX are treated as **punctuation for the beats above**,
not decoration — every zoom/shake/sfx in the editing engine is triggered by
a beat boundary or a CV-detected highlight, never applied on a fixed timer.

---

## 2. Tool choices (researched, not defaulted)

For every stage, here is the tool selected, the runner-up, and why.

| Stage | Chosen tool | Cost | Local/API | Why | Limitation |
|---|---|---|---|---|---|
| Trend research | YouTube Data API (`search.list`, `videos.list` chart=mostPopular) + Google Trends (`pytrends`) + Reddit public JSON endpoints (`/r/<sub>/top.json`, no auth) | Free (YT Data API free quota: 10k units/day) | API (YT/Trends) + API (Reddit, unauthenticated read) | All three are free, keyless-or-cheap-key, and cover "what's actually being searched/watched/discussed" from independent angles so one bad signal doesn't dominate the score | YT quota is finite (~100 search calls/day); Reddit's unauthenticated JSON endpoint is rate-limited and can be blocked by IP — code backs off and caches |
| Idea/script generation | **Ollama** running `llama3.1:8b-instruct` (or `qwen2.5:14b-instruct` if you have the VRAM) | Free | 100% local | No per-token cost, no content-policy surprises mid-run, works offline once pulled | Quality below GPT-4/Claude-tier; mitigated with strong few-shot prompting + formula constraints + a "sounds like AI" filter pass |
| Text-to-speech | **Kokoro-82M** (Apache-2.0, ONNX) via `kokoro-onnx`, with **Piper** as a zero-GPU fallback | Free | 100% local | Kokoro is the current best free/open TTS for natural-sounding, low-latency, multi-voice, no-watermark narration; runs in real time on CPU; Apache license permits commercial use (unlike XTTS v2's non-commercial license) | Fewer voices than paid APIs (~10-ish); no true "emotion" control — emotion is approximated via speed/pitch envelope + script-level punctuation cues |
| Speech-to-text (for caption timing) | **faster-whisper** (`small.en` or `base.en`) | Free | 100% local | CTranslate2 build of Whisper: word-level timestamps, ~4x faster than stock Whisper on CPU | Slightly worse accuracy than `large-v3`; not needed here since we already have the exact script text — Whisper is only used in forced-alignment mode, which is fast and accurate for that narrower job |
| Gameplay footage | **User-supplied folder** (`gameplay_footage/<Game>/`) analyzed automatically | Free | Local | The only legal, TOS-safe option for "the AI provides gameplay" without either (a) reposting other creators' copyrighted footage or (b) needing a licensed game-streaming API that doesn't exist for most of these titles | Not "zero manual work" — you must record or license the source footage once; the system automates 100% of what happens *after* that |
| Gameplay highlight detection | **OpenCV** (motion energy, scene-cut detection via histogram diff) + **librosa** (audio RMS/onset spikes for explosions/hits) | Free | Local | Cheap, CPU-only, no model download, good enough to rank clips by "something visually/aurally changed here" | Not semantic (won't know "that's a creeper" vs "that's a cow") — mitigated by also reading filename/folder metadata you provide, and it's a ranking signal, not the sole editor |
| Video assembly | **FFmpeg** (direct filtergraphs), orchestrated from Python | Free | Local | Nothing free is faster or more scriptable for crop/zoom/pan/caption-burn/mix at this volume; avoids MoviePy's slow Python-loop rendering | Filtergraphs are harder to read than a GUI — code generates and logs the full command for debugging |
| Captions | **faster-whisper word timestamps → generated ASS subtitles**, burned in with FFmpeg's `ass` filter | Free | Local | ASS supports per-word highlight/karaoke styling, safe-zone placement, and burns in without any paid caption service | None significant for this use case |
| Music / SFX | Your own royalty-free library, dropped into `assets/music/<mood>/` and `assets/sfx/` | Free (you source once) | Local | The only way to guarantee zero copyright strikes is to control the source; the system organizes, mood-matches, and auto-ducks — it does not stream Content-ID-flagged audio | You provide the initial library once (links to a few good CC0/royalty-free sources are in `assets/README.md`) |
| Upload | **YouTube Data API v3**, resumable upload, OAuth2 installed-app flow | Free (Google Cloud project, no billing needed for this quota) | API (unavoidable — this is literally how YouTube ingests video) | Only sanctioned way to publish programmatically; supports scheduling (`status.publishAt`), tags, category | Quota: 1 upload = 1600 units of your 10k/day budget → ~6 uploads/day ceiling before requesting a quota increase |
| Analytics | **YouTube Analytics API v2** | Free | API | Same auth as upload; gives views, average view duration, retention, traffic source | Data has ~24-48h lag; code handles that by only scoring videos ≥48h old |
| Orchestration/scheduling | Python **APScheduler** + SQLite job queue, no n8n | Free | Local | n8n adds a second runtime + UI to maintain for logic this project already needs in Python for CV/FFmpeg; a plain job queue is easier to debug and version-control | You lose n8n's visual editor — acceptable tradeoff for this being code-first |
| Dashboard | **FastAPI** + server-rendered mobile-first HTML (no build step) | Free | Local (reachable from your phone via your LAN or a tunnel, see §7) | Zero-JS-framework dashboard starts instantly, easy to extend, works great on a phone browser | You must expose it to your phone yourself (Tailscale/ngrok) — the app doesn't do that for you (see §7) |

---

## 3. Architecture

```
                 ┌────────────────────┐
   START ───────▶│  Dashboard (phone) │◀── approve / stop / configure
                 └──────────┬─────────┘
                            │ enqueues job
                            ▼
                 ┌────────────────────┐
                 │   Job Queue (SQLite)│
                 └──────────┬─────────┘
                            ▼
   ┌─────────────────────────────────────────────────────────────────┐
   │                        orchestrator/pipeline.py                  │
   │                                                                   │
   │ trend research → idea gen → viral score (gate) → script          │
   │   → voiceover (Kokoro) → forced alignment (faster-whisper)       │
   │   → gameplay clip selection (OpenCV/librosa scoring)             │
   │   → assembly (FFmpeg: crop/zoom/pan/sfx/music/captions)          │
   │   → quality control (gate) → metadata (title/desc/tags/thumb)    │
   │   → YouTube upload (scheduled) → analytics poll → learning loop  │
   └─────────────────────────────────────────────────────────────────┘
```

Every arrow above is a real Python module in this repo (see the tree in
`PROJECT_STRUCTURE.md`), not a placeholder. Two gates (`VIRAL_SCORE_MIN`,
`QUALITY_SCORE_MIN`) stop bad ideas/renders from wasting compute or getting
uploaded — both configurable from the dashboard.

## 4. What is genuinely NOT automatable (and the closest practical alternative)

Being upfront, per your instructions, about the two things this system
cannot do for you, and what it does instead:

1. **"Obtain gameplay footage" cannot mean "download other people's
   YouTube/TikTok videos."** That's copyright infringement and a bannable
   TOS violation, full stop — the system will not do it and there is no
   compliant workaround that avoids you providing footage. **Closest
   alternative implemented here:** you record gameplay once (OBS, free) or
   buy/download a royalty-free gameplay footage pack, drop it in
   `gameplay_footage/<Game>/`, and the CV pipeline (`gameplay/cv_analyzer.py`)
   automatically finds and ranks the best 3–20s moments for every future
   script — so the *manual* part is "record occasionally," not "find and
   edit clips per video."
2. **A phone app that natively "sees" your PC's dashboard everywhere
   requires exposing a local server to the internet**, which this repo
   cannot safely do on your behalf (that's a network/security decision only
   you should make, e.g. Tailscale vs ngrok vs port-forward). **Closest
   alternative implemented here:** a lightweight FastAPI dashboard that
   works over your LAN out of the box, plus a documented 2-command Tailscale
   setup in §7 for true from-anywhere phone control.

Everything else in your spec (ideation, scoring, scripting, TTS, editing,
captions, SFX, music, QC, upload, scheduling, analytics, learning loop,
multi-channel, A/B testing) is implemented as real code below.

## 5. Install (Windows-first, also works on Linux/Mac)

See `INSTALL.md` for full step-by-step commands (Ollama pull, Kokoro model
download, FFmpeg install, Google Cloud OAuth setup, `.env` fill-in).

## 6. Quick start

```powershell
# one-time
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # fill in YouTube API credentials
python scripts/run.py init  # creates the SQLite DB, checks ffmpeg/ollama/kokoro

# put a few gameplay clips here first:
#   gameplay_footage/Minecraft/*.mp4
#   gameplay_footage/Roblox/*.mp4

# start the dashboard (control from your phone once tunneled, see below)
python -m uvicorn dashboard.app:app --host 0.0.0.0 --port 8420
```

Open `http://<your-pc-lan-ip>:8420` on your phone (same Wi-Fi) and tap
**START AUTOMATION**.

## 7. Phone control from anywhere (optional)

```powershell
winget install Tailscale.Tailscale
tailscale up
# on your phone, install Tailscale, log into the same account
# visit http://<pc-tailscale-name>:8420 from anywhere
```

## 8. Monetization path (avoiding the pitfalls you flagged)

See `MONETIZATION.md`.
