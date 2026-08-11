# Music & SFX library

This system never streams or downloads music/SFX automatically -- you
control the source, which is what keeps the channel copyright-clean. Drop
your own royalty-free files into these folders once; the pipeline reuses
them forever.

## Folder layout (already created by install scripts)

```
assets/music/funny/
assets/music/suspenseful/
assets/music/chaotic/
assets/music/mysterious/
assets/music/exciting/
assets/music/emotional/
assets/sfx/            <- files named whoosh_*.wav, impact_*.wav, click_*.wav,
                           pop_*.wav (see editing/sound_design.py BEAT_SFX_CATEGORY)
```

## Where to get genuinely royalty-free tracks/SFX (verify each license before use)

- **YouTube Audio Library** (studio.youtube.com -> Audio Library) -- built
  for exactly this use case, filter by mood (matches the mood folders above).
- **Pixabay Music/SFX** (pixabay.com/music, pixabay.com/sound-effects) --
  CC0-style "Content License", free for commercial use, no attribution
  required (double-check the current license text on each download page).
- **Kevin MacLeod / incompetech.com** -- CC-BY, requires attribution in your
  video description (the metadata generator's description field is a good
  place for a standing attribution line if you use these).
- **Freesound.org** -- filter search by CC0 license specifically.

Always keep a note of where each file came from (e.g. in the filename or a
`SOURCES.txt` in each folder) in case you need to prove licensing later --
YouTube's Content ID system can still auto-flag audio that matches a
registered work even under a license that permits your use, and having the
license terms on hand is what resolves that dispute quickly.
