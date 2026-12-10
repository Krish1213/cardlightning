"""配置管理 + API Key 本地加密（Windows DPAPI，无需 pywin32）。

配置结构（data/config.json）：
{
  "version": 1,
  "active_provider": "deepseek",
  "providers": {
     "deepseek": {"api_key": "<enc>", "base_url": "...", "model": "...", "has_key": true},
     ...
  },
  "temperature": 0.2,
  "structured_output": true,
  "timeout": 90,
  "theme": "light",          // light | dark | system
  "accent": "violet",
  "reduce_motion": false
}
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
import threading
from copy import deepcopy
from ctypes import wintypes
from typing import Any

from . import params, paths

_LOCK = threading.RLock()

PROVIDER_PRESETS: list[dict[str, Any]] = [
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
        "models": ["deepseek-flash", "deepseek-v4-pro"],
        # DeepSeek 默认开启思考模式：思考 token 会先吃满 max_tokens，且 temperature 失效。
        # 制卡是「抽取 + 补全」，不需要思考，这里显式关掉。
        "extra_body": {"thinking": {"type": "disabled"}},
        "hint": "2026-07 起 deepseek-chat / deepseek-reasoner 已停用，现役是 deepseek-flash；"
                "本软件默认关闭其思考模式（否则 temperature 会被忽略）。",
        "console": "https://platform.deepseek.com/api_keys",
    },
    {
        "id": "openai",
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-5-mini",
        "models": ["gpt-5-mini", "gpt-5-nano", "gpt-6-luna", "gpt-4o-mini", "gpt-5.4-mini"],
        "extra_body": {},
        "hint": "需要海外网络。gpt-5 系列不接受自定义 temperature，程序会自动省略该参数。",
        "console": "https://platform.openai.com/api-keys",
    },
    {
        "id": "qwen",
        "label": "通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "models": ["qwen-plus", "qwen3.7-plus", "qwen3.8-flash", "qwen-flash", "qwen3.8-max"],
        "extra_body": {"enable_thinking": False},
        "hint": "阿里云百炼兼容模式。已默认关闭 Qwen3 系列的思考模式。",
        "console": "https://bailian.console.aliyun.com/",
    },
    {
        "id": "zhipu",
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4.6",
        "models": ["glm-4.6", "glm-5.3", "glm-5.2", "glm-4-flash"],
        "extra_body": {},
        "hint": "GLM-5.x 强制思考模式，做制卡建议用 glm-4.6（更稳更省）。",
        "console": "https://bigmodel.cn/usercenter/apikeys",
    },
    {
        "id": "moonshot",
        "label": "Kimi / Moonshot",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "kimi-k3.1-pro",
        "models": ["kimi-k3.1-pro", "kimi-k2.6", "kimi-k2.5"],
        "extra_body": {},
        "hint": "国内平台用 .cn 域名；模型名请以控制台「模型列表」为准。",
        "console": "https://platform.moonshot.cn/console/api-keys",
    },
    {
        "id": "ollama",
        "label": "Ollama 本地",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen3:8b",
        "models": ["qwen3:8b", "qwen3:4b", "llama3.1:8b", "deepseek-r1:7b"],
        "extra_body": {},
        "hint": "本机跑模型，无需 API Key；先 `ollama serve` 并 `ollama pull qwen3:8b`。",
        "console": "https://ollama.com/",
    },
    {
        "id": "custom",
        "label": "自定义",
        "base_url": "",
        "model": "",
        "models": [],
        "extra_body": {},
        "hint": "任意 OpenAI 兼容网关（硅基流动、Azure、自建代理等）。",
        "console": "",
    },
]

PRESET_MAP = {p["id"]: p for p in PROVIDER_PRESETS}

# 曾经作为预设默认值、如今已停用或不合用的模型名。
# 只在这些字段「恰好等于旧默认值」时才自动迁移——用户自己填的值不动。
RETIRED_DEFAULTS: dict[str, tuple[str, ...]] = {
    "deepseek": ("deepseek-chat", "deepseek-reasoner", "deepseek-v3", "deepseek-v3.1"),
    "zhipu": ("glm-4-plus",),
    "moonshot": ("moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"),
    "openai": (),
    "qwen": (),
}

DEFAULTS: dict[str, Any] = {
    "version": 3,
    "active_provider": "deepseek",
    "providers": {},
    # 按服务商分别保存的高级参数（temperature / top_p / thinking ... 见 app/params.py）
    "provider_params": {},
    "temperature": 0.2,
    "structured_output": True,
    "timeout": 90,
    "theme": "light",
    "accent": "violet",
    "reduce_motion": False,
    "quick_start_seen": False,     # 首次启动弹过「快速上手」了没
    "help_min": False,             # 左下角「3 分钟上手」帮助卡是否收起
    "last_export_dir": "",
}


# --------------------------------------------------------------------------
# DPAPI
# --------------------------------------------------------------------------
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_available() -> bool:
    return sys.platform == "win32"


def _blob(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def dpapi_encrypt(text: str) -> str:
    if not text:
        return ""
    if not _dpapi_available():
        return "b64:" + base64.b64encode(text.encode("utf-8")).decode("ascii")
    try:
        in_blob, _keep = _blob(text.encode("utf-8"))
        out_blob = _DATA_BLOB()
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0x1,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError("CryptProtectData failed")
        try:
            raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
        return "dpapi:" + base64.b64encode(raw).decode("ascii")
    except Exception:
        return "b64:" + base64.b64encode(text.encode("utf-8")).decode("ascii")


def dpapi_decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        if token.startswith("dpapi:"):
            raw = base64.b64decode(token[6:])
            in_blob, _keep = _blob(raw)
            out_blob = _DATA_BLOB()
            ok = ctypes.windll.crypt32.CryptUnprotectData(
                ctypes.byref(in_blob), None, None, None, None, 0x1, ctypes.byref(out_blob)
            )
            if not ok:
                return ""
            try:
                data = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            finally:
                ctypes.windll.kernel32.LocalFree(out_blob.pbData)
            return data.decode("utf-8", "replace")
        if token.startswith("b64:"):
            return base64.b64decode(token[4:]).decode("utf-8", "replace")
        # 兼容早期明文
        return token
    except Exception:
        return ""


# --------------------------------------------------------------------------
# Config store
# --------------------------------------------------------------------------
class Config:
    def __init__(self) -> None:
        self.path = paths.config_path()
        self._data: dict[str, Any] = deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        with _LOCK:
            try:
                if self.path.exists():
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        merged = deepcopy(DEFAULTS)
                        merged.update({k: v for k, v in raw.items() if k != "providers"})
                        merged["providers"] = raw.get("providers") or {}
                        self._data = merged
            except Exception:
                self._data = deepcopy(DEFAULTS)
            if self._migrate():
                self.save()

    def _migrate(self) -> bool:
        """把「旧预设默认值」升级成现行默认值，返回是否有改动。

        只在字段值恰好等于旧默认值时替换：用户手动填过的模型名不会被覆盖。
        """
        changed = False
        providers = self._data.setdefault("providers", {})
        for pid, old_values in RETIRED_DEFAULTS.items():
            entry = providers.get(pid)
            if not isinstance(entry, dict):
                continue
            current = (entry.get("model") or "").strip()
            if current and current in old_values:
                entry["model"] = PRESET_MAP[pid]["model"]
                changed = True
        if int(self._data.get("version", 1)) < 3:
            self._data["version"] = 3
            changed = True
        return changed

    def save(self) -> None:
        with _LOCK:
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    # ---------------- generic getters ----------------
    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        with _LOCK:
            self._data[key] = value
            self.save()

    def update(self, patch: dict[str, Any]) -> None:
        with _LOCK:
            for k, v in patch.items():
                if k in ("providers", "api_key"):
                    continue
                self._data[k] = v
            self.save()

    # ---------------- providers ----------------
    def provider_entry(self, pid: str) -> dict[str, Any]:
        preset = PRESET_MAP.get(pid, {})
        entry = self._data.setdefault("providers", {}).get(pid, {})
        return {
            "id": pid,
            "base_url": entry.get("base_url") or preset.get("base_url", ""),
            "model": entry.get("model") or preset.get("model", ""),
            "api_key_enc": entry.get("api_key", ""),
        }

    def api_key(self, pid: str) -> str:
        return dpapi_decrypt(self.provider_entry(pid)["api_key_enc"])

    def set_provider(self, pid: str, api_key: str | None = None, base_url: str | None = None,
                     model: str | None = None) -> None:
        with _LOCK:
            providers = self._data.setdefault("providers", {})
            entry = providers.setdefault(pid, {})
            if api_key is not None:
                entry["api_key"] = dpapi_encrypt(api_key) if api_key else ""
            if base_url is not None:
                entry["base_url"] = base_url.strip()
            if model is not None:
                entry["model"] = model.strip()
            self.save()

    def active_credentials(self, override: dict[str, Any] | None = None) -> dict[str, Any]:
        pid = (override or {}).get("provider") or self._data.get("active_provider") or "deepseek"
        entry = self.provider_entry(pid)
        api_key = (override or {}).get("api_key")
        if api_key is None:
            api_key = dpapi_decrypt(entry["api_key_enc"])
        params = self.params_for(pid, (override or {}).get("params"))
        return {
            "provider": pid,
            "base_url": (override or {}).get("base_url") or entry["base_url"],
            "model": (override or {}).get("model") or entry["model"],
            "api_key": api_key,
            "extra_body": dict(PRESET_MAP.get(pid, {}).get("extra_body") or {}),
            "params": params,
            # 兼容旧调用方：温度仍是「params 里的温度」
            "temperature": float(params.get("temperature") or 0.2),
            "timeout": int(self._data.get("timeout", 90)),
            "structured_output": bool(self._data.get("structured_output", True)),
        }

    # ---------------- 高级参数（按服务商） ----------------
    def params_for(self, pid: str, override: dict[str, Any] | None = None) -> dict[str, Any]:
        """某服务商当前生效的参数（已归一化、含默认值）。"""
        stored = (self._data.get("provider_params") or {}).get(pid) or {}
        if override is not None:
            stored = {**stored, **override}
        return params.normalize(pid, stored)

    def set_provider_params(self, pid: str, patch: dict[str, Any]) -> dict[str, Any]:
        """保存某服务商的参数。只接受该服务商 spec 白名单内的键。"""
        if pid not in PRESET_MAP:
            raise ValueError("未知的服务商")
        clean = params.normalize(pid, {**(self.params_for(pid)), **(patch or {})}, strict=True)
        with _LOCK:
            self._data.setdefault("provider_params", {})[pid] = clean
            self.save()
        return clean

    def reset_provider_params(self, pid: str) -> dict[str, Any]:
        with _LOCK:
            self._data.setdefault("provider_params", {}).pop(pid, None)
            self.save()
        return self.params_for(pid)

    def public_state(self) -> dict[str, Any]:
        """给前端的安全视图（不含 API Key 明文）。"""
        providers = {}
        for p in PROVIDER_PRESETS:
            entry = self.provider_entry(p["id"])
            providers[p["id"]] = {
                "base_url": entry["base_url"],
                "model": entry["model"],
                "has_key": bool(entry["api_key_enc"]),
                "key_hint": self._mask_key(entry["api_key_enc"]),
                "models": p.get("models") or [],
            }
        presets = [{**p, "param_specs": params.specs(p["id"])} for p in PROVIDER_PRESETS]
        return {
            "active_provider": self._data.get("active_provider", "deepseek"),
            "providers": providers,
            "params": {p["id"]: self.params_for(p["id"]) for p in PROVIDER_PRESETS},
            "temperature": self._data.get("temperature", 0.2),
            "structured_output": self._data.get("structured_output", True),
            "timeout": self._data.get("timeout", 90),
            "theme": self._data.get("theme", "light"),
            "accent": self._data.get("accent", "violet"),
            "reduce_motion": self._data.get("reduce_motion", False),
            "quick_start_seen": bool(self._data.get("quick_start_seen", False)),
            "help_min": bool(self._data.get("help_min", False)),
            "presets": presets,
            "model_rules": params.model_rules(),
        }

    @staticmethod
    def _mask_key(enc: str) -> str:
        plain = dpapi_decrypt(enc)
        if not plain:
            return ""
        if len(plain) <= 10:
            return "•" * len(plain)
        return f"{plain[:4]}{'•' * 6}{plain[-4:]}"
