# Project structure

```
gaming-shorts-ai/
├── README.md                  Architecture, tool research/comparison, formula
├── INSTALL.md                 Full step-by-step setup (Windows-first)
├── MONETIZATION.md             Path to monetization, policy pitfalls avoided
├── requirements.txt
├── .env.example
├── .gitignore
│
├── core/                      Shared infrastructure
│   ├── config.py               Loads config/*.yaml, .env; save_* writers for
│   │                            dashboard-editable files (formula, channels)
│   ├── db.py                   SQLite schema + all read/write helpers
│   ├── llm.py                  Ollama client wrapper (JSON mode, repair retry)
│   └── logging_setup.py        Console + rotating file logging
│
├── research/                  STEP 2: find viral ideas
│   ├── trend_google.py          Google Trends (pytrends)
│   ├── trend_youtube.py         YouTube Data API search + most-popular
│   ├── trend_reddit.py          Reddit public JSON endpoints
│   ├── trend_aggregator.py       Combines + caches signals per game
│   └── viral_scorer.py          0-100 VIRAL POTENTIAL score
│
├── ideation/                  STEP 3: original concepts
│   └── concept_generator.py     LLM-driven HOOK/SETUP/ESCALATION/SURPRISE/PAYOFF
│
├── scripting/                 STEP 4: script generation
│   └── script_generator.py      Beat timing, duration estimation, AI-phrasing filter
│
├── voiceover/                 STEP 5: narration
│   ├── tts_kokoro.py            Primary TTS engine (Apache-2.0, local)
│   ├── tts_piper.py             Fallback TTS engine (zero-GPU)
│   └── voiceover_pipeline.py     Engine selection + faster-whisper word alignment
│
├── gameplay/                  STEP 6-7: footage + computer vision
│   ├── footage_library.py       Scans gameplay_footage/<Game>/, caches by hash
│   ├── cv_analyzer.py           OpenCV motion/scene-cut + librosa audio energy
│   └── clip_selector.py         Maps script beats -> concrete clip in/out points
│
├── editing/                   STEP 8-9: assembly, captions, sound, QC
│   ├── captions.py              Word-timed ASS subtitle generation
│   ├── sound_design.py          Music/SFX selection + mixing plan
│   ├── effects.py               FFmpeg filter fragments: crop/zoom/punch/shake/blur
│   ├── assembler.py             Full FFmpeg filtergraph builder + renderer
│   └── quality_control.py       QUALITY SCORE /100 + upload gate
│
├── metadata/
│   └── metadata_generator.py    Title variants, description, hashtags
│
├── thumbnail/
│   └── thumbnail_generator.py   Best-frame extraction + bold text overlay
│
├── publishing/                 STEP: upload + analytics
│   ├── youtube_auth.py          OAuth2 installed-app flow, per-channel tokens
│   ├── youtube_uploader.py      Resumable upload, scheduling, thumbnail set
│   └── youtube_analytics.py     YouTube Analytics API v2 pulls
│
├── analytics/
│   └── poller.py                Polls analytics for videos old enough to be stable
│
├── learning/                   STEP: AI feedback loop + A/B testing
│   ├── feedback_loop.py         Rewrites formula.yaml multipliers from analytics
│   └── ab_testing.py            Variant tracking, epsilon-greedy title selection
│
├── orchestrator/               Ties every stage together
│   ├── pipeline.py               produce_video() -- the full 21-step chain
│   ├── job_queue.py              SQLite-backed queue + worker thread
│   └── scheduler.py              APScheduler cron per channel + automation toggle
│
├── dashboard/                  Phone-friendly control panel
│   ├── app.py                    FastAPI routes
│   ├── templates/                Server-rendered mobile-first HTML
│   └── static/style.css
│
├── config/
│   ├── config.yaml               Global settings
│   ├── channels.yaml             Per-channel config (multi-channel support)
│   ├── games.yaml                Niche definition + trend search terms
│   ├── formula.yaml              The learned "Gaming Shorts Viral Formula"
│   └── secrets/                  OAuth client JSON + per-channel tokens (gitignored)
│
├── assets/
│   ├── music/<mood>/             Your royalty-free music, by mood
│   ├── sfx/                      Your royalty-free sound effects
│   └── models/                   Downloaded Kokoro/Piper model weights (gitignored)
│
├── gameplay_footage/<Game>/      Your recorded/licensed gameplay clips (gitignored)
├── data/                         SQLite DB + research/footage cache (gitignored)
├── renders/final/                Finished 9:16 mp4s (gitignored)
├── renders/tmp/                  Per-video working files (gitignored)
├── logs/                         Rotating daily logs (gitignored)
│
├── scripts/
│   ├── run.py                    CLI: init/auth/produce/research/learn/doctor
│   ├── download_models.py        Fetches Kokoro/Piper weights
│   ├── install.ps1               Windows one-shot installer
│   └── install.sh                Linux/macOS one-shot installer
│
└── tests/                       Pure-logic unit tests (no ffmpeg/Ollama needed)
```
