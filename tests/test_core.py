"""核心逻辑自检（标准库 unittest，无需 pytest）。

    python -m unittest discover -s tests -v

覆盖：数据结构规范化 → 校验 → 卡片渲染 → 卡片库 CRUD → CSV 导出 → 配置加密。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="lexiforge_test_")
os.environ["CARD_LIGHTNING_DATA_DIR"] = _TMP

from app import ai, config, fixtures, models, renderer, storage  # noqa: E402


class TestModels(unittest.TestCase):
    def test_word_normalize_full(self):
        raw = {
            "headword": "record",
            "senses": [
                {"pos": "n.", "meaning": "记录", "phonetic": "/ˈrekɔːd/", "plural": "records",
                 "examples": [{"en": "Keep a record.", "zh": "保存记录。"}]},
                {"pos": "v.", "meaning": "记录", "phonetic": "/rɪˈkɔːd/", "plural": "records",
                 "examples": [{"en": "They recorded it.", "zh": "他们记录了下来。"}]},
            ],
        }
        d = models.finalize("word", raw)
        self.assertEqual(d["type"], "word")
        self.assertEqual(len(d["senses"]), 2)
        self.assertEqual(d["senses"][0]["pos"], "n.")
        self.assertIn("phonetic", d["senses"][0])
        self.assertTrue(models.validate("word", d)[0])

    def test_missing_headword(self):
        d = models.finalize("word", {"senses": [{"meaning": "苹果"}]})
        ok, msg = models.validate("word", d)
        self.assertFalse(ok)
        self.assertEqual(msg, "请录入主体单词")

    def test_phrase_has_no_phonetic_plural(self):
        d = models.finalize("phrase", {"headword": "take off", "senses": [
            {"pos": "phr. v.", "meaning": "起飞", "phonetic": "/x/", "plural": "y",
             "examples": [{"en": "The plane took off.", "zh": "飞机起飞了。"}]}]})
        self.assertNotIn("phonetic", d["senses"][0])
        self.assertNotIn("plural", d["senses"][0])

    def test_sentence_only_two_fields(self):
        d = models.finalize("sentence", {"headword": "Hello world.", "translation": "你好，世界。"})
        self.assertEqual(set(d.keys()), {"type", "headword", "translation"})

    def test_messy_ai_output_tolerated(self):
        # AI 常见偏差：字段别名、例句为字符串、senses 缺失
        d = models.finalize("word", {"word": "apple", "meaning": "苹果", "ipa": "/ˈæpl/",
                                     "examples": ["I ate an apple."]})
        self.assertEqual(d["headword"], "apple")
        self.assertEqual(d["senses"][0]["phonetic"], "/ˈæpl/")
        self.assertEqual(d["senses"][0]["examples"][0]["en"], "I ate an apple.")

    def test_structure_guard(self):
        self.assertIsNotNone(models.structure_guard("把卡片字体改大一点"))
        self.assertIsNotNone(models.structure_guard("加一个字段"))
        self.assertIsNotNone(models.structure_guard("调整一下排序"))
        self.assertIsNone(models.structure_guard("换一个更生活化的例句"))
        self.assertIsNone(models.structure_guard("删掉第二个解释"))


class TestRenderer(unittest.TestCase):
    def test_underline_en_inflection(self):
        html = renderer.highlight_en("She bought two Apples yesterday.", "apple", False)
        self.assertEqual(html.count("<span"), 1)
        self.assertIn("Apples", html)

    def test_underline_zh(self):
        html = renderer.highlight_zh("我吃了一个苹果。", ["苹果"])
        self.assertIn("<span", html)

    def test_no_html_injection(self):
        html = renderer.render_pair({"type": "word", "headword": "<script>x</script>", "senses": []})
        self.assertNotIn("<script>", html["front"])
        self.assertIn("&lt;script&gt;", html["front"])

    def test_single_line(self):
        pair = renderer.render_pair(models.finalize("word", fixtures.SAMPLES["word"]))
        for k in ("front", "back"):
            self.assertNotIn("\n", pair[k])

    def test_all_types_render(self):
        for t in models.CARD_TYPES:
            pair = renderer.render_pair(models.finalize(t, fixtures.SAMPLES[t]))
            self.assertIn("<div", pair["front"])
            self.assertIn("<div", pair["back"])


class TestStorageAndExport(unittest.TestCase):
    def setUp(self):
        storage.init()
        for c in storage.list_all():
            storage.delete([c["id"]])

    def test_insert_and_list(self):
        card = storage.insert("word", fixtures.SAMPLES["word"])
        self.assertEqual(card["name"], "resilient")
        self.assertFalse(card["exported"])
        self.assertEqual(storage.stats()["total"], 1)

    def test_export_marks_time(self):
        a = storage.insert("word", fixtures.SAMPLES["word"])
        b = storage.insert("sentence", fixtures.SAMPLES["sentence"])
        text, count = storage.build_csv([a["id"], b["id"]])
        self.assertEqual(count, 2)
        self.assertIn("resilient", text)
        stamp = storage.now_str()
        storage.mark_exported([a["id"]], stamp)
        cards = {c["id"]: c for c in storage.list_all()}
        self.assertTrue(cards[a["id"]]["exported"])
        self.assertFalse(cards[b["id"]]["exported"])

    def test_csv_equals_preview_html(self):
        """核心不变量：CSV 解析出的字段 HTML 与预览渲染结果逐字符一致。"""
        import csv as _csv
        import io

        card = storage.insert("word", fixtures.SAMPLES["word"])
        text, _ = storage.build_csv([card["id"]])
        rows = list(_csv.reader(io.StringIO(text)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], renderer.render_pair(card["payload"])["front"])
        self.assertEqual(rows[0][1], renderer.render_pair(card["payload"])["back"])
        for t in models.CARD_TYPES:
            c2 = storage.insert(t, fixtures.SAMPLES[t])
            text2, _ = storage.build_csv([c2["id"]])
            row = list(_csv.reader(io.StringIO(text2)))[0]
            pair = renderer.render_pair(c2["payload"])
            self.assertEqual(row[0], pair["front"])
            self.assertEqual(row[1], pair["back"])

    def test_csv_quoting(self):
        d = models.finalize("word", {"headword": "a,b", "senses": [
            {"pos": "n.", "meaning": "逗号,\"引号\"", "examples": []}]})
        card = storage.insert("word", d)
        text, _ = storage.build_csv([card["id"]])
        self.assertTrue(text.startswith('"<div'))
        self.assertIn('""引号""', text)

    def test_clear_export_and_delete(self):
        a = storage.insert("phrase", fixtures.SAMPLES["phrase"])
        storage.mark_exported([a["id"]])
        storage.clear_export([a["id"]])
        self.assertFalse(storage.list_all()[0]["exported"])
        self.assertEqual(storage.delete([a["id"]]), 1)
        self.assertEqual(storage.stats()["total"], 0)

    def test_update_rewrites_in_place(self):
        """卡片编辑页保存：同一张卡就地改写，制卡时间与导出标记保持原值。"""
        card = storage.insert("word", fixtures.SAMPLES["word"])
        storage.mark_exported([card["id"]], "2026-12-11 10:00:00")
        updated = storage.update(card["id"], "word", {
            "headword": "resilient",
            "senses": [{"pos": "adj.", "meaning": "改过的释义", "phonetic": "",
                        "plural": "", "examples": []}],
        })
        self.assertEqual(updated["id"], card["id"])
        self.assertEqual(updated["name"], "resilient")
        self.assertEqual(updated["payload"]["senses"][0]["meaning"], "改过的释义")
        self.assertEqual(updated["created_at"], card["created_at"])
        self.assertTrue(updated["exported"])
        self.assertEqual(storage.stats()["total"], 1)

    def test_update_changes_headword_and_type(self):
        card = storage.insert("word", fixtures.SAMPLES["word"])
        updated = storage.update(card["id"], "phrase", {
            "headword": "look forward to",
            "senses": [{"pos": "phr. v.", "meaning": "期待", "examples": []}],
        })
        self.assertEqual(updated["type"], "phrase")
        self.assertEqual(updated["name"], "look forward to")
        self.assertEqual(updated["summary"], "期待")

    def test_update_rejects_invalid(self):
        card = storage.insert("word", fixtures.SAMPLES["word"])
        with self.assertRaises(ValueError):
            storage.update(card["id"], "word", {"headword": "", "senses": []})
        with self.assertRaises(ValueError):
            storage.update(999999, "word", fixtures.SAMPLES["word"])

    def test_export_requires_selection(self):
        with self.assertRaises(ValueError):
            storage.build_csv([])


class TestConfig(unittest.TestCase):
    def test_dpapi_roundtrip(self):
        token = config.dpapi_encrypt("sk-test-1234567890")
        self.assertNotIn("sk-test", token)
        self.assertEqual(config.dpapi_decrypt(token), "sk-test-1234567890")

    def test_key_never_leaks_in_public_state(self):
        c = config.Config()
        c.set_provider("deepseek", api_key="sk-secret-key-abcdef", model="deepseek-chat")
        state = c.public_state()
        blob = str(state)
        self.assertNotIn("sk-secret-key-abcdef", blob)
        self.assertTrue(state["providers"]["deepseek"]["has_key"])

    def test_retired_model_migration(self):
        """旧默认模型名（deepseek-chat 等）应被迁移成现役默认，且不覆盖用户自定义值。"""
        import json as _json
        import tempfile as _tempfile

        from app import config as _cfg

        tmp = Path(_tempfile.mkdtemp(prefix="lexiforge_mig_"))
        (tmp / "config.json").write_text(_json.dumps({
            "version": 1,
            "active_provider": "deepseek",
            "providers": {
                "deepseek": {"model": "deepseek-chat"},
                "moonshot": {"model": "moonshot-v1-8k"},
                "openai": {"model": "my-custom-model"},
            },
        }, ensure_ascii=False), encoding="utf-8")
        old = os.environ.get("CARD_LIGHTNING_DATA_DIR")
        os.environ["CARD_LIGHTNING_DATA_DIR"] = str(tmp)
        try:
            c = _cfg.Config()
            self.assertEqual(c.provider_entry("deepseek")["model"], "deepseek-flash")
            self.assertEqual(c.provider_entry("moonshot")["model"], "kimi-k3.1-pro")
            self.assertEqual(c.provider_entry("openai")["model"], "my-custom-model")
            self.assertEqual(c.get("version"), 3)
        finally:
            if old is None:
                os.environ.pop("CARD_LIGHTNING_DATA_DIR", None)
            else:
                os.environ["CARD_LIGHTNING_DATA_DIR"] = old

    def test_active_credentials_defaults(self):
        c = config.Config()
        creds = c.active_credentials()
        self.assertTrue(creds["base_url"])
        self.assertEqual(creds["provider"], "deepseek")


class TestAIParsingHelpers(unittest.TestCase):
    def test_parse_json_fenced(self):
        obj = ai.parse_json('```json\n{"action":"update","data":{}}\n```')
        self.assertEqual(obj["action"], "update")

    def test_parse_json_garbage_prefix(self):
        obj = ai.parse_json('好的，结果如下：{"headword":"apple"} 希望有帮助')
        self.assertEqual(obj["headword"], "apple")

    def test_endpoint_builder(self):
        self.assertEqual(ai._endpoint("https://api.deepseek.com/v1"),
                         "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(ai._endpoint("https://x.com/v1/"),
                         "https://x.com/v1/chat/completions")
        self.assertEqual(ai._endpoint("https://y.com/compatible-mode/v1"),
                         "https://y.com/compatible-mode/v1/chat/completions")


class TestAboutInfo(unittest.TestCase):
    """设置 → 关于 用到的对外信息，以及「打开项目主页」的白名单约束。"""

    def test_project_url_is_https(self):
        from app import paths
        self.assertTrue(paths.PROJECT_URL.startswith("https://"))
        self.assertIn("github.com/", paths.PROJECT_URL)

    def test_license_is_spdx_expression(self):
        from app import paths
        self.assertEqual(paths.LICENSE_ID, "AGPL-3.0-or-later")

    def test_open_url_rejects_foreign_host(self):
        """只允许项目主页：别的地址必须在真正打开浏览器之前就被拒。"""
        from app import server
        h = server.Handler.__new__(server.Handler)   # 不跑 __init__，不碰网络
        for bad in ("https://example.com", "file:///C:/Windows", "javascript:alert(1)"):
            with self.assertRaises(server.ApiError) as ctx:
                h._open_url({"url": bad})
            self.assertEqual(ctx.exception.code, "url_not_allowed")


def _one_line(fragment: str) -> str:
    return " ".join(str(fragment).split())


def tearDownModule() -> None:
    shutil.rmtree(_TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
