"""0.1.3 修复项的单测：同行多主体、带编号清单、好句保真、释义回声。

对应 0.1.2 模拟测试报告里的四个真 bug：
- B1 好句原文无保真（模型截断/改写就直接出卡）
- B2 同一行多条被静默丢弃（只按换行切段）
- B3 纯中文在好句卡下被误劝（原文有中文但没英文）
- B4 带编号清单判错（`1. apple` 被算成两个词）
"""
from __future__ import annotations

import unittest

from app import models


class TestInlineMulti(unittest.TestCase):
    """B2：同一行用分号/逗号/顿号写的多条也要判出多主体。"""

    def test_semicolon_same_line(self):
        self.assertEqual(models.heuristic_multi("apple 苹果; banana 香蕉", "word"),
                         ["apple", "banana"])

    def test_comma_same_line(self):
        self.assertEqual(len(models.heuristic_multi("apple 苹果, banana 香蕉", "word")), 2)

    def test_dunhao_same_line(self):
        self.assertEqual(len(models.heuristic_multi("apple 苹果、banana 香蕉", "word")), 2)

    def test_pipe_and_slash(self):
        self.assertEqual(len(models.heuristic_multi("apple 苹果|banana 香蕉", "word")), 2)
        self.assertEqual(len(models.heuristic_multi("apple 苹果/banana 香蕉", "word")), 2)

    def test_newlines_still_work(self):
        self.assertEqual(len(models.heuristic_multi("apple 苹果\nbanana 香蕉", "word")), 2)

    def test_phrases_split(self):
        self.assertEqual(models.heuristic_multi("take off 起飞; put on 穿上", "phrase"),
                         ["take off", "put on"])

    def test_single_is_not_multi(self):
        self.assertEqual(models.heuristic_multi("apple 苹果", "word"), [])
        self.assertEqual(models.heuristic_multi("apple n. 苹果; 复数 apples", "word"), [])

    def test_duplicate_head_not_multi(self):
        """同一个词写两遍不是两条 —— 以前会误弹「检测到 2 个单词」。"""
        self.assertEqual(models.heuristic_multi("apple 苹果\napple 苹果", "word"), [])

    def test_sentences_split(self):
        self.assertEqual(len(models.heuristic_multi("A dog runs. A cat sleeps.", "sentence")), 2)


class TestListMark(unittest.TestCase):
    """B4：粘贴带编号的清单，`1.` 不能被当成主体的一部分。"""

    def test_numbered(self):
        self.assertEqual(models.headword_span("1. apple", "word"), "apple")
        self.assertEqual(models.headword_span("1、apple", "word"), "apple")

    def test_paren(self):
        self.assertEqual(models.headword_span("(1) apple", "word"), "apple")
        self.assertEqual(models.headword_span("（2）banana", "word"), "banana")

    def test_bullet_and_dash(self):
        self.assertEqual(models.headword_span("- apple", "word"), "apple")
        self.assertEqual(models.headword_span("• take off", "phrase"), "take off")

    def test_marker_does_not_eat_numbers(self):
        """编号只在行首剥离，词里的数字要留着。"""
        self.assertEqual(models.headword_span("iPhone 15", "word"), "iPhone 15")
        self.assertEqual(models.headword_span("COVID-19", "word"), "COVID-19")


class TestBestSentence(unittest.TestCase):
    """B1：好句主体以原文为准，模型截断或改写都拉回原文那一整句。"""

    def test_model_truncated_restored(self):
        raw = "The early bird catches the worm."
        self.assertEqual(models.best_sentence(raw, "The early bird catches"), raw)

    def test_model_rewrote_restored(self):
        raw = "The early bird catches the worm."
        self.assertEqual(models.best_sentence(raw, "Early birds catch worms."), raw)

    def test_picks_closest_chunk(self):
        raw = "A dog runs. The early bird catches the worm."
        self.assertEqual(models.best_sentence(raw, "The early bird catches the worm"),
                         "The early bird catches the worm.")

    def test_no_hint_takes_first(self):
        self.assertEqual(models.best_sentence("A dog runs. A cat sleeps.", ""), "A dog runs.")

    def test_abbreviation_not_split(self):
        raw = 'She said, "I\'ll be back by 8 p.m."'
        self.assertEqual(models.best_sentence(raw, "She said, \"I'll be back by 8 p.m."), raw)

    def test_chinese_only_returns_empty(self):
        self.assertEqual(models.best_sentence("好句子。", "好句子。"), "")

    def test_list_marker_stripped(self):
        self.assertEqual(models.best_sentence("1. I love it.", "I love it."), "I love it.")


class TestMeaningEcho(unittest.TestCase):
    """S2：模型把主体抄进释义位置时，要直说「在抄」，不要说「没取到释义」。"""

    def test_echo_detected(self):
        data = {"senses": [{"meaning": "apple"}]}
        self.assertTrue(models.meaning_is_echo(data, "apple"))

    def test_echo_with_trailing_punct(self):
        data = {"senses": [{"meaning": "Apple."}]}
        self.assertTrue(models.meaning_is_echo(data, "apple"))

    def test_real_meaning(self):
        data = {"senses": [{"meaning": "苹果"}]}
        self.assertFalse(models.meaning_is_echo(data, "apple"))

    def test_no_senses(self):
        self.assertFalse(models.meaning_is_echo({"senses": []}, "apple"))

    def test_blank_head(self):
        self.assertFalse(models.meaning_is_echo({"senses": [{"meaning": "apple"}]}, ""))


if __name__ == "__main__":
    unittest.main()
