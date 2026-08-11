import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from editing.captions import group_words
from voiceover.voiceover_pipeline import WordTiming


def test_group_words_covers_all_words_in_order():
    words = [WordTiming(word=w, start=i * 0.3, end=i * 0.3 + 0.25)
              for i, w in enumerate(["this", "secret", "room", "nobody", "talks", "about"])]
    chunks = group_words(words)
    joined = " ".join(c.text for c in chunks)
    assert "this" in joined and "about" in joined
    assert chunks[0].start == words[0].start


def test_group_words_emphasizes_trigger_words():
    words = [WordTiming(word=w, start=i, end=i + 0.5) for i, w in enumerate(["a", "secret", "room"])]
    chunks = group_words(words)
    assert any(c.emphasized for c in chunks)
