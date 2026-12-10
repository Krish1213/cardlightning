"""AI 请求参数：白名单、默认值、归一化与请求体映射。

设计原则
--------
参数由「数据」描述（spec），前端按 spec 自动渲染控件，后端按同一份 spec 做白名单
校验。要新增一个厂商或一个参数，只需要往 `_PROVIDER_EXTRA` 里加一条，界面会自己长
出来，不需要碰任何 UI 代码。

数据流
------
config.json: provider_params[pid] = {...}
        ↓ normalize()   —— clamp、类型转换、丢弃未知键
        ↓ build_body()  —— 映射成接口字段（thinking → {"thinking": {"type": ...}}）
请求 payload 顶层字段

为什么不用 extra_body 包一层
--------------------------
本项目直接用 urllib 发 JSON，所谓 extra_body 只是 OpenAI SDK 的入参约定，落到
HTTP 上同样是顶层字段。所以这里统一输出「顶层字段」，谁该嵌套谁自己嵌套。
"""
from __future__ import annotations

import json
import re
from typing import Any

# ---------------------------------------------------------------------------
# spec 构造
# ---------------------------------------------------------------------------
GROUP_LABELS = {
    "sampling": "采样",
    "limit": "输出",
    "penalty": "重复惩罚",
    "thinking": "思考 / 推理",
}


def _sp(key: str, label: str, kind: str, default: Any = None, **kw: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {"key": key, "label": label, "kind": kind, "default": default}
    spec.update(kw)
    return spec


# 所有服务商共有的 OpenAI 标准参数
_BASE: list[dict[str, Any]] = [
    _sp("temperature", "温度", "number", 0.2, min=0, max=2, step=0.05, group="sampling",
        hint="越低越稳定，制卡建议 0.1 – 0.3"),
    _sp("top_p", "top_p（核采样）", "number", None, min=0, max=1, step=0.05, group="sampling",
        hint="与温度二选一；留空表示不发送"),
    _sp("max_tokens", "最大输出 tokens", "int", None, min=64, max=65536, step=1, group="limit",
        hint="留空按用途自动（制卡 1800 / 微调 2000 / 连接检测 384）"),
    _sp("stop", "停止词", "stoplist", "", group="limit",
        hint="多个用逗号分隔，最多 4 个；命中即截断"),
    _sp("seed", "随机种子", "int", None, min=0, max=2147483647, step=1, group="limit",
        hint="固定后可复现；部分模型不支持，不支持会被自动省略"),
    _sp("frequency_penalty", "频率惩罚", "number", None, min=-2, max=2, step=0.1,
        group="penalty", hint="正值降低重复用词"),
    _sp("presence_penalty", "存在惩罚", "number", None, min=-2, max=2, step=0.1,
        group="penalty", hint="正值鼓励引入新话题"),
]

_THINKING_CHOICES = [
    {"value": "disabled", "label": "关闭思考"},
    {"value": "enabled", "label": "开启思考"},
]

_BOOL3 = [
    {"value": "", "label": "不发送"},
    {"value": "true", "label": "是"},
    {"value": "false", "label": "否"},
]


# 各家专有参数（依据 2026-12 官方文档）
_PROVIDER_EXTRA: dict[str, list[dict[str, Any]]] = {
    "deepseek": [
        _sp("thinking", "思考模式", "select", "disabled", options=_THINKING_CHOICES,
            group="thinking",
            hint="V4 系支持；思考 token 计入输出且温度失效，制卡建议关闭"),
        _sp("reasoning_effort", "推理强度", "select", "",
            options=[{"value": "", "label": "模型默认"},
                     {"value": "low", "label": "low"},
                     {"value": "high", "label": "high"},
                     {"value": "max", "label": "max"}],
            group="thinking", hint="仅思考开启时生效"),
    ],
    "openai": [
        _sp("reasoning_effort", "推理强度", "select", "",
            options=[{"value": "", "label": "模型默认"},
                     {"value": "none", "label": "none"},
                     {"value": "low", "label": "low"},
                     {"value": "medium", "label": "medium"},
                     {"value": "high", "label": "high"},
                     {"value": "xhigh", "label": "xhigh"},
                     {"value": "max", "label": "max"}],
            group="thinking",
            hint="仅 GPT-5/6、o 系推理模型支持；不支持的档位会被自动省略"),
    ],
    "qwen": [
        _sp("enable_thinking", "深度思考", "select", "false",
            options=[{"value": "", "label": "不发送"},
                     {"value": "false", "label": "关闭"},
                     {"value": "true", "label": "开启"}],
            group="thinking",
            hint="Qwen3 及以上混合思考模型支持；思考会显著增加输出 token"),
        _sp("thinking_budget", "思考预算 tokens", "int", None, min=0, max=131072, step=1,
            group="thinking", hint="思考过程最大 token；留空用模型默认"),
    ],
    "zhipu": [
        _sp("thinking", "深度思考", "select", "disabled", options=_THINKING_CHOICES,
            group="thinking",
            hint="GLM-4.6 可关；GLM-5.3 及以上强制开启（会自动改为 enabled）"),
        _sp("reasoning_effort", "推理强度", "select", "",
            options=[{"value": "", "label": "模型默认"},
                     {"value": "low", "label": "low"},
                     {"value": "high", "label": "high"},
                     {"value": "max", "label": "max"}],
            group="thinking", hint="仅 GLM-5.2 及以上支持思考时生效"),
        _sp("do_sample", "采样解码", "select", "",
            options=[{"value": "", "label": "不发送"},
                     {"value": "true", "label": "采样（默认）"},
                     {"value": "false", "label": "贪心（更确定）"}],
            group="sampling", hint="智谱专有；false 时总取最高概率词，输出最稳定"),
    ],
    "moonshot": [
        _sp("thinking", "思考模式", "select", "",
            options=[{"value": "", "label": "不发送"},
                     {"value": "disabled", "label": "关闭思考"},
                     {"value": "enabled", "label": "开启思考"}],
            group="thinking",
            hint="K3 系列不支持该参数；kimi-k2.6 可传 disabled 关闭"),
        _sp("reasoning_effort", "推理强度", "select", "",
            options=[{"value": "", "label": "模型默认"},
                     {"value": "low", "label": "low"},
                     {"value": "high", "label": "high"},
                     {"value": "max", "label": "max"}],
            group="thinking", hint="K3 系列支持，默认 max"),
    ],
    "ollama": [
        _sp("seed", "随机种子", "int", None, min=0, max=2147483647, step=1, group="limit",
            hint="本地模型可复现输出；上下文长度需在 Modelfile 的 num_ctx 设置"),
    ],
    "custom": [],
}


# 模型层面的硬约束：不是「建议」，是上游会直接报错的规则。
# (正则, 规则, 提示文案)
_MODEL_RULES: list[tuple[str, dict[str, Any], str]] = [
    (r"^kimi-k3", {"omit": ["temperature", "top_p", "presence_penalty", "frequency_penalty"]},
     "Kimi K3 系列固定采样参数，温度 / top_p / 惩罚项已自动省略"),
    (r"^kimi-k2\.7", {"omit": ["temperature", "top_p", "presence_penalty", "frequency_penalty"]},
     "Kimi K2.7 系列固定采样参数，温度 / top_p / 惩罚项已自动省略"),
    (r"^(gpt-5|gpt-6|o[1-9])",
     {"omit": ["temperature", "top_p"]},
     "该模型不接受自定义采样参数，温度 / top_p 已自动省略"),
    (r"^glm-5\.[34]", {"force": {"thinking": "enabled"}},
     "GLM-5.3 及以上强制开启思考，已自动设为 enabled"),
]


# ---------------------------------------------------------------------------
# 对外接口
# ---------------------------------------------------------------------------
def specs(pid: str) -> list[dict[str, Any]]:
    """某个服务商的完整参数表（标准参数 + 专有参数）。"""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for spec in _BASE + _PROVIDER_EXTRA.get(pid, []):
        if spec["key"] in seen:      # 专有参数可覆盖同名的标准参数（如 ollama 的 seed）
            out = [s for s in out if s["key"] != spec["key"]]
        seen.add(spec["key"])
        out.append(spec)
    return out


def defaults(pid: str) -> dict[str, Any]:
    return {s["key"]: s["default"] for s in specs(pid)}


def validate_extra_json(text: Any) -> str:
    """校验「额外参数 JSON」。空串合法；必须是对象；不允许覆盖关键字段。"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    try:
        obj = json.loads(raw)
    except Exception:
        raise ValueError("额外参数不是合法 JSON，请检查括号与引号") from None
    if not isinstance(obj, dict):
        raise ValueError("额外参数必须是一个 JSON 对象，例如 {\"num_ctx\": 8192}")
    banned = {"model", "messages", "stream", "stream_options"}
    hit = sorted(banned & set(obj))
    if hit:
        raise ValueError(f"额外参数不能覆盖 {', '.join(hit)}（由程序管理）")
    return json.dumps(obj, ensure_ascii=False, indent=2)


def normalize(pid: str, raw: Any, strict: bool = False) -> dict[str, Any]:
    """把任意输入整理成规范参数：clamp 到范围内、类型正确、丢弃未知键。

    strict=True 时，「额外参数 JSON」写错会抛 ValueError（保存路径用，避免静默丢配置）；
    读配置/发请求时用 strict=False，坏的 JSON 视为空，不让历史脏数据阻断请求。
    """
    src = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {}
    for s in specs(pid):
        key, kind = s["key"], s["kind"]
        value = src.get(key, s["default"])
        if kind in ("number", "int"):
            if value is None or value == "":
                out[key] = None
                continue
            try:
                num = float(value)
            except Exception:
                out[key] = s["default"]
                continue
            lo, hi = s.get("min"), s.get("max")
            if lo is not None:
                num = max(float(lo), num)
            if hi is not None:
                num = min(float(hi), num)
            out[key] = int(round(num)) if kind == "int" else round(num, 3)
        elif kind == "select":
            allowed = [o["value"] for o in s.get("options") or []]
            out[key] = value if value in allowed else s["default"]
        else:  # stoplist
            out[key] = str(value or "").strip()
    try:
        out["extra_json"] = validate_extra_json(src.get("extra_json", ""))
    except ValueError:
        if strict:
            raise
        out["extra_json"] = ""
    return out


def build_body(pid: str, params: Any, model: str = "") -> tuple[dict[str, Any], list[str]]:
    """把参数映射成请求体顶层字段，返回 (字段, 提示列表)。"""
    p = normalize(pid, params)
    omit: set[str] = set()
    force: dict[str, Any] = {}
    notices: list[str] = []
    name = (model or "").strip()
    for pattern, rule, note in _MODEL_RULES:
        if name and re.search(pattern, name, re.I):
            omit.update(rule.get("omit") or [])
            force.update(rule.get("force") or {})
            if note:
                notices.append(note)
            break

    body: dict[str, Any] = {}
    for s in specs(pid):
        key, value = s["key"], p.get(s["key"])
        if key in omit:
            continue
        if key == "thinking":
            value = force.get("thinking", value)
            if not value:
                continue
            body["thinking"] = {"type": value}
        elif key == "enable_thinking":
            if value in (None, ""):
                continue
            body["enable_thinking"] = value == "true"
        elif key == "do_sample":
            if value in (None, ""):
                continue
            body["do_sample"] = value == "true"
        elif s["kind"] == "stoplist":
            items = [x.strip() for x in re.split(r"[,，\n]", str(value or "")) if x.strip()]
            if items:
                body["stop"] = items[:4]
        elif value in (None, ""):
            continue
        else:
            body[key] = value

    # 额外 JSON 最后合并：让高级用户能覆盖前面任何同名字段
    if p.get("extra_json"):
        try:
            extra = json.loads(p["extra_json"])
        except Exception:
            extra = {}
        if isinstance(extra, dict):
            for k, v in extra.items():
                if k in ("model", "messages", "stream", "stream_options"):
                    continue
                body[k] = v
    return body, notices


def model_notices(pid: str, params: Any, model: str) -> list[str]:
    return build_body(pid, params, model)[1]


def model_rules() -> list[dict[str, Any]]:
    """模型硬约束的可序列化视图，前端用它做即时提示与控件禁用（前后端零重复）。"""
    return [{"pattern": p, "omit": list(r.get("omit") or []),
             "force": dict(r.get("force") or {}), "notice": n}
            for p, r, n in _MODEL_RULES]


def describe(pid: str, params: Any, model: str = "") -> dict[str, Any]:
    """给前端/调试用：参数表 + 默认值 + 当前生效的请求字段。"""
    body, notices = build_body(pid, params, model)
    return {"specs": specs(pid), "defaults": defaults(pid), "body": body, "notices": notices}
