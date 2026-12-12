"""手标下划线（Ctrl+U）：存储形态、渲染合并、与自动高亮的关系。

设计：手标按「文本片段」存（`example.hl = {en:[...], zh:[...]}`），不存字符偏移。
好处是改字/换模型/重渲染都不会把标注指到错误字符上；片段没了就自然失效。
"""
from __future__ import annotations

import unittest

from app import models, renderer


def _card(**ex):
    return {"type": "word", "headword": "apple",
            "senses": [{"pos": "n.", "meaning": "苹果", "phonetic": "/ˈæpl/",
                        "plural": "apples", "examples": [dict(ex)]}]}


class TestMarkStorage(unittest.TestCase):
    def test_keeps_en_and_zh(self):
        out = models.normalize_example(
            {"en": "I ate an apple.", "zh": "我吃了一个苹果。",
             "hl": {"en": ["ate"], "zh": ["一个"]}})
        self.assertEqual(out["hl"], {"en": ["ate"], "zh": ["一个"]})

    def test_no_marks_no_key(self):
        self.assertNotIn("hl", models.normalize_example({"en": "a", "zh": "b"}))
        self.assertNotIn("hl", models.normalize_example({"en": "a", "zh": "b", "hl": []}))

    def test_ignores_unknown_fields_and_blanks(self):
        out = models.normalize_example(
            {"en": "a", "zh": "b", "hl": {"en": ["x", "  ", None], "ja": ["y"]}})
        self.assertEqual(out["hl"], {"en": ["x"]})

    def test_dedupes(self):
        out = models.normalize_example({"en": "a", "zh": "b", "hl": {"en": ["x", "x", " x "]}})
        self.assertEqual(out["hl"], {"en": ["x"]})

    def test_drops_overlong_fragment(self):
        long_term = "x" * 121
        out = models.normalize_example({"en": "a", "zh": "b", "hl": {"en": [long_term, "ok"]}})
        self.assertEqual(out["hl"], {"en": ["ok"]})

    def test_caps_at_max_marks(self):
        terms = [f"w{i}" for i in range(models.MAX_MARKS + 10)]
        out = models.normalize_example({"en": "a", "zh": "b", "hl": {"en": terms}})
        self.assertEqual(len(out["hl"]["en"]), models.MAX_MARKS)

    def test_survives_finalize(self):
        """保存/微调/导入都要能把手标带过去，不能在中途被 normalize 丢掉。"""
        data = models.finalize("word", _card(en="I ate an apple.", zh="我吃了一个苹果。",
                                             hl={"en": ["ate"], "zh": ["一个"]}))
        self.assertEqual(data["senses"][0]["examples"][0]["hl"],
                         {"en": ["ate"], "zh": ["一个"]})


class TestMarkRender(unittest.TestCase):
    def _hl_texts(self, html: str) -> list[str]:
        out, pos = [], 0
        while True:
            i = html.find('<span class="hl"', pos)
            if i < 0:
                return out
            gt = html.find(">", i)
            end = html.find("</span>", gt)
            out.append(html[gt + 1:end])
            pos = end + 7

    def test_en_mark_rendered(self):
        # 顺序按出现位置：ate 在前，主体词 apple 在后
        html = renderer.highlight_en("I ate an apple.", "apple", False, ["ate"])
        self.assertEqual(self._hl_texts(html), ["ate", "apple"])

    def test_en_mark_is_case_insensitive(self):
        html = renderer.highlight_en("I ate an APPLE.", "banana", False, ["apple"])
        self.assertEqual(self._hl_texts(html), ["APPLE"])

    def test_en_mark_all_occurrences(self):
        html = renderer.highlight_en("go go go", "run", False, ["go"])
        self.assertEqual(self._hl_texts(html), ["go", "go", "go"])

    def test_mark_missing_is_harmless(self):
        html = renderer.highlight_en("I ate an apple.", "apple", False, ["banana"])
        self.assertEqual(self._hl_texts(html), ["apple"])

    def test_mark_overlapping_headword_dropped(self):
        """主体词已有自动高亮，同一段再手标会渲染成嵌套双下划线 —— 直接丢弃。"""
        html = renderer.highlight_en("I ate an apple.", "apple", False, ["apple"])
        self.assertEqual(html.count('<span class="hl"'), 1)

    def test_zh_mark_rendered(self):
        html = renderer.highlight_zh("我吃了一个苹果。", ["苹果"], ["一个"])
        # 「一个」在「苹果」之前，顺序按出现位置
        self.assertEqual(self._hl_texts(html), ["一个", "苹果"])

    def test_mark_is_escaped(self):
        html = renderer.highlight_en("a <b> c", "zzz", False, ["<b>"])
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;b&gt;", html)

    def test_back_parts_carry_marks_and_style(self):
        data = models.finalize("word", _card(en="I ate an apple.", zh="我吃了一个苹果。",
                                             hl={"en": ["ate"], "zh": ["一个"]}))
        parts = renderer.back_parts(data)
        self.assertTrue(parts["hl_style"])
        ex = parts["senses"][0]["examples"][0]
        self.assertIn('class="hl"', ex["en"]["html"])
        self.assertIn('class="hl"', ex["zh"]["html"])

    def test_preview_matches_parts(self):
        """预览（render_pair）与可编辑背面（back_parts）必须同源、同高亮。"""
        data = models.finalize("word", _card(en="I ate an apple.", zh="我吃了一个苹果。",
                                             hl={"en": ["ate"], "zh": ["一个"]}))
        pair = renderer.render_pair(data)
        # 英文：ate（手标）+ apple（主体自动）；中文：一个（手标）+ 苹果（释义自动）
        self.assertEqual(pair["back"].count('class="hl"'), 4)


if __name__ == "__main__":
    unittest.main()
