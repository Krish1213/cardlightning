"""卡片渲染：唯一真源。

预览与 CSV 导出共用同一份 HTML（内联样式、单行、无换行），因此
"软件内预览效果 == 导入 Anki 后效果" 由代码结构保证，而非靠人眼保持同步。

`back_parts()` 把背面拆成结构化片段：前端据此渲染**可编辑**的背面，
但所有样式与文本片段仍然出自这里 —— 编辑界面上看到的就是导出的卡片。
"""
from __future__ import annotations

import html as _html
import re
from typing import Any

# ---------------------------------------------------------------- 设计令牌
INK = "#221a3d"
INK_2 = "#453a63"
MUTED = "#736c8e"
ACCENT = "#6d4aff"
ACCENT_SOFT = "#efe9ff"
LINE = "#ece7f9"
SURFACE = "#f8f6ff"
WHITE = "#ffffff"
SHELL_FONT = ("-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC',"
              "'Microsoft YaHei UI','Microsoft YaHei',Roboto,sans-serif")
MONO = "'SFMono-Regular',ui-monospace,Consolas,'Liberation Mono',monospace"

S_SHELL = (f"font-family:{SHELL_FONT};color:{INK};background:{WHITE};"
           "border-radius:14px;padding:22px 20px;"
           "box-sizing:border-box;max-width:34em;margin:0 auto;text-align:left;")
S_FRONT_STAGE = ("display:flex;align-items:center;justify-content:center;"
                 "min-height:9.5em;padding:1.6em 0;")
S_HEAD_FRONT = ("font-size:2.05em;font-weight:750;line-height:1.2;letter-spacing:.005em;"
                "text-align:center;color:" + INK + ";word-break:break-word;overflow-wrap:anywhere;")
S_HEAD_FRONT_SENT = ("font-size:1.18em;font-weight:600;line-height:1.75;letter-spacing:.005em;"
                     "text-align:center;color:" + INK + ";word-break:break-word;overflow-wrap:anywhere;")
S_HEAD_BACK = ("font-size:1.5em;font-weight:750;line-height:1.3;text-align:center;"
               "color:" + INK + ";word-break:break-word;overflow-wrap:anywhere;")
S_HEAD_BACK_SENT = ("font-size:1.02em;font-weight:600;line-height:1.7;text-align:center;"
                    "color:" + INK + ";word-break:break-word;overflow-wrap:anywhere;")
S_DIVIDER = ("height:1px;background:linear-gradient(90deg,rgba(236,231,249,0),"
             + LINE + ",rgba(236,231,249,0));margin:1.05em 0 .2em;")
S_SENSE = ("margin-top:.9em;background:" + SURFACE + ";border:1px solid " + LINE + ";"
           "border-radius:16px;padding:.85em .95em;text-align:left;")
S_SENSE_HEAD = "display:flex;align-items:center;gap:.5em;flex-wrap:wrap;"
S_POS = ("flex:0 0 auto;font-size:.62em;font-weight:800;letter-spacing:.04em;color:" + ACCENT +
         ";background:" + ACCENT_SOFT + ";border-radius:7px;padding:.22em .5em;line-height:1.5;")
S_MEANING = f"font-size:1.02em;font-weight:650;color:{INK_2};line-height:1.45;"
S_META = (f"margin-top:.42em;font-size:.78em;color:{MUTED};line-height:1.6;"
          "display:flex;flex-wrap:wrap;gap:.7em;align-items:center;")
S_META_ITEM = "display:inline-flex;align-items:center;gap:.32em;"
S_META_LABEL = "font-size:.92em;color:#a49cbd;font-weight:600;"
S_META_PHON = f"font-family:{MONO};font-size:1.02em;color:{MUTED};"
S_EX = (f"margin-top:.62em;padding-left:.72em;border-left:2px solid #ddd5f7;"
        "line-height:1.6;")
S_EX_EN = f"font-size:.92em;color:{INK};line-height:1.6;"
S_EX_ZH = f"margin-top:.18em;font-size:.84em;color:{MUTED};line-height:1.6;"
S_TRANS = (f"margin-top:.9em;background:{SURFACE};border:1px solid {LINE};border-radius:16px;"
           f"padding:.85em 1em;text-align:left;font-size:.95em;color:{INK_2};line-height:1.75;")
S_TRANS_LABEL = (f"display:block;font-size:.62em;font-weight:800;letter-spacing:.12em;"
                 f"text-transform:uppercase;color:{ACCENT};margin-bottom:.3em;")
S_HL = (f"color:{ACCENT};font-weight:700;text-decoration:underline;"
        "text-decoration-thickness:2px;text-underline-offset:2px;")


def esc(text: Any) -> str:
    return _html.escape("" if text is None else str(text), quote=False)


def _attrescape(text: Any) -> str:
    return _html.escape("" if text is None else str(text), quote=True)


# ------------------------------------------------------------------ 词形
# 与 models._LATIN 保持一致（单测里有比对）：拉丁字母 + 扩展 + 数字，
# 内部的撇号 / 连字符 / 点号。résumé、COVID-19、e.g. 都是一个词形。
_LATIN = "0-9A-Za-z\u00c0-\u024f\u1e00-\u1eff"
_BOUND_L = rf"(?<![{_LATIN}])"
_BOUND_R = rf"(?![{_LATIN}])"


# ------------------------------------------------------------------ 高亮
_INFLECT_CACHE: dict[str, list[str]] = {}


# 常见不规则动词：base -> 过去式 / 过去分词（有几种写几种）。
# 只收考试与日常高频的，用来补规则形态表覆盖不到的部分：
# 没有它，"shoot up" 的例句 "Prices shot up" 会被当成「不含主体词」直接丢掉。
_IRREGULAR = {
    "be": ("was", "were", "been"), "become": ("became",), "begin": ("began", "begun"),
    "bite": ("bit", "bitten"), "blow": ("blew", "blown"), "break": ("broke", "broken"),
    "bring": ("brought",), "build": ("built",), "burn": ("burnt",), "buy": ("bought",),
    "catch": ("caught",), "choose": ("chose", "chosen"), "come": ("came",), "cost": ("cost",),
    "cut": ("cut",), "deal": ("dealt",), "dig": ("dug",), "do": ("did", "done"),
    "draw": ("drew", "drawn"), "dream": ("dreamt",), "drink": ("drank", "drunk"),
    "drive": ("drove", "driven"), "eat": ("ate", "eaten"), "fall": ("fell", "fallen"),
    "feed": ("fed",), "feel": ("felt",), "fight": ("fought",), "find": ("found",),
    "fly": ("flew", "flown"), "forget": ("forgot", "forgotten"), "forgive": ("forgave", "forgiven"),
    "freeze": ("froze", "frozen"), "get": ("got", "gotten"), "give": ("gave", "given"),
    "go": ("went", "gone"), "grow": ("grew", "grown"), "hang": ("hung",), "have": ("had",),
    "hear": ("heard",), "hide": ("hid", "hidden"), "hit": ("hit",), "hold": ("held",),
    "hurt": ("hurt",), "keep": ("kept",), "know": ("knew", "known"), "lay": ("laid",),
    "lead": ("led",), "learn": ("learnt",), "leave": ("left",), "lend": ("lent",),
    "let": ("let",), "lie": ("lay", "lain"), "light": ("lit",), "lose": ("lost",),
    "make": ("made",), "mean": ("meant",), "meet": ("met",), "pay": ("paid",),
    "put": ("put",), "read": ("read",), "ride": ("rode", "ridden"), "ring": ("rang", "rung"),
    "rise": ("rose", "risen"), "run": ("ran",), "say": ("said",), "see": ("saw", "seen"),
    "seek": ("sought",), "sell": ("sold",), "send": ("sent",), "set": ("set",),
    "shake": ("shook", "shaken"), "shine": ("shone",), "shoot": ("shot",), "show": ("shown",),
    "shut": ("shut",), "sing": ("sang", "sung"), "sink": ("sank", "sunk"), "sit": ("sat",),
    "sleep": ("slept",), "slide": ("slid",), "speak": ("spoke", "spoken"), "spend": ("spent",),
    "split": ("split",), "spread": ("spread",), "stand": ("stood",), "steal": ("stole", "stolen"),
    "stick": ("stuck",), "strike": ("struck",), "swear": ("swore", "sworn"), "sweep": ("swept",),
    "swim": ("swam", "swum"), "swing": ("swung",), "take": ("took", "taken"),
    "teach": ("taught",), "tear": ("tore", "torn"), "tell": ("told",), "think": ("thought",),
    "throw": ("threw", "thrown"), "understand": ("understood",), "wake": ("woke", "woken"),
    "wear": ("wore", "worn"), "win": ("won",), "write": ("wrote", "written"),
}


def _inflections(word: str) -> list[str]:
    key = word.lower()
    if key in _INFLECT_CACHE:
        return _INFLECT_CACHE[key]
    forms = {word, key, word.capitalize()}
    low = key
    forms.update([low + "s", low + "es", low + "ed", low + "d", low + "ing", low + "er", low + "est"])
    forms.update([word + "s", word + "es", word + "ed", word + "ing"])
    if len(low) > 2 and low.endswith("y"):
        stem = low[:-1]
        forms.update([stem + "ies", stem + "ied", stem + "ier", stem + "iest"])
    if len(low) > 3 and not low.endswith(("e", "y", "s", "x", "w")):
        forms.update([low + low[-1] + "ed", low + low[-1] + "ing", low + low[-1] + "er"])
    # 三字母 CVC：run → running / sit → sitting / put → putting
    if (len(low) == 3 and low[0] not in "aeiou" and low[1] in "aeiou"
            and low[2] not in "aeiouywx"):
        forms.update([low + low[-1] + "ed", low + low[-1] + "ing"])
    if low.endswith("e") and len(low) > 2:
        forms.update([low[:-1] + "ing", low[:-1] + "ed"])
    for irregular in _IRREGULAR.get(low, ()):     # shot / went / took …
        forms.add(irregular)
        forms.add(irregular.capitalize())
    out = sorted({f for f in forms if f}, key=len, reverse=True)
    _INFLECT_CACHE[key] = out
    return out


def _headword_pattern(headword: str, is_phrase: bool) -> re.Pattern | None:
    head = (headword or "").strip()
    if not head:
        return None
    if is_phrase:
        # 词组里每个词都要带屈折（shot up / shoots up / shooting up），
        # 否则短语动词的真实例句几乎全被判成「不含主体词」丢掉。
        words = [w for w in re.split(r"\s+", head) if w]
        parts = []
        for w in words:
            alts = "|".join(re.escape(f) for f in _inflections(w))
            parts.append("(?:" + alts + ")")
        body = r"[\s\-]+".join(parts)
        return re.compile(_BOUND_L + body + _BOUND_R, re.IGNORECASE)
    alts = "|".join(re.escape(f) for f in _inflections(head))
    return re.compile(_BOUND_L + "(" + alts + ")" + _BOUND_R, re.IGNORECASE)


def contains_headword(text: str, headword: str, is_phrase: bool = False) -> bool:
    """文本里是否真的出现了主体词（含屈折变形）—— 用来挡掉编造的例句。"""
    pattern = _headword_pattern(headword, is_phrase)
    if pattern is None:
        return False
    return bool(pattern.search("" if text is None else str(text)))


def _manual_spans(text: str, terms: Any, fold: bool) -> list[tuple[int, int]]:
    """用户手标的下划线：按文本片段在句子里找位置（不存字符偏移）。"""
    spans: list[tuple[int, int]] = []
    hay = text.lower() if fold else text
    for term in (terms or []):
        t = str(term or "")
        if not t:
            continue
        needle = t.lower() if fold else t
        start = 0
        while True:
            i = hay.find(needle, start)
            if i < 0:
                break
            spans.append((i, i + len(t)))
            start = i + len(t)
    return spans


def _merge_spans(base: list[tuple[int, int]], extra: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """自动高亮优先：与之重叠的手标区间直接丢弃，避免嵌套出双份下划线。"""
    out = sorted(base)
    for s, e in sorted(extra):
        if s >= e or any(s < be and e > bs for bs, be in out):
            continue
        out.append((s, e))
    return sorted(out)


def _wrap_spans(text: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return esc(text)
    out, last = [], 0
    for s, e in spans:
        if s < last or e <= s:
            continue
        out.append(esc(text[last:s]))
        out.append(f'<span class="hl" style="{S_HL}">{esc(text[s:e])}</span>')
        last = e
    out.append(esc(text[last:]))
    return "".join(out)


def highlight_en(text: str, headword: str, is_phrase: bool,
                 marks: Any = None) -> str:
    """把英文文本里出现的主体词/词组包上下划线样式（先转义再包裹，安全）。

    marks 是用户用 Ctrl+U 手标的片段，与主体词的高亮合并渲染。
    """
    raw = "" if text is None else str(text)
    if not raw:
        return ""
    head = (headword or "").strip()
    spans: list[tuple[int, int]] = []
    if head:
        pattern = _headword_pattern(head, is_phrase)
        if pattern is not None:
            spans = [(m.start(), m.end()) for m in pattern.finditer(raw)]
    spans = _merge_spans(spans, _manual_spans(raw, marks, fold=True))
    return _wrap_spans(raw, spans)


def _meaning_terms(meanings: list[str]) -> list[str]:
    terms: set[str] = set()
    for m in meanings:
        for piece in re.split(r"[；;，,、/／|（）()\[\]【】\s]+", m or ""):
            p = piece.strip(" 的·.-—")
            if not p:
                continue
            if re.fullmatch(rf"[{_LATIN}'’\-\s]+", p):
                continue
            terms.add(p)
    return sorted(terms, key=len, reverse=True)


def highlight_zh(text: str, meanings: list[str], marks: Any = None) -> str:
    """把中文翻译里对应的释义词包上下划线样式（marks 为手标片段）。"""
    raw = "" if text is None else str(text)
    if not raw:
        return ""
    terms = _meaning_terms(meanings)
    spans: list[tuple[int, int]] = []
    if terms:
        pattern = re.compile("|".join(re.escape(t) for t in terms))
        spans = [(m.start(), m.end()) for m in pattern.finditer(raw)]
    spans = _merge_spans(spans, _manual_spans(raw, marks, fold=False))
    return _wrap_spans(raw, spans)


# ------------------------------------------------------------------ 片段
def _meta_item(label: str, value: str, mono: bool = False) -> str:
    if not value:
        return ""
    vstyle = f' style="{S_META_PHON}"' if mono else ""
    return (f'<span style="{S_META_ITEM}">'
            f'<span style="{S_META_LABEL}">{esc(label)}</span>'
            f'<span{vstyle}>{esc(value)}</span></span>')


def front_parts(data: dict[str, Any]) -> dict[str, Any]:
    """把卡片正面拆成结构化片段（供前端渲染可编辑正面）。

    正面只有一个主体词，但它是整张卡的主键 —— 手动制卡和卡片编辑都要能直接改它，
    所以这里把 head 也交出去（带 field=headword），前端据此挂 contenteditable。
    结构必须与 render_pair() 的正面逐字符对应，见 tests/test_faithful.py。
    """
    t = data.get("type", "word")
    head = (data.get("headword") or "").strip()
    return {
        "shell": S_SHELL,
        "stage": S_FRONT_STAGE,
        "head": {
            "field": "headword",
            "style": S_HEAD_FRONT_SENT if t == "sentence" else S_HEAD_FRONT,
            "text": head,
        },
    }


def back_parts(data: dict[str, Any]) -> dict[str, Any]:
    """把卡片背面拆成结构化片段（供前端渲染可编辑背面）。

    片段里所有 style 字符串、以及例句/翻译的高亮 HTML 都由本模块产出；
    前端只负责把它们拼成 DOM 并挂上编辑控件，因此编辑界面 == 导出效果。
    """
    t = data.get("type", "word")
    head = (data.get("headword") or "").strip()

    if t == "sentence":
        trans = data.get("translation", "") or ""
        return {
            "kind": "sentence",
            "shell": S_SHELL,
            "hl_style": S_HL,
            "head": {"field": "headword", "style": S_HEAD_BACK_SENT, "text": head},
            "divider": None,
            "senses": [],
            "translation": {
                "field": "translation",
                "label_style": S_TRANS_LABEL,
                "label": "翻译",
                "style": S_TRANS,
                "html": esc(trans),
                "text": trans,
            },
            "flags": {"is_phrase": False},
        }

    is_phrase = t == "phrase"
    senses = []
    for sense in data.get("senses") or []:
        examples = []
        for ex in sense.get("examples") or []:
            marks = ex.get("hl") if isinstance(ex.get("hl"), dict) else {}
            examples.append({
                "style": S_EX,
                "en": {"style": S_EX_EN,
                       "html": highlight_en(ex.get("en", ""), head, is_phrase, marks.get("en")),
                       "text": ex.get("en", "") or ""},
                "zh": {"style": S_EX_ZH,
                       "html": highlight_zh(ex.get("zh", ""), [sense.get("meaning", "")],
                                            marks.get("zh")),
                       "text": ex.get("zh", "") or ""},
            })
        senses.append({
            "style": S_SENSE,
            "head_row": S_SENSE_HEAD,
            "meaning": {"field": "meaning", "style": S_MEANING,
                        "text": sense.get("meaning", "") or ""},
            "pos": {"field": "pos", "style": S_POS, "text": sense.get("pos", "") or ""},
            "meta": {
                "style": S_META,
                "item_style": S_META_ITEM,
                "label_style": S_META_LABEL,
                "phon_style": S_META_PHON,
                "items": [] if is_phrase else [
                    {"field": "phonetic", "label": "音标", "mono": True,
                     "text": sense.get("phonetic", "") or ""},
                    {"field": "plural", "label": "复数", "mono": False,
                     "text": sense.get("plural", "") or ""},
                ],
            },
            "examples": examples,
        })

    return {
        "kind": t,
        "shell": S_SHELL,
        "hl_style": S_HL,
        "head": {"field": "headword", "style": S_HEAD_BACK, "text": head},
        "divider": {"style": S_DIVIDER},
        "senses": senses,
        "translation": None,
        "flags": {"is_phrase": is_phrase},
    }


def _sense_html(sense: dict[str, Any], parts_sense: dict[str, Any]) -> str:
    head_row = [f'<span style="{S_MEANING}">{esc(sense.get("meaning", ""))}</span>']
    if sense.get("pos"):
        head_row.append(f'<span style="{S_POS}">{esc(sense["pos"])}</span>')
    meta = ""
    if parts_sense["meta"]["items"]:
        items = "".join([
            _meta_item("音标", sense.get("phonetic", ""), mono=True),
            _meta_item("复数", sense.get("plural", "")),
        ])
        if items:
            meta = f'<div style="{S_META}">{items}</div>'
    ex_html = ""
    for ex in parts_sense["examples"]:
        inner = f'<div style="{S_EX_EN}">{ex["en"]["html"]}</div>'
        if ex["zh"]["text"]:
            inner += f'<div style="{S_EX_ZH}">{ex["zh"]["html"]}</div>'
        ex_html += f'<div style="{S_EX}">{inner}</div>'
    return (f'<div style="{S_SENSE}"><div style="{S_SENSE_HEAD}">{"".join(head_row)}</div>'
            f'{meta}{ex_html}</div>')


def render_pair(data: dict[str, Any]) -> dict[str, str]:
    """返回 {"front": html, "back": html}（均为单行自包含 HTML 片段）。"""
    t = data.get("type", "word")
    head = (data.get("headword") or "").strip()

    # ---------------- 正面 ----------------
    if t == "sentence":
        front = (f'<div style="{S_SHELL}"><div style="{S_FRONT_STAGE}">'
                 f'<div style="{S_HEAD_FRONT_SENT}">{esc(head)}</div></div></div>')
        back_inner = (
            f'<div style="{S_HEAD_BACK_SENT}">{esc(head)}</div>'
            f'<div style="{S_TRANS}"><span style="{S_TRANS_LABEL}">翻译</span>'
            f'{esc(data.get("translation", ""))}</div>'
        )
        back = f'<div style="{S_SHELL}">{back_inner}</div>'
        return {"front": front, "back": back}

    front = (f'<div style="{S_SHELL}"><div style="{S_FRONT_STAGE}">'
             f'<div style="{S_HEAD_FRONT}">{esc(head)}</div></div></div>')

    # 背面严格按「主体词居中放大 → 每个解释及其词性/音标/单复数/例句/例句翻译」排列，
    # 不渲染任何标准化数据以外的元素（类别、标签等）。
    parts = back_parts(data)
    inner = [f'<div style="{S_HEAD_BACK}">{esc(head)}</div>',
             f'<div style="{S_DIVIDER}"></div>']
    for sense, sp in zip(data.get("senses") or [], parts["senses"]):
        inner.append(_sense_html(sense, sp))
    back = f'<div style="{S_SHELL}">{"".join(inner)}</div>'
    return {"front": front, "back": back}


_DOC_TPL = (
    "<!doctype html><html><head><meta charset=\"utf-8\">"
    "<style>html,body{margin:0;padding:0;background:#ffffff;}"
    "body{padding:0;box-sizing:border-box;-webkit-font-smoothing:antialiased;font-size:17px;display:flex;flex-direction:column;justify-content:center;min-height:100vh;overflow:hidden;}"
    "*{box-sizing:border-box;}</style></head><body><!--CARD--></body></html>"
)


def preview_docs(data: dict[str, Any]) -> dict[str, str]:
    pair = render_pair(data)
    return {"front": _DOC_TPL.replace("<!--CARD-->", pair["front"]),
            "back": _DOC_TPL.replace("<!--CARD-->", pair["back"])}
