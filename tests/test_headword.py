"""主键三关（beta 0.0.6）：必填 / 唯一 / 有意义。

「有意义」这一关**只判主键本身**，与「副键写了什么」无关：
- exists：这个词形是否被词典收录为词条；
- lemma：规范词形。只有「这个词形不是词、只能猜你想写哪个词」时才与 headword 不同；
- explained：能不能为输入的这个词形本身给出释义（靠映射到 lemma 才有义 = false）。

因此：
- `acommodate`（lemma=accommodate / explained=false）→ unknown_headword，并给出「改用 accommodate」；
- `iPhone`（exists=false 但 lemma 就是自己、explained=true）→ 放行（专名的口径）；
- `apples`（exists=false、lemma=apple）→ 放行（屈折变化）；
- `happy 快不行了`（用户自己写了解释）→ 放行，验收标准仍是 A/B/C。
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
os.environ.setdefault("CARD_LIGHTNING_DATA_DIR", tempfile.mkdtemp(prefix="lexiforge_head_"))

from app import ai, models, server  # noqa: E402


def meta_of(**hw) -> dict:
    """构造一份只带 headword 判定的 _meta。"""
    return {"headword": hw, "user_senses": 0, "senses": [], "multi_headword": []}


ACOMMODATE = meta_of(exists=False, lemma="accommodate", explained=False, reason="不是词，疑为 accommodate 的拼写错误")
ACOMMODATE_LIAR = meta_of(exists=False, lemma="accommodate", explained=True, reason="常见拼写变体")   # 用户截图那次
IPHONE = meta_of(exists=False, lemma="iPhone", explained=True, reason="专有名词，非词典词条")
APPLE = meta_of(exists=True, lemma="apple", explained=True, reason="词典词条")
APPLES = meta_of(exists=False, lemma="apple", explained=True, reason="apple 的复数")
MASH = meta_of(exists=False, lemma="asdfasfsaf", explained=False, reason="不是英文单词")


class _Stub:
    """只为调 Handler._draft 的纯逻辑：不碰 socket、不碰真实凭据。"""

    _unknown_msg = staticmethod(server.Handler._unknown_msg)
    _no_definition_msg = staticmethod(server.Handler._no_definition_msg)
    _multi_error = staticmethod(server.Handler._multi_error)

    def _creds(self, body):          # noqa: D401
        return {}


def draft(body: dict) -> dict:
    return server.Handler._draft(_Stub(), body)


class TestHeadwordVerdict(unittest.TestCase):
    def test_parses_flags(self):
        v = models.headword_verdict(ACOMMODATE)
        self.assertFalse(v["exists"])
        self.assertFalse(v["explained"])
        self.assertEqual(v["lemma"], "accommodate")

    def test_missing_block_is_none(self):
        v = models.headword_verdict({"senses": []})
        self.assertIsNone(v["exists"])
        self.assertIsNone(v["explained"])
        self.assertEqual(v["lemma"], "")
        self.assertIsNone(models.headword_verdict(None)["explained"])


class TestLemmaMatches(unittest.TestCase):
    def test_same_word(self):
        self.assertTrue(models.lemma_matches("apple", "apple"))
        self.assertTrue(models.lemma_matches("Apple", "apple"))
        self.assertTrue(models.lemma_matches("iPhone", "iphone"))

    def test_inflections(self):
        for head, lemma in (("apples", "apple"), ("studies", "study"), ("running", "run"),
                            ("stopped", "stop"), ("bigger", "big"), ("boxes", "box"),
                            ("played", "play"), ("making", "make")):
            self.assertTrue(models.lemma_matches(head, lemma), (head, lemma))

    def test_different_word(self):
        for head, lemma in (("acommodate", "accommodate"), ("recieve", "accommodate"), ("recieve", "receive")):
            self.assertFalse(models.lemma_matches(head, lemma), (head, lemma))

    def test_no_lemma_does_not_block(self):
        self.assertTrue(models.lemma_matches("apple", ""))


class TestValidateContent(unittest.TestCase):
    def test_zero_senses_invalid(self):
        self.assertFalse(models.validate("word", {"type": "word", "headword": "acommodate", "senses": []})[0])

    def test_pos_only_invalid(self):
        data = {"type": "word", "headword": "x", "senses": [{"pos": "n.", "meaning": ""}]}
        self.assertFalse(models.validate("word", data)[0])

    def test_meaning_echoing_headword_does_not_count(self):
        """模型把主体词抄进 meaning（"acommodate"）时，那不是内容。"""
        data = {"type": "word", "headword": "acommodate", "senses": [{"meaning": "acommodate"}]}
        self.assertFalse(models.validate("word", data)[0])
        data2 = {"type": "word", "headword": "acommodate", "senses": [{"meaning": "Acommodate."}]}
        self.assertFalse(models.validate("word", data2)[0])

    def test_user_meaning_only_valid(self):
        data = {"type": "word", "headword": "happy", "senses": [{"meaning": "快不行了"}]}
        self.assertTrue(models.validate("word", data)[0])

    def test_sentence_needs_translation(self):
        self.assertFalse(models.validate("sentence", {"type": "sentence", "headword": "Hi.", "translation": ""})[0])
        self.assertTrue(models.validate("sentence", {"type": "sentence", "headword": "Hi.", "translation": "嗨。"})[0])


class TestNoPlaceholder(unittest.TestCase):
    def test_empty_senses_stay_empty(self):
        self.assertEqual(models.finalize("word", {"headword": "acommodate", "senses": []})["senses"], [])
        self.assertEqual(models.finalize("word", {"headword": "x", "senses": [{}]})["senses"], [])


class TestGibberish(unittest.TestCase):
    def test_obvious_mash_is_flagged(self):
        for w in ("asdfasfsaf", "asdf", "qwer", "zxcv", "aaaaa", "bcdfg"):
            self.assertTrue(models.looks_like_gibberish(w), w)

    def test_real_words_pass(self):
        for w in ("apple", "resilient", "property", "rhythm", "acommodate", "ice-cream", "o'clock", ""):
            self.assertFalse(models.looks_like_gibberish(w), w)

    def test_sentence_never_flagged(self):
        self.assertFalse(models.looks_like_gibberish("asdf", "sentence"))


class TestDraftGate(unittest.TestCase):
    def _draft(self, data, meta, body=None):
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            return draft(body or {"type": "word", "raw": data.get("headword", "")})

    def test_acommodate_is_blocked_with_suggestion(self):
        data = {"type": "word", "headword": "acommodate", "senses": []}
        with self.assertRaises(ai.AIError) as ctx:
            self._draft(data, ACOMMODATE)
        err = ctx.exception
        self.assertEqual(err.code, "unknown_headword")
        self.assertIn("accommodate", err.message)
        self.assertEqual((err.extra or {}).get("suggest"), "accommodate")

    def test_acommodate_with_invented_meaning_is_still_blocked(self):
        """用户遇到的那次：模型把 accommodate 的释义/音标/例句全编了出来，lemma 仍指向 accommodate。"""
        data = models.finalize("word", {
            "headword": "acommodate",
            "senses": [{"pos": "n.", "meaning": "容纳（常见拼写变体）", "phonetic": "/vəˈdʒaɪnə/",
                        "plural": "acommodates", "examples": [{"en": "the acommodate", "zh": "容纳"}]}]})
        with self.assertRaises(ai.AIError) as ctx:
            self._draft(data, ACOMMODATE_LIAR)
        self.assertEqual(ctx.exception.code, "unknown_headword")
        self.assertEqual((ctx.exception.extra or {}).get("suggest"), "accommodate")

    def test_mash_blocked_without_suggestion(self):
        """乱码在本地已被拦；这里单独验证「模型也判 explained=false」时的语义与文案。"""
        data = {"type": "word", "headword": "asdfasfsaf", "senses": []}
        with mock.patch.object(models, "looks_like_gibberish", return_value=False):
            with self.assertRaises(ai.AIError) as ctx:
                self._draft(data, MASH)
        self.assertEqual(ctx.exception.code, "unknown_headword")
        self.assertEqual((ctx.exception.extra or {}).get("suggest"), "")

    def test_proper_noun_allowed(self):
        """exists=false 但 lemma 就是自己、能解释 → 放行（这是定下的口径）。"""
        data = models.finalize("word", {"headword": "iPhone", "senses": [{"meaning": "苹果手机"}]})
        res = self._draft(data, IPHONE)
        self.assertEqual(res["payload"]["senses"][0]["meaning"], "苹果手机")

    def test_plural_headword_allowed(self):
        data = models.finalize("word", {"headword": "apples", "senses": [{"meaning": "苹果（复数）"}]})
        res = self._draft(data, APPLES)
        self.assertEqual(res["payload"]["headword"], "apples")

    def test_headword_only_ok_is_allowed(self):
        """回归锁：只写主体、AI 正常补出释义 → 必须出卡（不能因为没写副键就拦）。"""
        data = models.finalize("word", {
            "headword": "apple",
            "senses": [{"pos": "n.", "meaning": "苹果", "phonetic": "/ˈæpl/", "plural": "apples",
                        "examples": [{"en": "I ate an apple.", "zh": "我吃了一个苹果。"}]}]})
        res = self._draft(data, APPLE)
        self.assertEqual(res["payload"]["senses"][0]["meaning"], "苹果")

    def test_user_sense_only_is_allowed(self):
        data = models.finalize("word", {"headword": "happy", "senses": [{"meaning": "快不行了"}]})
        meta = {"headword": {"exists": True, "lemma": "happy", "explained": True},
                "user_senses": 1,
                "senses": [{"origin": "user", "verified": False, "provided": ["meaning"]}]}
        res = self._draft(data, meta)
        sense = res["payload"]["senses"][0]
        self.assertEqual(sense["meaning"], "快不行了")
        self.assertEqual(sense["pos"], "")

    def test_no_meta_headword_falls_back_to_content(self):
        """老模型 / 没给 headword 段：不误拦，回到内容判据。"""
        data = models.finalize("word", {"headword": "apple", "senses": [{"meaning": "苹果"}]})
        res = self._draft(data, {"senses": []})
        self.assertEqual(res["payload"]["senses"][0]["meaning"], "苹果")

    def test_explained_true_but_empty_senses(self):
        """主键立得住、模型却一条释义都没给 → no_definition（可重试），不是「主键没意义」。"""
        data = {"type": "word", "headword": "resilient", "senses": []}
        with self.assertRaises(ai.AIError) as ctx:
            self._draft(data, meta_of(exists=True, lemma="resilient", explained=True))
        self.assertEqual(ctx.exception.code, "no_definition")

    def test_sentence_without_translation_blocked(self):
        data = {"type": "sentence", "headword": "He go home.", "translation": ""}
        with self.assertRaises(ai.AIError) as ctx:
            self._draft(data, {}, {"type": "sentence", "raw": "He go home."})
        self.assertEqual(ctx.exception.code, "no_definition")

    def test_gibberish_blocked_without_calling_model(self):
        with mock.patch.object(ai, "draft_with_meta") as m:
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "word", "raw": "asdfasfsaf"})
        m.assert_not_called()
        self.assertEqual(ctx.exception.code, "not_a_word")



class TestHeadwordSpan(unittest.TestCase):
    def test_extracts_subject_run(self):
        self.assertEqual(models.headword_span("duplicate sample"), "duplicate sample")
        self.assertEqual(models.headword_span("shoot up 迅速上升"), "shoot up")
        self.assertEqual(models.headword_span("Duplicate Sample（复制样本）"), "Duplicate Sample")

    def test_drops_pos_abbr(self):
        self.assertEqual(models.headword_span("apple n. 苹果"), "apple")
        self.assertEqual(models.headword_span("go to school phr. 上学"), "go to school")
        self.assertEqual(models.headword_span("smile v. 微笑"), "smile")

    def test_single_token_kept(self):
        self.assertEqual(models.headword_span("well-known"), "well-known")
        self.assertEqual(models.headword_span("o'clock"), "o'clock")

    def test_same_headword_ignores_case_and_separators(self):
        self.assertTrue(models.same_headword("duplicate sample", "Duplicate-Sample"))
        self.assertTrue(models.same_headword("apple", "Apple."))
        self.assertFalse(models.same_headword("duplicate", "duplicate sample"))


class TestTypeShapeGate(unittest.TestCase):
    """类别和输入形态不匹配时，本地就拦（零模型调用），不再由模型随机裁量。"""

    def test_two_words_in_word_type(self):
        with mock.patch.object(ai, "draft_with_meta") as m:
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "word", "raw": "duplicate sample"})
        m.assert_not_called()
        self.assertEqual(ctx.exception.code, "wrong_type")
        self.assertEqual((ctx.exception.extra or {}).get("suggest_type"), "phrase")

    def test_word_with_pos_abbr_is_fine(self):
        data = models.finalize("word", {"headword": "apple", "senses": [{"meaning": "苹果"}]})
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, APPLE)):
            res = draft({"type": "word", "raw": "apple n. 苹果"})
        self.assertEqual(res["payload"]["headword"], "apple")

    def test_long_input_in_phrase_type(self):
        raw = "the early bird catches the worm today"
        with mock.patch.object(ai, "draft_with_meta") as m:
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "phrase", "raw": raw})
        m.assert_not_called()
        self.assertEqual(ctx.exception.code, "wrong_type")
        self.assertEqual((ctx.exception.extra or {}).get("suggest_type"), "sentence")

    def test_phrase_with_two_words_passes(self):
        data = models.finalize("phrase", {
            "headword": "duplicate sample",
            "senses": [{"pos": "n. phr.", "meaning": "重复样本",
                        "examples": [{"en": "Each duplicate sample was labelled.", "zh": "每份重复样本都贴了标签。"}]}]})
        meta = meta_of(exists=False, lemma="duplicate sample", explained=True, reason="普通名词组合，能解释")
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            res = draft({"type": "phrase", "raw": "duplicate sample"})
        self.assertEqual(res["payload"]["headword"], "duplicate sample")
        self.assertEqual(len(res["payload"]["senses"][0]["examples"]), 1)


class TestHeadwordFidelity(unittest.TestCase):
    """主键保真：模型不能把主体截断或替换成另一个词。"""

    def test_truncated_headword_is_blocked(self):
        data = models.finalize("phrase", {"headword": "duplicate",
                                          "senses": [{"meaning": "复制"}]})
        meta = meta_of(exists=True, lemma="duplicate", explained=True)
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "phrase", "raw": "duplicate sample"})
        self.assertEqual(ctx.exception.code, "headword_changed")
        extra = ctx.exception.extra or {}
        self.assertEqual(extra.get("headword"), "duplicate")
        self.assertEqual(extra.get("input"), "duplicate sample")

    def test_replaced_headword_is_blocked(self):
        data = models.finalize("word", {"headword": "sample", "senses": [{"meaning": "样本"}]})
        meta = meta_of(exists=True, lemma="sample", explained=True)
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            with self.assertRaises(ai.AIError) as ctx:
                draft({"type": "word", "raw": "sampl"})
        self.assertEqual(ctx.exception.code, "headword_changed")

    def test_case_and_hyphen_variants_allowed(self):
        data = models.finalize("phrase", {"headword": "Duplicate-Sample",
                                          "senses": [{"meaning": "重复样本"}]})
        meta = meta_of(exists=False, lemma="duplicate sample", explained=True)
        with mock.patch.object(ai, "draft_with_meta", return_value=(data, meta)):
            res = draft({"type": "phrase", "raw": "duplicate sample"})
        self.assertEqual(res["payload"]["headword"], "Duplicate-Sample")

if __name__ == "__main__":
    unittest.main()
