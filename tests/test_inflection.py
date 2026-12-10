r"""主体词匹配的屈折覆盖（beta 0.0.7）。

0.0.6 的坑：`shoot up` 的例句 "Prices have shot up" 被判成「不含主体词」，
5 条例句全丢掉，副键一条例句都不剩。原因是词组匹配只做字面量（`shoot[\s-]+up`），
而单词匹配的形态表只有规则变化（shoot→shoots/shooting，没有 shot）。

这里同时守 `contains_headword`（决定例句是否被丢弃）与 `highlight_en`（决定下划线）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import renderer  # noqa: E402


class TestPhraseInflections(unittest.TestCase):
    def test_past_third_person_ing(self):
        for text in ("Prices have shot up since last year.",
                     "The plant shoots up quickly.",
                     "He was caught shooting up in a toilet.",
                     "SHOOT UP!"):
            self.assertTrue(renderer.contains_headword(text, "shoot up", True), text)

    def test_hyphen_and_space(self):
        self.assertTrue(renderer.contains_headword("It shoot-up fast.", "shoot up", True))

    def test_different_particle_does_not_match(self):
        for text in ("Prices went up.", "He shot at the target.", "She looks after him."):
            self.assertFalse(renderer.contains_headword(text, "shoot up", True), text)

    def test_multi_word_phrase_still_works(self):
        self.assertTrue(renderer.contains_headword("I look forward to it.", "look forward to", True))
        self.assertTrue(renderer.contains_headword("He looked forward to it.", "look forward to", True))
        self.assertFalse(renderer.contains_headword("I look at it.", "look forward to", True))

    def test_word_boundaries(self):
        """不能把 upshot / shootup 之类当主体词。"""
        self.assertFalse(renderer.contains_headword("The upshot was clear.", "shoot up", True))


class TestIrregularVerbs(unittest.TestCase):
    def test_past_forms_match(self):
        cases = [("He shot the ball.", "shoot"), ("He ran fast.", "run"),
                 ("She went home.", "go"), ("They bought it.", "buy"),
                 ("I took it.", "take"), ("We thought so.", "think"),
                 ("He wrote a letter.", "write"), ("She caught it.", "catch")]
        for text, head in cases:
            self.assertTrue(renderer.contains_headword(text, head), (text, head))

    def test_regular_forms_still_match(self):
        for text, head in (("She studies hard.", "study"), ("He played.", "play"),
                           ("They are running.", "run"), ("It stopped.", "stop")):
            self.assertTrue(renderer.contains_headword(text, head), (text, head))

    def test_unrelated_word_does_not_match(self):
        for text, head in (("She smiled.", "study"), ("He walked.", "run"), ("A cat.", "dog")):
            self.assertFalse(renderer.contains_headword(text, head), (text, head))


class TestHighlightFollowsInflection(unittest.TestCase):
    def test_phrase_past_is_underlined(self):
        html = renderer.highlight_en("Prices have shot up fast.", "shoot up", True)
        self.assertIn(">shot up</span>", html)
        self.assertIn("Prices have ", html)

    def test_no_highlight_when_absent(self):
        html = renderer.highlight_en("Prices went up.", "shoot up", True)
        self.assertNotIn("<span", html)

    def test_single_verb_past_is_underlined(self):
        html = renderer.highlight_en("He shot the ball.", "shoot", False)
        self.assertIn(">shot</span>", html)


if __name__ == "__main__":
    unittest.main()
