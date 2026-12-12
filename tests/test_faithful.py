"""忠实守门（A/B/C 三情形）与可编辑背面的同源一致性。

两个要点：
1. 用户写的个性化解释，AI 查不到 → 只留原文，不许编词性/音标/例句；
   查得到 → 允许补全缺失项；用户给了副键就不许再加新副键。
2. 前端的可编辑背面由 renderer.back_parts() 拼装，必须能还原出**逐字符相同**的
   导出 HTML —— 这里用 Python 复刻一遍前端的拼装逻辑来守住这条不变量。
"""
from __future__ import annotations

import unittest

from app import fixtures, models, renderer


def _word(**kw):
    base = {"type": "word", "headword": "happy", "senses": []}
    base.update(kw)
    return base


def _sense(**kw):
    s = {"pos": "", "meaning": "", "phonetic": "", "plural": "", "examples": []}
    s.update(kw)
    return s


def _meta(senses, user_n=1, multi=None):
    return {"user_senses": user_n, "senses": senses, "multi_headword": multi or []}


class TestGuardDraft(unittest.TestCase):
    def test_unverifiable_keeps_only_meaning(self):
        """C 情形：happy 快不行了 —— 只保留释义，附属项全部留空。"""
        data = _word(senses=[_sense(pos="n.", meaning="快不行了", phonetic="/ˈhæpi/",
                                    plural="", examples=[{"en": "The old man was happy.",
                                                          "zh": "老人说他快不行了。"}])])
        out = models.guard_draft("word", data, _meta(
            [{"origin": "user", "verified": False, "provided": ["meaning"]}]), "happy 快不行了")
        sense = out["data"]["senses"][0]
        self.assertEqual(sense["meaning"], "快不行了")
        self.assertEqual(sense["pos"], "")
        self.assertEqual(sense["phonetic"], "")
        self.assertEqual(sense["plural"], "")
        self.assertEqual(sense["examples"], [])
        self.assertTrue(out["notes"])

    def test_unverifiable_keeps_what_user_wrote(self):
        """B 情形：用户给了词性和例句但组合不成立 —— 原样保留，一个都不补。"""
        data = _word(senses=[_sense(pos="adj.", meaning="快不行了",
                                    examples=[{"en": "I am happy.", "zh": "我快不行了。"}])])
        out = models.guard_draft("word", data, _meta(
            [{"origin": "user", "verified": False, "provided": ["meaning", "pos", "examples"]}]),
            "happy 快不行了 adj. 例句：I am happy. 我快不行了。")
        sense = out["data"]["senses"][0]
        self.assertEqual(sense["pos"], "adj.")
        self.assertEqual(len(sense["examples"]), 1)
        self.assertEqual(sense["examples"][0]["zh"], "我快不行了。")
        self.assertEqual(sense["phonetic"], "")       # 用户没给的，不补

    def test_verifiable_completion_kept(self):
        """A 情形：apple 苹果 —— 允许补全。"""
        data = _word(headword="apple", senses=[_sense(
            pos="n.", meaning="苹果", phonetic="/ˈæpl/", plural="apples",
            examples=[{"en": "I ate an apple.", "zh": "我吃了一个苹果。"}])])
        out = models.guard_draft("word", data, _meta(
            [{"origin": "user", "verified": True, "provided": ["meaning"]}]), "apple 苹果")
        sense = out["data"]["senses"][0]
        self.assertEqual(sense["pos"], "n.")
        self.assertEqual(sense["examples"][0]["en"], "I ate an apple.")

    def test_no_extra_senses_when_user_gave_one(self):
        """用户给了 1 条解释，AI 补的第 2、3 条必须被截断。"""
        data = _word(senses=[
            _sense(meaning="高兴", pos="adj.", examples=[{"en": "I am happy.", "zh": "我很高兴。"}]),
            _sense(meaning="幸运的", pos="adj."),
            _sense(meaning="满足的", pos="adj."),
        ])
        out = models.guard_draft("word", data, _meta([
            {"origin": "user", "verified": True, "provided": ["meaning"]},
            {"origin": "lookup", "verified": True, "provided": []},
            {"origin": "lookup", "verified": True, "provided": []},
        ]), "happy 高兴")
        self.assertEqual(len(out["data"]["senses"]), 1)
        self.assertEqual(out["data"]["senses"][0]["meaning"], "高兴")

    def test_two_user_senses_keep_two(self):
        data = _word(senses=[
            _sense(meaning="高兴"), _sense(meaning="幸运的"), _sense(meaning="满足的"),
        ])
        out = models.guard_draft("word", data, _meta([
            {"origin": "user", "verified": True, "provided": ["meaning"]},
            {"origin": "user", "verified": True, "provided": ["meaning"]},
            {"origin": "lookup", "verified": True, "provided": []},
        ], user_n=2), "happy 高兴；幸运的")
        self.assertEqual([s["meaning"] for s in out["data"]["senses"]], ["高兴", "幸运的"])

    def test_fabricated_example_dropped(self):
        """模型补的例句里没有主体词 → 视为编造，丢弃。"""
        data = _word(senses=[_sense(meaning="高兴", examples=[
            {"en": "She smiled warmly.", "zh": "她温暖地笑了。"},
            {"en": "Happy birthday!", "zh": "生日快乐！"},
        ])])
        out = models.guard_draft("word", data, _meta(
            [{"origin": "user", "verified": True, "provided": ["meaning"]}]), "happy 高兴")
        self.assertEqual([e["en"] for e in out["data"]["senses"][0]["examples"]],
                         ["Happy birthday!"])

    def test_meaning_fidelity_restores_raw(self):
        """模型把用户写的释义改写了 → 用原文覆盖回去。"""
        data = _word(senses=[_sense(meaning="快要不行了")])
        out = models.guard_draft("word", data, _meta(
            [{"origin": "user", "verified": False, "provided": ["meaning"]}]), "happy 快不行了")
        self.assertEqual(out["data"]["senses"][0]["meaning"], "快不行了")

    def test_sentence_headword_keeps_punctuation(self):
        data = {"type": "sentence", "headword": "The early bird catches the worm",
                "translation": "早起的鸟儿有虫吃。"}
        out = models.guard_draft(
            "sentence", data,
            {"translation_provided": True, "multi_headword": []},
            "The early bird catches the worm. 早起的鸟儿有虫吃。")
        self.assertEqual(out["data"]["headword"], "The early bird catches the worm.")
        self.assertEqual(out["data"]["translation"], "早起的鸟儿有虫吃。")

    def test_no_meta_falls_back_to_legacy(self):
        """模型没给 _meta（老提示词/别的模型）时不做清理，避免把整张卡清空。"""
        data = _word(senses=[_sense(pos="n.", meaning="苹果", examples=[
            {"en": "I ate an apple.", "zh": "我吃了一个苹果。"}])])
        out = models.guard_draft("word", data, {}, "apple 苹果")
        self.assertEqual(out["data"]["senses"][0]["pos"], "n.")


class TestHeuristicMulti(unittest.TestCase):
    def test_two_word_entries(self):
        self.assertEqual(models.heuristic_multi("happy 高兴\nsad 难过", "word"), ["happy", "sad"])

    def test_multiline_single_word_not_flagged(self):
        raw = "apple\nn. 苹果\n/ˈæpl/\n复数 apples"
        self.assertEqual(models.heuristic_multi(raw, "word"), [])

    def test_sentence_with_translation_not_flagged(self):
        raw = "The early bird catches the worm. 早起的鸟儿有虫吃。"
        self.assertEqual(models.heuristic_multi(raw, "sentence"), [])

    def test_two_sentences_flagged(self):
        raw = "I came to the party. I saw my old friends."
        self.assertEqual(len(models.heuristic_multi(raw, "sentence")), 2)

    def test_empty(self):
        self.assertEqual(models.heuristic_multi("   ", "word"), [])


class TestRenderView(unittest.TestCase):
    def test_for_render_keeps_empty_sense_and_example(self):
        payload = {"headword": "test", "senses": [
            {"meaning": "测试", "examples": [{"en": "", "zh": ""}, {"en": "A test.", "zh": "一次测试。"}]},
            {"pos": "", "meaning": "", "phonetic": "", "plural": "", "examples": []},
        ]}
        view = models.for_render("word", payload)
        self.assertEqual(len(view["senses"]), 2)
        self.assertEqual(len(view["senses"][0]["examples"]), 2)

    def test_finalize_still_drops_empty(self):
        payload = {"headword": "test", "senses": [
            {"meaning": "测试", "examples": [{"en": "", "zh": ""}]},
            {"pos": "", "meaning": "", "phonetic": "", "plural": "", "examples": []},
        ]}
        view = models.finalize("word", payload)
        self.assertEqual(len(view["senses"]), 1)
        self.assertEqual(view["senses"][0]["examples"], [])


def _js_like_back(parts: dict) -> str:
    """复刻前端 renderBackPaper() 的拼装：不挂编辑控件，只还原卡片本体。"""
    esc = renderer.esc
    out = [f'<div style="{parts["shell"]}">']
    out.append(f'<div style="{parts["head"]["style"]}">{esc(parts["head"]["text"])}</div>')
    if parts["kind"] == "sentence":
        t = parts["translation"]
        out.append(f'<div style="{t["style"]}"><span style="{t["label_style"]}">{t["label"]}</span>'
                   f'{t["html"]}</div>')
    else:
        out.append(f'<div style="{parts["divider"]["style"]}"></div>')
        for sp in parts["senses"]:
            chips = f'<span style="{sp["meaning"]["style"]}">{esc(sp["meaning"]["text"])}</span>'
            if sp["pos"]["text"].strip():
                chips += f'<span style="{sp["pos"]["style"]}">{esc(sp["pos"]["text"])}</span>'
            body = f'<div style="{sp["head_row"]}">{chips}</div>'
            items = ""
            for it in sp["meta"]["items"]:
                if not it["text"].strip():
                    continue
                vstyle = f' style="{sp["meta"]["phon_style"]}"' if it["mono"] else ""
                items += (f'<span style="{sp["meta"]["item_style"]}">'
                          f'<span style="{sp["meta"]["label_style"]}">{it["label"]}</span>'
                          f'<span{vstyle}>{esc(it["text"])}</span></span>')
            if items:
                body += f'<div style="{sp["meta"]["style"]}">{items}</div>'
            for ex in sp["examples"]:
                inner = f'<div style="{ex["en"]["style"]}">{ex["en"]["html"]}</div>'
                if ex["zh"]["text"]:
                    inner += f'<div style="{ex["zh"]["style"]}">{ex["zh"]["html"]}</div>'
                body += f'<div style="{ex["style"]}">{inner}</div>'
            out.append(f'<div style="{sp["style"]}">{body}</div>')
    out.append("</div>")
    return "".join(out)


class TestBackPartsSameAsExport(unittest.TestCase):
    def test_parts_rebuild_equals_render_pair(self):
        for t in ("word", "phrase", "sentence"):
            with self.subTest(type=t):
                data = models.finalize(t, fixtures.SAMPLES[t])
                parts = renderer.back_parts(data)
                self.assertEqual(_js_like_back(parts), renderer.render_pair(data)["back"])

    def test_parts_rebuild_equals_render_pair_with_empty_fields(self):
        data = models.for_render("word", {"headword": "happy", "senses": [
            {"pos": "", "meaning": "快不行了", "phonetic": "", "plural": "", "examples": []},
            {"pos": "", "meaning": "", "phonetic": "", "plural": "", "examples": [{"en": "", "zh": ""}]},
        ]})
        parts = renderer.back_parts(data)
        self.assertEqual(_js_like_back(parts), renderer.render_pair(data)["back"])

    def test_parts_contain_no_editor_controls(self):
        data = models.finalize("word", fixtures.SAMPLES["word"])
        parts = renderer.back_parts(data)
        blob = str(parts) + renderer.render_pair(data)["back"]
        for banned in ("contenteditable", "card-del", "add-sense", "ghost-chip", "edit-field"):
            self.assertNotIn(banned, blob)


def _js_like_front(parts: dict) -> str:
    """复刻前端 renderFrontPaper() 的拼装：正面只有主体，编辑容器在宿主侧。"""
    esc = renderer.esc
    return (f'<div style="{parts["shell"]}"><div style="{parts["stage"]}">'
            f'<div style="{parts["head"]["style"]}">{esc(parts["head"]["text"])}</div></div></div>')


class TestFrontPartsSameAsExport(unittest.TestCase):
    def test_parts_rebuild_equals_render_pair(self):
        for t in ("word", "phrase", "sentence"):
            with self.subTest(type=t):
                data = models.finalize(t, fixtures.SAMPLES[t])
                parts = renderer.front_parts(data)
                self.assertEqual(_js_like_front(parts), renderer.render_pair(data)["front"])

    def test_empty_headword_renders_placeholder_free_shell(self):
        """手动制卡的空白卡：主体为空也不能崩，只是没有文字。"""
        for t in ("word", "phrase", "sentence"):
            with self.subTest(type=t):
                data = models.for_render(t, {"headword": ""})
                parts = renderer.front_parts(data)
                self.assertEqual(parts["head"]["text"], "")
                self.assertEqual(_js_like_front(parts), renderer.render_pair(data)["front"])

    def test_parts_contain_no_editor_controls(self):
        data = models.finalize("word", fixtures.SAMPLES["word"])
        parts = renderer.front_parts(data)
        blob = str(parts)
        for banned in ("contenteditable", "edit-field", "card-del", "ghost-chip"):
            self.assertNotIn(banned, blob)


class TestContainsHeadword(unittest.TestCase):
    def test_inflections(self):
        self.assertTrue(renderer.contains_headword("He is resilient.", "resilient"))
        self.assertTrue(renderer.contains_headword("She studied hard.", "study"))
        self.assertFalse(renderer.contains_headword("She smiled.", "study"))

    def test_phrase(self):
        self.assertTrue(renderer.contains_headword("I look forward to it.", "look forward to", True))
        self.assertFalse(renderer.contains_headword("I look at it.", "look forward to", True))


if __name__ == "__main__":
    unittest.main()
