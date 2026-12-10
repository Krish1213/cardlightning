"""词形（0.0.9）：重音、数字、点号、符号词，以及好句的引号/括号保真。

0.0.8 压测暴露的两类高优先级问题：
1. `headword_span` 只认 `[A-Za-z'\\-]`，`résumé` 被截成 `r`、`COVID-19` 被截成 `COVID-`，
   于是「主体保真」把正常输入全拦了；
2. 好句主体的原文回填只认 `.!?`，`“Are you ready?”` 会丢右引号、`(It rained…)` 会丢括号。

这里同时守住「词形字符集只有一处定义」（models 与 renderer 必须一致）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CARD_LIGHTNING_DATA_DIR", tempfile.mkdtemp(prefix="lexiforge_word_"))

from app import ai, models, renderer, server  # noqa: E402


class _Stub:
    _unknown_msg = staticmethod(server.Handler._unknown_msg)
    _no_definition_msg = staticmethod(server.Handler._no_definition_msg)
    _multi_error = staticmethod(server.Handler._multi_error)

    def _creds(self, body):
        return {}


def draft(body):
    return server.Handler._draft(_Stub(), body)


def meta_of(**hw):
    return {"headword": hw, "user_senses": 0, "senses": [], "multi_headword": []}


class TestCharsetSingleSource(unittest.TestCase):
    def test_models_and_renderer_agree(self):
        self.assertEqual(models._LATIN, renderer._LATIN)


class TestHeadwordSpan(unittest.TestCase):
    def test_accents(self):
        for word in ("résumé", "naïve", "café", "fiancé", "déjà"):
            self.assertEqual(models.headword_span(word), word)

    def test_digits_and_symbols(self):
        for word in ("COVID-19", "3D", "i18n", "MP3", "B2B", "C++", "C#", "e.g.", "etc."):
            self.assertEqual(models.headword_span(word), word, word)

    def test_leading_dot_and_pos_abbr(self):
        self.assertEqual(models.headword_span(".NET"), "NET")
        self.assertEqual(models.headword_span("apple n. 苹果"), "apple")
        self.assertEqual(models.headword_span("go to school phr. 上学"), "go to school")

    def test_phrase_span(self):
        self.assertEqual(models.headword_span("duplicate sample"), "duplicate sample")
        self.assertEqual(models.headword_span("look forward to it"), "look forward to it")


class TestSameHeadword(unittest.TestCase):
    def test_case_space_hyphen(self):
        self.assertTrue(models.same_headword("duplicate sample", "Duplicate-Sample"))
        self.assertTrue(models.same_headword("résumé", "Résumé"))
        self.assertTrue(models.same_headword("COVID-19", "covid-19"))

    def test_symbols_are_not_stripped(self):
        """C++ 不能被当成 C —— 0.0.8 用去符号比较，这条漏洞让保真门失效。"""
        self.assertFalse(models.same_headword("C++", "C"))
        self.assertFalse(models.same_headword("duplicate", "duplicate sample"))

    def test_leading_dot_tolerated(self):
        self.assertTrue(models.same_headword(".NET", "NET"))


class TestHasLatin(unittest.TestCase):
    def test_detects(self):
        self.assertTrue(models.has_latin("apple"))
        self.assertTrue(models.has_latin("résumé"))
        self.assertFalse(models.has_latin("12345"))
        self.assertFalse(models.has_latin("苹果"))
        self.assertFalse(models.has_latin("☕ ☕"))


class TestLimits(unittest.TestCase):
    def test_senses_cap_is_30(self):
        self.assertEqual(models.MAX_SENSES, 30)
        raw = {"headword": "x", "senses": [{"meaning": f"义{i}"} for i in range(40)]}
        self.assertEqual(len(models.finalize("word", raw)["senses"]), 30)

    def test_examples_cap_is_3(self):
        self.assertEqual(models.MAX_EXAMPLES, 3)

    def test_clip(self):
        self.assertLessEqual(len(models.clip("word " * 500)), 31)
        self.assertTrue(models.clip("word " * 500).endswith("…"))
        self.assertEqual(models.clip("apple"), "apple")


class TestSentenceFidelity(unittest.TestCase):
    CASES = [
        'She said, "I\'ll be back by 8 p.m."',
        "He asked: “Are you ready?”",
        "(It rained all day.)",
        "“Stop!”",
        "The quick brown fox jumps over the lazy dog.",
    ]

    def test_quotes_and_brackets_kept(self):
        for raw in self.CASES:
            data = models.finalize("sentence", {"headword": raw, "translation": "译文"})
            out = models.guard_draft("sentence", data, {}, raw)["data"]["headword"]
            self.assertEqual(out, raw, raw)


class TestShapeGates(unittest.TestCase):
    def test_no_latin_is_local(self):
        for raw in ("12345", "苹果", "☕☕"):
            with mock.patch.object(ai, "draft_with_meta") as m:
                with self.assertRaises(ai.AIError) as ctx:
                    draft({"type": "word", "raw": raw})
            m.assert_not_called()
            self.assertEqual(ctx.exception.code, "not_a_word")

    def test_single_word_in_phrase_type(self):
        with mock.patch.object(ai, "draft_with_meta") as m:
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "phrase", "raw": "apple"})
        m.assert_not_called()
        self.assertEqual(ctx.exception.code, "wrong_type")
        self.assertEqual((ctx.exception.extra or {}).get("suggest_type"), "word")

    def test_single_word_as_sentence(self):
        with mock.patch.object(ai, "draft_with_meta") as m:
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "sentence", "raw": "hello"})
        m.assert_not_called()
        self.assertEqual(ctx.exception.code, "wrong_type")
        self.assertEqual((ctx.exception.extra or {}).get("suggest_type"), "word")

    def test_two_word_sentence_allowed(self):
        """「It rains.」这种主谓短句是合法好句，不能被下限误杀。"""
        data = {"type": "sentence", "headword": "It rains.", "translation": "下雨了。"}
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, {})):
            res = draft({"type": "sentence", "raw": "It rains."})
        self.assertEqual(res["payload"]["headword"], "It rains.")

    def test_accented_word_passes_fidelity(self):
        data = models.finalize("word", {"headword": "résumé",
                                        "senses": [{"meaning": "简历"}]})
        meta = meta_of(exists=True, lemma="résumé", explained=True)
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            res = draft({"type": "word", "raw": "résumé"})
        self.assertEqual(res["payload"]["headword"], "résumé")

    def test_digit_word_passes_fidelity(self):
        data = models.finalize("word", {"headword": "COVID-19",
                                        "senses": [{"meaning": "新冠肺炎"}]})
        meta = meta_of(exists=False, lemma="COVID-19", explained=True)
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            res = draft({"type": "word", "raw": "COVID-19"})
        self.assertEqual(res["payload"]["headword"], "COVID-19")

    def test_long_input_message_is_clipped(self):
        with mock.patch.object(ai, "draft_with_meta") as m:
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "word", "raw": "word " * 500})
        m.assert_not_called()
        self.assertLessEqual(len(ctx.exception.message), 120)


if __name__ == "__main__":
    unittest.main()
