"""高级参数的规范化、请求体映射与配置持久化。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from app import config, params


class TestSpecs(unittest.TestCase):
    def test_every_provider_has_core_params(self):
        for pid in ("deepseek", "openai", "qwen", "zhipu", "moonshot", "ollama", "custom"):
            keys = {s["key"] for s in params.specs(pid)}
            self.assertIn("temperature", keys, pid)
            self.assertIn("top_p", keys, pid)
            self.assertIn("max_tokens", keys, pid)

    def test_vendor_specific_params(self):
        self.assertIn("thinking", {s["key"] for s in params.specs("deepseek")})
        self.assertIn("reasoning_effort", {s["key"] for s in params.specs("deepseek")})
        self.assertIn("enable_thinking", {s["key"] for s in params.specs("qwen")})
        self.assertIn("thinking_budget", {s["key"] for s in params.specs("qwen")})
        self.assertIn("do_sample", {s["key"] for s in params.specs("zhipu")})
        self.assertIn("seed", {s["key"] for s in params.specs("ollama")})

    def test_specs_are_json_serialisable(self):
        json.dumps(params.specs("qwen"), ensure_ascii=False)


class TestNormalize(unittest.TestCase):
    def test_clamp_and_cast(self):
        out = params.normalize("deepseek", {
            "temperature": 99, "top_p": -1, "max_tokens": "500",
            "seed": "42", "stop": " a, b ", "unknown_key": 1,
        })
        self.assertEqual(out["temperature"], 2.0)
        self.assertEqual(out["top_p"], 0.0)
        self.assertEqual(out["max_tokens"], 500)
        self.assertEqual(out["seed"], 42)
        self.assertEqual(out["stop"], "a, b")
        self.assertNotIn("unknown_key", out)

    def test_empty_means_not_sent(self):
        out = params.normalize("deepseek", {"top_p": "", "max_tokens": None, "seed": ""})
        self.assertIsNone(out["top_p"])
        self.assertIsNone(out["max_tokens"])
        self.assertIsNone(out["seed"])

    def test_select_falls_back_to_default(self):
        out = params.normalize("deepseek", {"thinking": "bogus", "reasoning_effort": "ultra"})
        self.assertEqual(out["thinking"], "disabled")
        self.assertEqual(out["reasoning_effort"], "")

    def test_bad_extra_json(self):
        self.assertEqual(params.normalize("deepseek", {"extra_json": "{oops"})["extra_json"], "")
        with self.assertRaises(ValueError):
            params.normalize("deepseek", {"extra_json": "{oops"}, strict=True)

    def test_extra_json_cannot_override_core_fields(self):
        for bad in ('{"model": "x"}', '{"messages": []}', '{"stream": false}'):
            with self.assertRaises(ValueError):
                params.validate_extra_json(bad)
        self.assertEqual(params.validate_extra_json(""), "")


class TestBuildBody(unittest.TestCase):
    def test_thinking_is_nested(self):
        body, _ = params.build_body("deepseek", {"thinking": "enabled"}, "deepseek-flash")
        self.assertEqual(body["thinking"], {"type": "enabled"})

    def test_qwen_enable_thinking_is_bool(self):
        body, _ = params.build_body("qwen", {"enable_thinking": "false"}, "qwen-plus")
        self.assertIs(body["enable_thinking"], False)
        body2, _ = params.build_body("qwen", {"enable_thinking": "true"}, "qwen-plus")
        self.assertIs(body2["enable_thinking"], True)

    def test_zhipu_do_sample_is_bool(self):
        body, _ = params.build_body("zhipu", {"do_sample": "false"}, "glm-4.6")
        self.assertIs(body["do_sample"], False)

    def test_stop_splits_and_caps(self):
        body, _ = params.build_body(
            "deepseek", {"stop": "a, b，c\nd,e,f"}, "deepseek-flash")
        self.assertEqual(body["stop"], ["a", "b", "c", "d"])

    def test_extra_json_merges_and_overrides(self):
        body, _ = params.build_body(
            "ollama", {"temperature": 0.5, "extra_json": '{"num_ctx": 8192}'}, "qwen3:8b")
        self.assertEqual(body["num_ctx"], 8192)
        self.assertEqual(body["temperature"], 0.5)

    def test_kimi_k3_omits_sampling(self):
        body, notices = params.build_body(
            "moonshot", {"temperature": 0.7, "top_p": 0.9, "presence_penalty": 0.5},
            "kimi-k3.1-pro")
        for key in ("temperature", "top_p", "presence_penalty"):
            self.assertNotIn(key, body)
        self.assertTrue(notices and "K3" in notices[0])

    def test_gpt5_omits_sampling(self):
        body, notices = params.build_body("openai", {"temperature": 0.2}, "gpt-5-mini")
        self.assertNotIn("temperature", body)
        self.assertTrue(notices)

    def test_glm53_forces_thinking(self):
        body, notices = params.build_body("zhipu", {"thinking": "disabled"}, "glm-5.3")
        self.assertEqual(body["thinking"], {"type": "enabled"})
        self.assertTrue(notices)

    def test_glm46_keeps_thinking_off(self):
        body, notices = params.build_body("zhipu", {"thinking": "disabled"}, "glm-4.6")
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(notices, [])

    def test_defaults_send_only_non_empty(self):
        """默认值该发的发（温度 0.2、思考关），空值一律不发。"""
        body, _ = params.build_body("deepseek", {}, "deepseek-flash")
        self.assertEqual(body, {"temperature": 0.2, "thinking": {"type": "disabled"}})
        for key in ("top_p", "max_tokens", "stop", "seed",
                    "frequency_penalty", "presence_penalty"):
            self.assertNotIn(key, body)


class TestConfigParams(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lexiforge_params_"))
        self.old = os.environ.get("CARD_LIGHTNING_DATA_DIR")
        os.environ["CARD_LIGHTNING_DATA_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("CARD_LIGHTNING_DATA_DIR", None)
        else:
            os.environ["CARD_LIGHTNING_DATA_DIR"] = self.old

    def test_roundtrip(self):
        c = config.Config()
        c.set_provider_params("deepseek", {"top_p": 0.85, "thinking": "enabled", "seed": 7})
        again = config.Config()
        got = again.params_for("deepseek")
        self.assertEqual(got["top_p"], 0.85)
        self.assertEqual(got["thinking"], "enabled")
        self.assertEqual(got["seed"], 7)

    def test_params_are_per_provider(self):
        c = config.Config()
        c.set_provider_params("deepseek", {"temperature": 0.1})
        c.set_provider_params("openai", {"temperature": 0.9})
        self.assertEqual(c.params_for("deepseek")["temperature"], 0.1)
        self.assertEqual(c.params_for("openai")["temperature"], 0.9)

    def test_reset(self):
        c = config.Config()
        c.set_provider_params("deepseek", {"top_p": 0.5})
        c.reset_provider_params("deepseek")
        self.assertIsNone(c.params_for("deepseek")["top_p"])

    def test_credentials_carry_params(self):
        c = config.Config()
        c.set("active_provider", "deepseek")
        c.set_provider("deepseek", api_key="sk-test", model="deepseek-flash")
        c.set_provider_params("deepseek", {"top_p": 0.7})
        creds = c.active_credentials()
        self.assertEqual(creds["params"]["top_p"], 0.7)
        self.assertAlmostEqual(creds["temperature"], 0.2)

    def test_state_exposes_specs_and_rules(self):
        state = config.Config().public_state()
        self.assertIn("param_specs", state["presets"][0])
        self.assertTrue(state["model_rules"])
        self.assertIn("deepseek", state["params"])


if __name__ == "__main__":
    unittest.main()
