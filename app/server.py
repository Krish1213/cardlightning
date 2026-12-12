"""本地 HTTP 服务：既给原生窗口（WebView2）用，也能在浏览器里跑（便于调试）。"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import ai, changelog, config, fixtures, models, paths, renderer, storage

log = logging.getLogger("cardlightning.server")

CONFIG: config.Config | None = None


def cfg() -> config.Config:
    global CONFIG
    if CONFIG is None:
        CONFIG = config.Config()
    return CONFIG


class ApiError(Exception):
    def __init__(self, message: str, code: str = "bad_request", status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


class Handler(BaseHTTPRequestHandler):
    server_version = f"{paths.APP_EN_NAME}/{paths.VERSION}"
    protocol_version = "HTTP/1.1"

    # ---------------- helpers ----------------
    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        log.debug("%s - %s", self.address_string(), fmt % args)

    def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data: Any, status: int = 200) -> None:
        body = json.dumps({"ok": True, "data": data}, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _fail(self, message: str, code: str = "error", status: int = 400,
              extra: dict | None = None) -> None:
        err = {"message": message, "code": code}
        if extra:
            err.update(extra)
        body = json.dumps({"ok": False, "error": err}, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 8 * 1024 * 1024))
        try:
            obj = json.loads(raw.decode("utf-8"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            raise ApiError("请求体不是合法 JSON", "bad_json") from None

    def _index(self) -> None:
        """首页：把 /api/state 的结果内联进 HTML。

        好处：① 首屏零闪烁（模型名、主题、统计直接就是对的）
              ② 不依赖首帧后的 fetch，无头截图/弱网都稳定
        """
        target = paths.web_root() / "index.html"
        if not target.is_file():
            self._send(404, b"Not Found", "text/plain; charset=utf-8")
            return
        html = target.read_text(encoding="utf-8")
        try:
            payload = json.dumps(self._state(), ensure_ascii=False).replace("</", "<\\/")
            inject = f"<script>window.__BOOT_STATE__={payload};</script>"
            # ?demo=word|phrase|sentence：把示例卡片一起内联，首帧即可进预览页
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            demo_type = (qs.get("demo") or [""])[0]
            if demo_type in fixtures.SAMPLES:
                demo = self._demo(demo_type)
                demo["type"] = demo_type
                demo_json = json.dumps(demo, ensure_ascii=False).replace("</", "<\\/")
                inject += f"<script>window.__BOOT_DEMO__={demo_json};</script>"
        except Exception:
            log.exception("inject boot state failed")
            inject = ""
        html = html.replace("<!--BOOT_STATE-->", inject)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def _static(self, rel: str) -> None:
        root = paths.web_root().resolve()
        target = (root / rel).resolve()
        if not str(target).startswith(str(root)) or not target.is_file():
            if rel in ("", "/"):
                target = root / "index.html"
            else:
                self._send(404, b"Not Found", "text/plain; charset=utf-8")
                return
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif target.suffix in (".css",):
            ctype = "text/css; charset=utf-8"
        elif target.suffix in (".html", ".htm"):
            ctype = "text/html; charset=utf-8"
        elif target.suffix in (".svg",):
            ctype = "image/svg+xml"
        self._send(200, data, ctype)

    # ---------------- routing ----------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        try:
            if route in ("/", "/index.html"):
                self._index()
                return
            if route.startswith("/static/"):
                self._static(urllib.parse.unquote(route[len("/static/"):]))
                return
            if route == "/favicon.ico":
                icon = paths.resource_root() / "assets" / "icon.png"
                if icon.exists():
                    self._send(200, icon.read_bytes(), "image/png")
                else:
                    self._send(204, b"", "image/x-icon")
                return
            if route == "/api/health":
                self._json({"status": "ok", "version": paths.VERSION})
                return
            if route == "/api/state":
                self._json(self._state())
                return
            if route == "/api/changelog":
                self._json(changelog.public())
                return
            if route == "/api/cards":
                self._json({"cards": storage.list_all(), "stats": storage.stats()})
                return
            if route == "/api/demo":
                qs = urllib.parse.parse_qs(parsed.query)
                self._json(self._demo((qs.get("type") or ["word"])[0]))
                return
            if route == "/api/download":
                self._download(urllib.parse.parse_qs(parsed.query))
                return
            self._send(404, b"Not Found", "text/plain; charset=utf-8")
        except ApiError as e:
            self._fail(e.message, e.code, e.status)
        except Exception as e:  # noqa: BLE001
            log.exception("GET %s failed", route)
            self._fail(f"服务器内部错误：{e}", "internal", 500)

    def do_POST(self) -> None:  # noqa: N802
        route = urllib.parse.urlparse(self.path).path
        try:
            body = self._body()
            if route == "/api/ai/draft":
                self._json(self._draft(body))
            elif route == "/api/ai/refine":
                self._json(self._refine(body))
            elif route == "/api/render":
                self._json(self._render(body))
            elif route == "/api/ai/test":
                self._json(self._test(body))
            elif route == "/api/cards":
                self._json(self._add_card(body))
            elif route == "/api/cards/update":
                self._json(self._update_card(body))
            elif route == "/api/cards/delete":
                n = storage.delete(body.get("ids") or [])
                self._json({"deleted": n, "stats": storage.stats()})
            elif route == "/api/cards/clear-export":
                n = storage.clear_export(body.get("ids") or [])
                self._json({"cleared": n, "cards": storage.list_all(), "stats": storage.stats()})
            elif route == "/api/cards/export":
                self._json(self._export(body))
            elif route == "/api/settings":
                self._json(self._save_settings(body))
            elif route == "/api/diag":
                try:
                    with open(paths.data_root() / "diag.log", "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(body, ensure_ascii=False) + "\n")
                except Exception:
                    pass
                self._json({"logged": True})
            elif route == "/api/open-folder":
                self._json(self._open_folder(body))
            elif route == "/api/open-url":
                self._json(self._open_url(body))
            else:
                self._send(404, b"Not Found", "text/plain; charset=utf-8")
        except ApiError as e:
            self._fail(e.message, e.code, e.status)
        except ai.AIError as e:
            self._fail(e.message, e.code,
                       200 if e.code in ("missing_headword", "rejected", "multiple_entries",
                                     "unknown_headword", "no_definition", "not_a_word",
                                     "wrong_type", "headword_changed") else 502,
                       extra=e.extra)
        except ValueError as e:
            self._fail(str(e), "invalid", 400)
        except Exception as e:  # noqa: BLE001
            log.exception("POST %s failed", route)
            self._fail(f"服务器内部错误：{e}", "internal", 500)

    # ---------------- handlers ----------------
    def _state(self) -> dict[str, Any]:
        return {
            "app": {"name": paths.APP_NAME, "en_name": paths.APP_EN_NAME,
                    "version": paths.VERSION, "channel": paths.CHANNEL,
                    "label": paths.VERSION_LABEL, "frozen": paths.is_frozen(),
                    "repo": paths.PROJECT_URL, "license": paths.LICENSE_ID},
            "settings": cfg().public_state(),
            "stats": storage.stats(),
            # 上限由后端下发：界面加义项/例句时按同一份数字拦，避免「加了却存不进去」
            "limits": {"senses": models.MAX_SENSES, "examples": models.MAX_EXAMPLES},
            "paths": {"data": str(paths.data_root()), "exports": str(paths.exports_dir())},
        }

    def _demo(self, type_: str) -> dict[str, Any]:
        """离线示例：跳过 AI，用内置 fixture 走同一套渲染管线。"""
        if type_ not in fixtures.SAMPLES:
            raise ApiError("示例类别不合法", "bad_type")
        data = models.finalize(type_, fixtures.SAMPLES[type_])
        pair = renderer.render_pair(data)
        docs = renderer.preview_docs(data)
        return {"payload": data, "front": pair["front"], "back": pair["back"], "docs": docs,
                "parts": renderer.back_parts(data), "front_parts": renderer.front_parts(data),
                "name": models.card_name(data), "demo": True, "notes": []}

    def _creds(self, body: dict) -> dict[str, Any]:
        override: dict[str, Any] = {
            "provider": body.get("provider") or None,
            "api_key": body.get("api_key") or None,
            "base_url": body.get("base_url") or None,
            "model": body.get("model") or None,
        }
        # 测试连接时用「界面上当前的参数」，不必先保存
        if isinstance(body.get("params"), dict):
            override["params"] = body["params"]
        return cfg().active_credentials(override)

    def _draft(self, body: dict) -> dict[str, Any]:
        type_ = str(body.get("type") or "").strip()
        raw = str(body.get("raw") or "").strip()
        allow_multi = bool(body.get("allow_multi"))
        allow_long_word = bool(body.get("allow_long_word"))
        if type_ not in models.CARD_TYPES:
            raise ApiError("卡片类别不合法", "bad_type")
        if not raw:
            raise ai.AIError(models.REQUIRED_MSG[type_], "missing_headword")

        notes: list[str] = []
        # ⓪ 超长输入先截断：26k 字符原样进提示词既烧钱又不可控。
        #    切在句末/换行处，不把词切一半；切了就说清楚，不静默。
        if len(raw) > models.MAX_RAW_CHARS:
            cut = raw[:models.MAX_RAW_CHARS]
            edge = max(cut.rfind(ch) for ch in ".!?。！？…\n")
            if edge >= 400:
                cut = cut[:edge + 1]
            raw = cut.strip()
            notes.append(f"输入较长，只取了前 {len(raw)} 个字符参与制卡"
                         f"（上限 {models.MAX_RAW_CHARS} 字符）")

        # ① 本地粗判：明显多条主体时直接拦，省掉一次模型调用
        if not allow_multi:
            heads = models.heuristic_multi(raw, type_)
            if len(heads) >= 2:
                raise self._multi_error(heads, type_)
        # ② 本地粗判「不像英文单词」：明显是乱按键盘时不必调模型
        #    （与「多主体」无关，allow_multi 也照样拦）
        cand = models.headword_candidate(raw, type_)
        if models.looks_like_gibberish(cand, type_):
            raise ai.AIError(
                f"「{cand}」看起来不是英文单词 —— 请检查是不是误触了键盘，"
                f"或换成真正要记的{models.TYPE_LABEL.get(type_, '单词')}。",
                "not_a_word", extra={"headword": cand},
            )

        # ③ 类别与输入形态是否匹配：单词只允许一个词，词组至少两个词、别塞整句话。
        #    放在调模型之前，零成本、结果确定（以前全靠模型裁量，同一个输入时拦时过）。
        span = models.headword_span(raw, type_)
        words = span.split()
        shown = models.clip(span or raw)
        # 所有类别都先要「有英文」—— 好句也不例外：纯中文在好句卡下曾被告知
        # 「这只是个词，要制单词卡吗」，切过去照样被拦，等于把人绕了一圈。
        if not models.has_latin(raw):
            raise ai.AIError(
                f"「{shown}」里没有英文单词 —— 这个软件只做英语卡片，请录入英文内容。",
                "not_a_word", extra={"headword": shown},
            )
        if type_ == "word" and len(words) >= 2 and not allow_long_word:
            # 8 个词的句子以前先劝改词组、改过去又劝改好句，要跳两次；直接一步到位。
            nxt = "sentence" if len(words) > 6 else "phrase"
            if nxt == "sentence":
                raise ai.AIError(
                    f"「{shown}」有 {len(words)} 个词，更像一句话 —— 要制好句卡吗？",
                    "wrong_type", extra={"suggest_type": nxt, "headword": span},
                )
            raise ai.AIError(
                f"「{shown}」看起来是 {len(words)} 个词，不是单个单词 —— 要制词组卡吗？"
                f"如果是专有名词（如 iPhone 15、New York），也可以直接按单词卡保留音标。",
                "wrong_type",
                extra={"suggest_type": nxt, "headword": span, "allow_word": True},
            )
        if type_ == "phrase" and len(words) == 1:
            raise ai.AIError(
                f"「{shown}」只有一个词 —— 要制单词卡吗？词组卡没有音标和单复数。",
                "wrong_type", extra={"suggest_type": "word", "headword": span},
            )
        if type_ == "phrase" and len(words) > 6:
            raise ai.AIError(
                f"「{shown}」有 {len(words)} 个词，更像一句话 —— 要制好句卡吗？",
                "wrong_type", extra={"suggest_type": "sentence", "headword": span},
            )
        # 好句按「整句里的词数」判断，不能只看第一段英文（“Stop!” he shouted. 会被看成 1 个词）
        if type_ == "sentence" and len(re.findall(models._WORD_PAT, raw)) <= 1:
            raise ai.AIError(
                f"「{shown}」只是一个词 —— 要制单词卡吗？好句卡需要一整句话。",
                "wrong_type", extra={"suggest_type": "word", "headword": span or models.clip(raw)},
            )

        data, meta = ai.draft_with_meta(type_, raw, self._creds(body))
        result = models.guard_draft(type_, data, meta, raw)
        data = result["data"]
        # ③ 模型自己报告的多主体
        if not allow_multi and len(result["multi"]) >= 2:
            raise self._multi_error(result["multi"], type_)

        head = models.card_name(data) or "该内容"
        # ④ 主键保真：卡片主体必须是用户写的那一段，模型不能自己截断/替换
        #    （以前 `duplicate sample` 会被模型悄悄改成 `duplicate`，卡上主体换了词）
        if type_ in ("word", "phrase") and span and not models.same_headword(head, span):
            raise ai.AIError(
                f"卡片主体和你的输入对不上：你写的是「{models.clip(span)}」，"
                f"这次给出的主体是「{models.clip(head)}」。",
                "headword_changed", extra={"headword": head, "input": span},
            )
        # ④b 好句同样要保真：模型给半句或改写过的句子时，拉回原文那一整句
        #    （以前只靠 _raw_span「找得到就换」，截断的半句找得到、改写的整句找不到，
        #     两种都会直接出卡，卡片背的不是用户写的那句话）
        if type_ == "sentence":
            sent = models.best_sentence(raw, head)
            if sent and not models.same_headword(head, sent):
                data["headword"] = sent
                head = models.card_name(data)
                notes.append("卡片主体已按你输入的整句还原，翻译请顺手核对一下")
        # ⑤ 主键层面：这个词形本身立不立得住。**与「解释写了什么」无关**。
        #    立不住有两种：模型说 explained=false；或模型的 lemma 与 headword 不是同一个词
        #    （acommodate → accommodate：那只是「猜你想写哪个词」，不能拿它的释义冒充）。
        #    专名（iPhone）、屈折形式（apples）都算立得住，照常出卡。
        verdict = models.headword_verdict(meta)
        if type_ != "sentence":
            suggest = verdict["lemma"] if not models.lemma_matches(head, verdict["lemma"]) else ""
            if verdict["explained"] is False or suggest:
                raise ai.AIError(self._unknown_msg(head, suggest), "unknown_headword",
                                 extra={"headword": head, "suggest": suggest,
                                        "exists": verdict["exists"],
                                        "hint": verdict["reason"] or models.meta_reason(meta)})

        # ⑥ 主键立得住，但这次一条可用释义都没拿到（取数失败，不是「主键没意义」）
        ok, _msg = models.validate(type_, data)
        if not ok:
            if models.meaning_is_echo(data, head):
                raise ai.AIError(
                    f"模型把主体「{models.clip(head)}」直接抄进了解释的位置，没有给出真正的释义 —— "
                    f"可以重试一次；如果它反复这样，把你要的解释写进输入框再制卡最稳。",
                    "no_definition", extra={"hint": verdict["reason"] or models.meta_reason(meta)},
                )
            raise ai.AIError(self._no_definition_msg(type_, head), "no_definition",
                             extra={"hint": verdict["reason"] or models.meta_reason(meta)})

        pair = renderer.render_pair(data)
        docs = renderer.preview_docs(data)
        return {"payload": data, "front": pair["front"], "back": pair["back"], "docs": docs,
                "parts": renderer.back_parts(data), "front_parts": renderer.front_parts(data),
                "name": models.card_name(data), "notes": notes + result["notes"]}

    @staticmethod
    def _unknown_msg(head: str, suggest: str) -> str:
        head = models.clip(head)
        if suggest:
            suggest = models.clip(suggest)
            return (f"没有查到「{head}」这个词 —— 它可能是「{suggest}」的拼写错误。"
                    f"要用「{suggest}」重新制卡吗？")
        return (f"没有查到「{head}」这个词 —— 它可能不是英文单词，或拼写有误。"
                f"可以换一个词，或把解释写进输入框再试。")

    @staticmethod
    def _no_definition_msg(type_: str, head: str) -> str:
        if type_ == "sentence":
            return "没能为这句话生成中文翻译，请补充说明后重试。"
        return (f"「{models.clip(head)}」这个词是真实存在的，但这次没取到释义 —— "
                f"可以重试一次，或到设置里换一个模型。")

    @staticmethod
    def _multi_error(heads: list[str], type_: str) -> ai.AIError:
        label = models.TYPE_LABEL.get(type_, "内容")
        listed = "、".join(f"「{models.clip(h)}」" for h in heads[:5])
        return ai.AIError(
            f"输入里检测到 {len(heads)} 个{label}：{listed}。一张卡只能有一个主体{label}，"
            f"请把它们拆成多条，分别制卡。",
            "multiple_entries", extra={"entries": heads},
        )

    def _render(self, body: dict) -> dict[str, Any]:
        """纯本地重渲染（不调用 AI）：给可编辑界面用。"""
        type_ = str(body.get("type") or "").strip()
        if type_ not in models.CARD_TYPES:
            raise ApiError("卡片类别不合法", "bad_type")
        payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
        data = models.for_render(type_, payload)
        data["type"] = type_
        pair = renderer.render_pair(data)
        docs = renderer.preview_docs(data)
        return {"payload": data, "front": pair["front"], "back": pair["back"], "docs": docs,
                "parts": renderer.back_parts(data), "front_parts": renderer.front_parts(data),
                "name": models.card_name(data)}

    def _refine(self, body: dict) -> dict[str, Any]:
        type_ = str(body.get("type") or "").strip()
        data = body.get("payload") or {}
        instruction = str(body.get("instruction") or "").strip()
        history = [str(x) for x in (body.get("history") or []) if str(x).strip()]
        if type_ not in models.CARD_TYPES:
            raise ApiError("卡片类别不合法", "bad_type")
        if not instruction:
            raise ApiError("请输入微调意见", "empty_instruction")
        guard = models.structure_guard(instruction)
        if guard:
            raise ai.AIError(guard, "rejected")
        clean = models.finalize(type_, data)
        new_data = ai.refine(type_, clean, instruction, history, self._creds(body))
        pair = renderer.render_pair(new_data)
        docs = renderer.preview_docs(new_data)
        return {"payload": new_data, "front": pair["front"], "back": pair["back"], "docs": docs,
                "parts": renderer.back_parts(new_data), "front_parts": renderer.front_parts(new_data),
                "name": models.card_name(new_data)}

    def _test(self, body: dict) -> dict[str, Any]:
        creds = cfg().active_credentials({
            "provider": body.get("provider") or None,
            "api_key": body.get("api_key") or None,
            "base_url": body.get("base_url") or None,
            "model": body.get("model") or None,
        })
        return ai.test_connection(creds)

    def _add_card(self, body: dict) -> dict[str, Any]:
        type_ = str(body.get("type") or "").strip()
        if type_ not in models.CARD_TYPES:
            raise ApiError("卡片类别不合法", "bad_type")
        try:
            card = storage.insert(type_, body.get("payload") or {})
        except ValueError as e:
            raise ApiError(str(e), "invalid_card") from None
        return {"card": card, "stats": storage.stats()}

    def _update_card(self, body: dict) -> dict[str, Any]:
        """卡片编辑页保存：就地改写已有卡片，返库后卡片库立刻是新的。"""
        type_ = str(body.get("type") or "").strip()
        if type_ not in models.CARD_TYPES:
            raise ApiError("卡片类别不合法", "bad_type")
        try:
            card_id = int(body.get("id"))
        except (TypeError, ValueError):
            raise ApiError("缺少卡片编号", "bad_id") from None
        try:
            card = storage.update(card_id, type_, body.get("payload") or {})
        except ValueError as e:
            raise ApiError(str(e), "invalid_card") from None
        return {"card": card, "cards": storage.list_all(), "stats": storage.stats()}

    def _export(self, body: dict) -> dict[str, Any]:
        ids = [int(x) for x in (body.get("ids") or [])]
        if not ids:
            raise ApiError("请先勾选要导出的卡片", "empty_selection")
        csv_text, count = storage.build_csv(ids)
        stamp = storage.now_str()
        fname = "anki_cards_" + stamp.replace("-", "").replace(":", "").replace(" ", "_") + ".csv"
        target = paths.exports_dir() / fname
        target.write_text(csv_text, encoding="utf-8-sig", newline="")
        storage.mark_exported(ids, stamp)
        return {"file": str(target), "name": fname, "count": count, "stamp": stamp,
                "folder": str(paths.exports_dir()),
                "cards": storage.list_all(), "stats": storage.stats()}

    def _save_settings(self, body: dict) -> dict[str, Any]:
        c = cfg()
        provider = body.get("provider")
        if provider:
            if provider not in config.PRESET_MAP:
                raise ApiError("未知的服务商", "bad_provider")
            c.set_provider(
                provider,
                api_key=body.get("api_key") if "api_key" in body else None,
                base_url=body.get("base_url") if "base_url" in body else None,
                model=body.get("model") if "model" in body else None,
            )
            try:
                if body.get("reset_params"):
                    c.reset_provider_params(provider)
                elif isinstance(body.get("params"), dict):
                    c.set_provider_params(provider, body["params"])
            except ValueError as e:
                raise ApiError(str(e), "bad_params") from None
            # 其它服务商的草稿一起落盘：只跳过写坏的，不连累整体保存
            extra_map = body.get("params_map")
            if isinstance(extra_map, dict):
                for other_pid, other in extra_map.items():
                    if other_pid == provider or other_pid not in config.PRESET_MAP:
                        continue
                    if not isinstance(other, dict):
                        continue
                    try:
                        c.set_provider_params(other_pid, other)
                    except ValueError:
                        log.warning("skip invalid params for provider %s", other_pid)
        if body.get("active_provider"):
            c.set("active_provider", body["active_provider"])
        for key, cast in (("temperature", float), ("timeout", int), ("theme", str),
                          ("accent", str), ("reduce_motion", bool), ("structured_output", bool),
                          ("quick_start_seen", bool), ("help_min", bool)):
            if key in body:
                try:
                    c.set(key, cast(body[key]))
                except Exception:
                    pass
        return {"settings": c.public_state()}

    def _open_folder(self, body: dict) -> dict[str, Any]:
        which = str(body.get("which") or "data")
        folder = paths.exports_dir() if which == "exports" else paths.data_root()
        path = str(body.get("path") or folder)
        try:
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606
            else:
                import subprocess
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        except Exception as e:  # noqa: BLE001
            raise ApiError(f"无法打开文件夹：{e}", "open_failed") from None
        return {"opened": path}

    def _open_url(self, body: dict) -> dict[str, Any]:
        """用系统默认浏览器打开项目主页。

        只接受白名单地址（当前只有项目主页），避免这个接口被当成
        「打开任意 URL」的通道滥用。
        """
        url = str(body.get("url") or paths.PROJECT_URL).strip()
        allowed = {paths.PROJECT_URL, paths.PROJECT_URL.rstrip("/")}
        if url not in allowed:
            raise ApiError("只能打开项目主页", "url_not_allowed")
        try:
            if sys.platform == "win32":
                os.startfile(url)  # noqa: S606
            else:
                import subprocess
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", url])
        except Exception as e:  # noqa: BLE001
            raise ApiError(f"无法打开浏览器：{e}", "open_failed") from None
        return {"opened": url}

    def _download(self, query: dict) -> None:
        name = (query.get("name") or [""])[0]
        if not name:
            self._send(400, b"missing name", "text/plain; charset=utf-8")
            return
        target = (paths.exports_dir() / os.path.basename(name)).resolve()
        if not target.is_file():
            self._send(404, b"Not Found", "text/plain; charset=utf-8")
            return
        data = target.read_bytes()
        self._send(200, data, "text/csv; charset=utf-8",
                   {"Content-Disposition": f'attachment; filename="{target.name}"'})


class _Server(ThreadingHTTPServer):
    """注意：allow_reuse_address 必须关掉。

    Windows 上 SO_REUSEADDR 的语义是「允许别的进程抢同一个端口」，
    两个实例会各自接走一部分请求（表现为偶发 POST 直接断连），必须禁用。
    """

    allow_reuse_address = False
    daemon_threads = True


def start(host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    storage.init()
    cfg()  # 预热配置
    httpd = _Server((host, port), Handler)
    actual = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, name="cardlightning-http", daemon=True).start()
    return httpd, actual
