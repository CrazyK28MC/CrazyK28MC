# Monetization path

## YouTube Partner Program requirements (Shorts track, current rules)

- 500 subscribers, 3 public uploads in the last 90 days, **and** either
  3M valid public Shorts views in the last 90 days *or* 3,000 valid public
  watch hours in the last 12 months on long-form.
- Channel in good standing (no active strikes), linked AdSense account.

This system's job is to get you to those numbers with content that stays
firmly on the right side of YouTube's rules -- the brief specifically asked
how to avoid the ways AI-assisted channels get flagged or demonetized.
Here's how each risk is designed out, not just avoided by luck:

## 1. "Reused content" / "mass-produced low-value content" policy

YouTube's Shorts monetization policy explicitly excludes **inauthentic,
repetitive, or mass-produced content**. This system avoids the specific
patterns that trip that filter:

- **Every video starts from a distinct, freshly-scored idea** (`ideas`
  table, one row per concept, never reused). The novelty check in
  `research/viral_scorer.py` actively penalizes hooks that overlap with
  your own recent uploads.
- **Narration is never templated boilerplate.** Every script goes through
  the LLM with the actual trend signals for that run baked into the
  prompt, plus an "sounds like AI" phrase filter (`core/llm.py
  sounds_too_ai`) that rejects generic filler.
- **Footage is your own, analyzed per-video for actual highlights** --
  not the same 5 clips looped with different captions. Add footage
  regularly; the clip selector's novelty gets better with more source
  material.
- **Quality control gates every upload** (`editing/quality_control.py`) --
  a low-effort render (static, no captions, silent audio) never reaches
  YouTube in the first place.

## 2. Copyright

- **Footage**: only ever pulled from `gameplay_footage/`, which is footage
  *you* recorded or explicitly licensed. The system has no code path that
  downloads or reposts another creator's video -- see README §4 for why
  that's a hard line, not a missing feature.
- **Music/SFX**: only ever pulled from `assets/music/` and `assets/sfx/`,
  which you populate once from sources you've verified (see
  `assets/README.md`). No streaming, no auto-download of "trending audio."
- **Voice**: Kokoro/Piper are synthesized locally from text you generated --
  no voice-cloning of a real person, which sidesteps both copyright and the
  separate (and messier) synthetic-media/impersonation policies.

## 3. Misleading titles / thumbnails

`metadata/metadata_generator.py`'s system prompt explicitly requires titles
to describe something that actually happens on screen -- "curiosity-driven,
not clickbait that misrepresents the video." Read the generated titles
before your first few uploads to confirm the LLM is following this
consistently for your content; tighten the prompt further if not.

## 4. Community Guidelines / made-for-kids

- The content-safety keyword check in `quality_control.py` is a safety net,
  not your only line of defense -- review early videos manually.
- `made_for_kids` defaults to `False` in `youtube_uploader.py`; only change
  this if your content genuinely targets children under YouTube's actual
  definition (COPPA) -- get that determination right, since it changes what
  features (comments, personalized ads, notifications) are available on the
  video.

## 5. Practical ramp-up plan

1. **Weeks 1-2**: Run in `--no-publish` / draft mode. Review every render
   in the dashboard's approval queue before it goes live. Tune
   `viral_score_min` / `quality_score_min` based on what you're comfortable
   publishing.
2. **Weeks 2-4**: Flip `draft` off for your best-performing game/format
   combo (check `/analytics`), keep manual approval for anything new.
3. **Ongoing**: Once you trust a given game+format combination's output
   quality, let it auto-publish on schedule. Keep spot-checking -- the
   learning loop optimizes for *retention*, not for "still following your
   content guidelines," so periodic human review stays part of the loop.
4. **Scaling**: Add channels in `config/channels.yaml` once your main
   channel is stable, rather than day one -- YPP eligibility and trust
   signals are per-channel, and spreading thin content across many
   channels at once is exactly the "mass-produced" pattern to avoid.
