"""AI 链路的端到端验证：用本地假 OpenAI 服务替代真实大模型。

    python -m unittest discover -s tests -v

覆盖：endpoint 拼接、请求体构造、响应解析、结构化输出降级、错误映射、微调 action 协议。
不需要任何 API Key，也不会产生网络请求。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="lexiforge_ai_")
os.environ.setdefault("CARD_LIGHTNING_DATA_DIR", _TMP)

from app import ai, models  # noqa: E402

WORD_JSON = {
    "type": "word",
    "headword": "resilient",
    "senses": [
        {"pos": "adj.", "meaning": "有韧性的", "phonetic": "/rɪˈzɪliənt/", "plural": "",
         "examples": [{"en": "Kids are resilient.", "zh": "孩子是有韧性的。"}]}
    ],
}

REFINE_JSON = {
    "action": "update",
    "data": {
        "type": "word",
        "headword": "resilient",
        "senses": [
            {"pos": "adj.", "meaning": "有韧性的；能复原的", "phonetic": "/rɪˈzɪliənt/", "plural": "",
             "examples": [{"en": "The town is resilient.", "zh": "这个小镇有韧性。"}]}
        ],
    },
}

REJECT_JSON = {"action": "reject", "reason": "只能调整卡片内容本身，不能修改字体或排版。"}


class _State:
    seen: list[dict] = []
    mode = "ok"          # ok | 401 | 429 | nogjson | empty
    last_payload: dict = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # noqa: A003
        pass

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        _State.last_payload = body
        _State.seen.append({"path": self.path, "auth": self.headers.get("Authorization"),
                            "body": body})

        if _State.mode == "model404":
            self._send(400, {"error": {"message": "Model Not Exist", "type": "invalid_request_error"}})
            return
        if _State.mode == "model404path":
            self._send(404, {"error": {"message": "The model `x` does not exist"}})
            return
        if _State.mode == "402":
            self._send(402, {"error": {"message": "Insufficient Balance"}})
            return
        if _State.mode == "pathfallback" and "/v1/" not in self.path:
            self._send(404, {"error": {"message": "Not Found"}})
            return
        if _State.mode == "needmct" and "max_tokens" in body:
            self._send(400, {"error": {"message": "Unsupported parameter: 'max_tokens' is not "
                                                 "supported with this model. Use 'max_completion_tokens' instead."}})
            return
        if _State.mode == "needtempdrop" and "temperature" in body:
            self._send(400, {"error": {"message": "Unsupported value: 'temperature' does not support 0.2 "
                                                 "with this model."}})
            return
        if _State.mode == "unknownparam" and "do_sample" in body:
            self._send(400, {"error": {"message": "Unknown parameter: 'do_sample'."}})
            return
        if _State.mode == "thinkingonly":
            self._send(200, {"choices": [{"index": 0, "finish_reason": "stop",
                                          "message": {"role": "assistant", "content": "",
                                                      "reasoning_content": "先想一想……"}}]})
            return
        if _State.mode == "401":
            self._send(401, {"error": {"message": "Invalid API key provided"}})
            return
        if _State.mode == "429":
            self._send(429, {"error": {"message": "rate limit"}})
            return
        if _State.mode == "nogjson":
            # 模拟不支持 response_format 的网关
            if "response_format" in body:
                self._send(400, {"error": {"message": "response_format is not supported"}})
                return
            self._send(200, self._completion(json.dumps(WORD_JSON)))
            return
        if _State.mode == "empty":
            self._send(200, {"choices": [{"message": {"content": ""}}]})
            return

        msgs = body.get("messages") or []
        user = str(msgs[-1].get("content", "")) if msgs else ""
        if "本次微调意见" in user:
            content = (json.dumps(REJECT_JSON, ensure_ascii=False) if "表情符号" in user
                       else json.dumps(REFINE_JSON, ensure_ascii=False))
        elif "回复" in user and "ok" in user:
            content = '{"ok":true}'
        else:
            content = "```json\n" + json.dumps(WORD_JSON, ensure_ascii=False) + "\n```"
        self._send(200, self._completion(content))

    @staticmethod
    def _completion(content: str) -> dict:
        return {"id": "mock", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": content}}]}

    def _send(self, code: int, obj: dict) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class AIMockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        _State.mode = "ok"
        _State.seen.clear()

    def creds(self):
        return {"provider": "custom", "base_url": f"http://127.0.0.1:{self.port}/v1",
                "model": "mock-model", "api_key": "sk-mock", "temperature": 0.2,
                "timeout": 10, "structured_output": True}

    # ---------------- 制卡 ----------------
    def test_draft_ok(self):
        data = ai.draft("word", "resilient adj. 有韧性的", self.creds())
        self.assertEqual(data["headword"], "resilient")
        self.assertEqual(data["type"], "word")
        self.assertTrue(data["senses"][0]["examples"])
        req = _State.seen[0]
        self.assertEqual(req["path"], "/v1/chat/completions")
        self.assertEqual(req["auth"], "Bearer sk-mock")
        self.assertEqual(req["body"]["model"], "mock-model")
        self.assertEqual(req["body"]["response_format"], {"type": "json_object"})
        self.assertFalse(req["body"]["stream"])

    def test_draft_fenced_json_parsed(self):
        # mock 返回 ```json ... ```，应被 parse_json 剥壳
        data = ai.draft("word", "resilient", self.creds())
        self.assertEqual(data["headword"], "resilient")

    def test_missing_headword_maps(self):
        # 让 mock 返回空 headword
        global WORD_JSON
        backup = dict(WORD_JSON)
        try:
            WORD_JSON["headword"] = ""
            with self.assertRaises(ai.AIError) as ctx:
                ai.draft("word", "只有解释没有单词", self.creds())
            self.assertEqual(ctx.exception.code, "missing_headword")
            self.assertEqual(ctx.exception.message, "请录入主体单词")
        finally:
            WORD_JSON.clear()
            WORD_JSON.update(backup)

    # ---------------- 微调 ----------------
    def test_refine_update(self):
        cur = models.finalize("word", dict(WORD_JSON))
        new = ai.refine("word", cur, "把释义写得更完整一点", [], self.creds())
        self.assertEqual(new["type"], "word")
        self.assertIn("能复原", new["senses"][0]["meaning"])
        self.assertEqual(set(new.keys()), set(cur.keys()))

    def test_refine_reject(self):
        cur = models.finalize("word", dict(WORD_JSON))
        _State.mode = "ok"
        # mock 在含有 "reject" 关键字时返回拒绝
        with self.assertRaises(ai.AIError) as ctx:
            ai.refine("word", cur, "给每条解释前面加个表情符号", [], self.creds())
        self.assertEqual(ctx.exception.code, "rejected")
        self.assertEqual(len(_State.seen), 1)          # 走了模型，说明是 AI 侧判定拒绝
        self.assertIn("卡片内容", ctx.exception.message)

    def test_refine_structure_guard_local(self):
        cur = models.finalize("word", dict(WORD_JSON))
        with self.assertRaises(ai.AIError) as ctx:
            ai.refine("word", cur, "把卡片字体改成 24px", [], self.creds())
        self.assertEqual(ctx.exception.code, "rejected")
        self.assertEqual(len(_State.seen), 0)  # 本地拦截，没有发请求

    # ---------------- 容错 ----------------
    def test_response_format_fallback(self):
        cur = models.finalize("word", dict(WORD_JSON))
        _State.mode = "nogjson"
        data = ai.draft("word", "resilient", self.creds())
        self.assertEqual(data["headword"], "resilient")
        self.assertEqual(len(_State.seen), 2)          # 第一次带 response_format 被 400，重试去掉
        self.assertNotIn("response_format", _State.seen[1]["body"])

    def test_auth_error_message(self):
        _State.mode = "401"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "resilient", self.creds())
        self.assertEqual(ctx.exception.code, "auth")
        self.assertIn("API Key", ctx.exception.message)

    def test_rate_limit_message(self):
        _State.mode = "429"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "resilient", self.creds())
        self.assertEqual(ctx.exception.code, "rate_limit")

    def test_empty_content(self):
        _State.mode = "empty"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "resilient", self.creds())
        self.assertEqual(ctx.exception.code, "empty")

    def test_connection_test(self):
        res = ai.test_connection(self.creds())
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["latency_ms"], 0)

    def test_no_key_blocks(self):
        creds = self.creds()
        creds["api_key"] = ""
        creds["provider"] = "deepseek"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "x", creds)
        self.assertEqual(ctx.exception.code, "config")

    # ---------------- 新模型兼容性 ----------------
    def test_path_fallback_adds_v1(self):
        """base_url 不带版本号时先按原样调；若该地址 404，自动补 /v1 重试。"""
        _State.mode = "pathfallback"
        creds = self.creds()
        creds["base_url"] = f"http://127.0.0.1:{self.port}"
        data = ai.draft("word", "resilient", creds)
        self.assertEqual(data["headword"], "resilient")
        self.assertEqual(_State.seen[0]["path"], "/chat/completions")
        self.assertEqual(_State.seen[-1]["path"], "/v1/chat/completions")

    def test_model_not_found_message(self):
        _State.mode = "model404"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "resilient", self.creds())
        self.assertEqual(ctx.exception.code, "model_not_found")
        self.assertIn("模型名", ctx.exception.message)

    def test_model_not_found_on_404_stops_retrying_paths(self):
        _State.mode = "model404path"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "resilient", self.creds())
        self.assertEqual(ctx.exception.code, "model_not_found")
        self.assertEqual(len(_State.seen), 1)   # 不再尝试别的地址

    def test_insufficient_balance_402(self):
        _State.mode = "402"
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "resilient", self.creds())
        self.assertEqual(ctx.exception.code, "insufficient_balance")
        self.assertIn("余额", ctx.exception.message)

    def test_max_tokens_adapts_to_max_completion_tokens(self):
        _State.mode = "needmct"
        data = ai.draft("word", "resilient", self.creds())
        self.assertEqual(data["headword"], "resilient")
        self.assertIn("max_tokens", _State.seen[0]["body"])
        self.assertIn("max_completion_tokens", _State.seen[-1]["body"])
        self.assertNotIn("max_tokens", _State.seen[-1]["body"])

    def test_temperature_dropped_when_rejected(self):
        _State.mode = "needtempdrop"
        data = ai.draft("word", "resilient", self.creds())
        self.assertEqual(data["headword"], "resilient")
        self.assertIn("temperature", _State.seen[0]["body"])
        self.assertNotIn("temperature", _State.seen[-1]["body"])

    def test_provider_extra_body_sent(self):
        creds = self.creds()
        creds["provider"] = "deepseek"
        creds["extra_body"] = {"thinking": {"type": "disabled"}}
        ai.draft("word", "resilient", creds)
        self.assertEqual(_State.seen[0]["body"]["thinking"], {"type": "disabled"})

    def test_connection_ok_even_if_content_empty(self):
        """思考模式下正文为空，也算连通。"""
        _State.mode = "thinkingonly"
        res = ai.test_connection(self.creds())
        self.assertTrue(res["ok"])
        self.assertIn("思考模式", res["message"])

    # ---------------- 高级参数真的进请求体 ----------------
    def test_all_params_reach_request_body(self):
        creds = self.creds()
        creds["provider"] = "deepseek"
        creds["params"] = {
            "temperature": 0.3, "top_p": 0.8, "max_tokens": 1200,
            "stop": "A, B", "seed": 5, "frequency_penalty": 0.2,
            "thinking": "enabled", "reasoning_effort": "low",
        }
        ai.draft("word", "resilient", creds)
        body = _State.seen[0]["body"]
        self.assertEqual(body["temperature"], 0.3)
        self.assertEqual(body["top_p"], 0.8)
        self.assertEqual(body["max_tokens"], 1200)      # 用户值优先于内部默认 1800
        self.assertEqual(body["stop"], ["A", "B"])
        self.assertEqual(body["seed"], 5)
        self.assertEqual(body["frequency_penalty"], 0.2)
        self.assertEqual(body["thinking"], {"type": "enabled"})
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertNotIn("presence_penalty", body)      # 空值不发

    def test_internal_max_tokens_when_not_set(self):
        ai.draft("word", "resilient", self.creds())
        self.assertEqual(_State.seen[0]["body"]["max_tokens"], 1800)

    def test_extra_json_reaches_body(self):
        creds = self.creds()
        creds["params"] = {"extra_json": '{"num_ctx": 8192}'}
        ai.draft("word", "resilient", creds)
        self.assertEqual(_State.seen[0]["body"]["num_ctx"], 8192)

    def test_kimi_k3_sampling_omitted_on_wire(self):
        creds = self.creds()
        creds["provider"] = "moonshot"
        creds["params"] = {"temperature": 0.9, "top_p": 0.9, "seed": 3}
        ai.draft("word", "resilient", creds)
        body = _State.seen[0]["body"]
        self.assertEqual(body["model"], "mock-model")   # 这里模型名是 mock-model，不命中 K3 规则
        self.assertIn("temperature", body)

        creds["model"] = "kimi-k3.1-pro"
        _State.seen.clear()
        ai.draft("word", "resilient", creds)
        body = _State.seen[0]["body"]
        self.assertNotIn("temperature", body)
        self.assertNotIn("top_p", body)
        self.assertEqual(body["seed"], 3)               # 非采样参数照发

    def test_unknown_parameter_is_dropped_and_retried(self):
        _State.mode = "unknownparam"
        creds = self.creds()
        creds["provider"] = "zhipu"
        creds["params"] = {"do_sample": "false", "top_p": 0.6}
        data = ai.draft("word", "resilient", creds)
        self.assertEqual(data["headword"], "resilient")
        self.assertIn("do_sample", _State.seen[0]["body"])
        self.assertNotIn("do_sample", _State.seen[-1]["body"])
        self.assertEqual(_State.seen[-1]["body"]["top_p"], 0.6)

    def test_test_connection_reports_notices(self):
        creds = self.creds()
        creds["provider"] = "moonshot"
        creds["model"] = "kimi-k3.1-pro"
        creds["params"] = {"temperature": 0.5}
        res = ai.test_connection(creds)
        self.assertTrue(res["ok"])
        self.assertTrue(res["notices"])

    def test_connection_reports_endpoint(self):
        res = ai.test_connection(self.creds())
        self.assertTrue(res["ok"])
        self.assertIn("/chat/completions", res["endpoint"])
        self.assertEqual(res["model"], "mock-model")

    def test_endpoint_candidates(self):
        self.assertEqual(ai._endpoint_candidates("https://api.deepseek.com"),
                         ["https://api.deepseek.com/chat/completions",
                          "https://api.deepseek.com/v1/chat/completions"])
        self.assertEqual(ai._endpoint_candidates("https://api.deepseek.com/v1"),
                         ["https://api.deepseek.com/v1/chat/completions",
                          "https://api.deepseek.com/chat/completions"])
        self.assertTrue(ai._endpoint_candidates("https://open.bigmodel.cn/api/paas/v4")[0]
                        .endswith("/api/paas/v4/chat/completions"))
        with self.assertRaises(ai.AIError):
            ai._endpoint_candidates("api.deepseek.com")

    def test_bad_base_url(self):
        creds = self.creds()
        creds["base_url"] = "http://127.0.0.1:9/v1"   # 无人监听
        with self.assertRaises(ai.AIError) as ctx:
            ai.draft("word", "x", creds)
        self.assertIn(ctx.exception.code, ("network", "timeout"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
