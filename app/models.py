"""三种标准化数据结构：规范化、校验、命名。

结构（后端唯一真源，前端与 CSV 导出都只消费这里产出的 JSON）：

word: {
  "type": "word",
  "headword": "apple",
  "senses": [
    {"pos": "n.", "meaning": "苹果", "phonetic": "/ˈæpl/", "plural": "apples",
     "examples": [{"en": "I ate an apple.", "zh": "我吃了一个苹果。"}]}
  ]
}
phrase:  { "type": "phrase", "headword": "take off",
           "senses": [{"pos": "phr. v.", "meaning": "起飞", "examples": [{"en": "...", "zh": "..."}]}] }
sentence:{ "type": "sentence", "headword": "The early bird catches the worm.",
           "translation": "早起的鸟儿有虫吃。" }
"""
from __future__ import annotations

import re
from typing import Any

CARD_TYPES = ("word", "phrase", "sentence")
TYPE_LABEL = {"word": "单词", "phrase": "词组", "sentence": "好句"}
REQUIRED_MSG = {
    "word": "请录入主体单词",
    "phrase": "请录入主体词组",
    "sentence": "请录入主体好句",
}

MAX_SENSES = 30
MAX_EXAMPLES = 3
# 单次录入的字符上限：超过就不再原样拼进提示词（实测 26k 字符会把上下文撑爆、
# 也让「一次只能一张卡」的判定变得不可控）。超出部分直接忽略并提示用户。
MAX_RAW_CHARS = 2000


def _s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "；".join(_s(x) for x in v if _s(x))
    return str(v).strip()


def _pick(d: dict, *keys: str) -> str:
    for k in keys:
        if k in d and _s(d[k]):
            return _s(d[k])
    return ""


def _as_list(v: Any) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


_HL_FIELDS = ("en", "zh")
MAX_MARKS = 20


def _normalize_marks(raw: Any) -> dict[str, list[str]]:
    """用户手标的下划线（Ctrl+U）按「文本片段」存，而不是字符偏移。

    好处：改字、换模型、重渲染都不会把标注指到错误的字符上 —— 片段还在就还标，
    片段没了就自然失效，不需要任何偏移校正。
    """
    box = raw if isinstance(raw, dict) else {}
    out: dict[str, list[str]] = {}
    for key in _HL_FIELDS:
        values = box.get(key)
        terms: list[str] = []
        for item in (values if isinstance(values, list) else []):
            t = _s(item).strip()
            if not t or len(t) > 120 or t in terms:
                continue
            terms.append(t)
            if len(terms) >= MAX_MARKS:
                break
        if terms:
            out[key] = terms
    return out


def normalize_example(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        return {"en": raw.strip(), "zh": ""}
    if isinstance(raw, dict):
        en = _pick(raw, "en", "sentence", "example", "text", "english", "src", "front")
        zh = _pick(raw, "zh", "translation", "translate", "meaning", "chinese", "back", "cn")
        out = {"en": en, "zh": zh}
        marks = _normalize_marks(raw.get("hl"))
        if marks:
            out["hl"] = marks
        return out
    return {"en": "", "zh": ""}


def normalize_sense(raw: Any, *, keep_empty: bool = False) -> dict[str, Any]:
    if isinstance(raw, str):
        return {"pos": "", "meaning": raw.strip(), "phonetic": "", "plural": "", "examples": []}
    if not isinstance(raw, dict):
        return {"pos": "", "meaning": "", "phonetic": "", "plural": "", "examples": []}
    examples = [normalize_example(x) for x in _as_list(raw.get("examples") or raw.get("example"))]
    if not keep_empty:
        examples = [e for e in examples if e["en"] or e["zh"]]
    examples = examples[:(100 if keep_empty else MAX_EXAMPLES)]
    return {
        "pos": _pick(raw, "pos", "part_of_speech", "partOfSpeech", "词性"),
        "meaning": _pick(raw, "meaning", "definition", "def", "explanation", "解释", "释义"),
        "phonetic": _pick(raw, "phonetic", "ipa", "pronunciation", "音标"),
        "plural": _pick(raw, "plural", "plural_form", "复数", "单复数"),
        "examples": examples,
    }


def normalize(type_: str, raw: Any, *, keep_empty: bool = False) -> dict[str, Any]:
    """把（可能不规范的）AI 输出/历史数据收敛成标准结构。永不抛异常。

    keep_empty=True 用于「渲染可编辑界面」：保留用户刚加、还没填字的空义项，
    否则一加就消失，没法编辑。入库/AI 输出仍然用默认的过滤行为。
    """
    raw = raw if isinstance(raw, dict) else {}

    if type_ == "sentence":
        head = _pick(raw, "headword", "sentence", "text", "body", "content", "主体好句", "好句")
        trans = _pick(raw, "translation", "zh", "translate", "meaning", "翻译", "释义")
        return {"type": "sentence", "headword": head, "translation": trans}

    head = _pick(raw, "headword", "word", "phrase", "term", "text", "entry", "主体单词", "主体词组")
    senses_raw = raw.get("senses") or raw.get("definitions") or raw.get("meanings")
    if not senses_raw and any(k in raw for k in ("meaning", "pos", "examples", "phonetic")):
        senses_raw = [raw]
    senses = []
    for s in _as_list(senses_raw)[:(100 if keep_empty else MAX_SENSES)]:
        ns = normalize_sense(s, keep_empty=keep_empty)
        if keep_empty or ns["meaning"] or ns["examples"] or ns["pos"]:
            senses.append(ns)

    if type_ == "phrase":
        for s in senses:
            s.pop("phonetic", None)
            s.pop("plural", None)
    else:
        for s in senses:
            s.setdefault("phonetic", "")
            s.setdefault("plural", "")

    return {"type": type_, "headword": head, "senses": senses}


def for_render(type_: str, raw: Any) -> dict[str, Any]:
    """渲染用视图：保留所有义项（含空义项），不改调用方数据。"""
    return normalize(type_, raw, keep_empty=True)


def validate(type_: str, data: dict[str, Any]) -> tuple[bool, str]:
    """必填项校验。返回 (ok, 提示语)。

    「有内容」的判据只看**解释是否非空**：词性 / 音标 / 单复数 / 例句都是附属项，
    按 A/B/C 规则本来就允许为空，拿它们充数会让「只有 n.、没有释义」的残片过关。
    好句（sentence）没有副键，判据是中文翻译是否给出。
    """
    if type_ not in CARD_TYPES:
        return False, "卡片类别不合法"
    head = _s(data.get("headword"))
    if not head:
        return False, REQUIRED_MSG[type_]
    if type_ == "sentence":
        if not _s(data.get("translation")):
            return False, "AI 未能给出这句话的中文翻译，请补充说明后重试"
        return True, ""
    senses = data.get("senses") or []
    head_n = _n(head)
    # 「解释」不能是把主体词抄了一遍（模型有时会把用户录入的 headword 填进 meaning，
    # 那不是内容，只是回声）
    if not any(_s(s.get("meaning")) and _n(s.get("meaning")) != head_n for s in senses):
        # 这条只给「保存到卡片库」用（AI 取不到释义时由 server 另给文案）：
        # 手动制卡和卡片编辑都是从零写，提示要直说该补什么
        return False, "请至少填写一条解释（释义）；只写词性、音标或例句不算一条解释"
    return True, ""


def finalize(type_: str, raw: Any) -> dict[str, Any]:
    data = normalize(type_, raw)
    # 清理空释义（无解释且无例句的 sense 视为噪声）
    if type_ != "sentence":
        data["senses"] = [
            s for s in data["senses"]
            if _s(s.get("meaning")) or s.get("examples")
        ]
        if type_ == "word":
            for s in data["senses"]:
                s.setdefault("phonetic", "")
                s.setdefault("plural", "")
    return data


def card_name(data: dict[str, Any]) -> str:
    name = _s(data.get("headword"))
    return re.sub(r"\s+", " ", name)[:120]


def summary(data: dict[str, Any]) -> str:
    """卡片库里显示的一句话摘要（释义首项）。"""
    t = data.get("type")
    if t == "sentence":
        return _s(data.get("translation"))[:120]
    senses = data.get("senses") or []
    parts = []
    for s in senses[:2]:
        m = _s(s.get("meaning"))
        if m:
            parts.append(m)
    return "；".join(parts)[:120]


def structure_guard(instruction: str) -> str | None:
    """本地拦截"想改结构/样式/排序"的微调指令，返回提示语（None 表示放行）。"""
    text = (instruction or "").strip().lower()
    if not text:
        return None
    rules = [
        ("样式", ["样式", "字体", "字号", "颜色", "配色", "背景色", "加粗", "斜体", "居中", "排版", "css", "模板", "style"]),
        ("结构", ["数据结构", "字段", "增加一列", "加一列", "加个字段", "新增字段", "删除字段", "schema", "结构"]),
        ("排序", ["排序", "顺序", "排列", "order", "位置调换"]),
    ]
    for label, words in rules:
        if any(w in text for w in words):
            return (
                f"微调仅支持调整卡片内容本身，不支持修改卡片{label}（卡片结构、渲染样式与内容排列由标准模板统一控制）。"
                "你可以换个例句、增删某条解释、改写释义或音标。"
            )
    return None


# --------------------------------------------------------------------------
# 忠实与「不编造」守门（2026-12 第五轮需求）
#
# 规则：
#   A. 用户给的副键（+已给附属项）能被词典证实 → 允许补全缺失的附属项，查不到就留空；
#   B. 不能证实（或部分不正确）→ 一个附属项都不补，但用户写的东西原样保留；
#   C. 只给了副键、没有附属项且不能证实 → 同样一个都不补，只留副键。
#   · 用户已经给了副键时，不允许再新增副键（数量锁）。
#   判断由模型给出（_meta.senses[].verified / provided / origin），本模块**强制执行**，
#   不依赖模型自觉 —— 这样换模型、换提示词也不会悄悄退化。
# --------------------------------------------------------------------------
_MEANING_FIELDS = ("pos", "phonetic", "plural")


def _n(text: Any) -> str:
    """归一化：只保留小写字母、数字、汉字。用于"这段字是不是原文里的"。"""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(text or "").lower())


def _norm_with_map(text: str) -> tuple[str, list[int]]:
    norm, idx = [], []
    for i, ch in enumerate(text or ""):
        low = ch.lower()
        if re.match(r"[0-9a-z\u4e00-\u9fff]", low):
            norm.append(low)
            idx.append(i)
    return "".join(norm), idx


def _raw_span(raw: str, text: str, trail_punct: bool = False) -> str | None:
    """在原文里找到与 text 对应的片段，并保留原文的大小写与标点。

    trail_punct=True 时把紧跟其后的句末标点一并带上（好句主体词需要）。
    """
    target = _n(text)
    if not target:
        return None
    norm, idx = _norm_with_map(raw)
    pos = norm.find(target)
    if pos < 0:
        return None
    start = idx[pos]
    end = idx[pos + len(target) - 1] + 1
    chunk = raw[start:end]
    if trail_punct:
        # 句末标点 + 收尾的引号/括号/右引号一起带上：
        # "…p.m." / “Are you ready?” / (It rained all day.) 都是常见录入形态
        m = re.match(r"[\s]*[.!?。！？…]+[\s]*[\"'”’）)\]]*", raw[end:])
        if m:
            chunk += m.group(0).rstrip()
            end += len(m.group(0).rstrip())
        # 开头的左引号 / 左括号也属于原句
        lead = re.search(r"[\"'“‘（(\[]+$", raw[:start])
        if lead:
            chunk = lead.group(0) + chunk
    return (chunk or "").strip() or None


def _fidelity(text: Any, raw: str) -> str:
    """保证「用户写的那段话」按原文出现；被模型改写过时用原文片段覆盖。"""
    value = _s(text)
    if not value or not raw:
        return value
    if _n(value) and _n(value) in _n(raw):
        return value            # 用户原文里就是这几个字，原样用（不动标点）
    import difflib

    sm = difflib.SequenceMatcher(None, value, raw, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size > 0]
    if not blocks:
        return value
    start, end = blocks[0].b, blocks[-1].b + blocks[-1].size
    cand = (raw[start:end] or "").strip()
    if not cand:
        return value
    if difflib.SequenceMatcher(None, _n(value), _n(cand)).ratio() >= 0.8:
        return cand
    return value


_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")
# 同一行里分隔多条录入的符号：分号 / 逗号 / 斜杠 / 竖线 / 顿号。
# 只用来「切段」再各自判形态，所以宁可多切：切错了最多是漏判，不会误拦。
_INLINE_SPLIT = re.compile(r"[;；,，/／|｜、]")


def heuristic_multi(raw: str, type_: str) -> list[str]:
    """本地粗判「输入里有几个主体」，只用于明显情形，宁可漏判不误判。

    - 好句：按句末标点切分后，出现 2 个以上「>=3 个英文词」的句子；
    - 单词/词组：出现 2 段以上「英文开头 + 同段有中文」的内容，且首个英文词互不相同。
      换行、分号、逗号、斜杠、竖线、顿号都算分段 ——
      以前只按换行切，`apple 苹果; banana 香蕉` 这种同一行写两条会漏判，
      结果模型只回第一条，第二条无声消失。
    """
    text = (raw or "").strip()
    if not text:
        return []
    if type_ == "sentence":
        parts = [p.strip() for p in _SENT_SPLIT.split(text) if p.strip()]
        heads = [p for p in parts if len(re.findall(r"[A-Za-z][A-Za-z'\-]*", p)) >= 3]
        return heads if len(heads) >= 2 else []

    heads: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for seg in _INLINE_SPLIT.split(line):
            m = re.match(r"([A-Za-z][A-Za-z\-']*(?:\s+[A-Za-z][A-Za-z\-']*){0,3})\s+(\S.*)$",
                         seg.strip())
            if not m:
                continue
            if not re.search(r"[\u4e00-\u9fff]", m.group(2)):
                continue
            head = m.group(1).strip()
            if head.lower() not in [h.lower() for h in heads]:
                heads.append(head)
    return heads if len(heads) >= 2 else []


def guard_draft(type_: str, data: dict[str, Any], meta: Any, raw: str) -> dict[str, Any]:
    """按 A/B/C 规则清洗 AI 草稿。返回 {data, notes, multi}。

    只在模型给出了 `_meta.senses` 时才做清理：拿不到元信息就退回旧行为，
    总比把整张卡清空安全。
    """
    notes: list[str] = []
    meta = meta if isinstance(meta, dict) else {}
    meta_senses = meta.get("senses") if isinstance(meta.get("senses"), list) else []
    multi = [str(x).strip() for x in (meta.get("multi_headword") or []) if str(x).strip()]
    # 调用方（ai.draft_with_meta）可以在 _meta._notes 里塞「与内容无关但要告诉你」的提示，
    # 比如义项过多被截断。这些只进界面提示，不进卡片。
    notes.extend(str(x).strip() for x in (meta.get("_notes") or []) if str(x).strip())

    head = _s(data.get("headword"))
    if type_ == "sentence":
        # 好句以原文为准：模型截断或改写都拉回原文那一整句
        fixed = best_sentence(raw, head)
        if fixed and fixed != head:
            data["headword"] = fixed
        if any(isinstance(m, dict) and "translation" in (m.get("provided") or []) for m in meta_senses):
            data["translation"] = _fidelity(data.get("translation", ""), raw)
        return {"data": data, "notes": notes, "multi": multi}

    if not meta_senses:
        return {"data": data, "notes": notes, "multi": multi}

    senses = data.get("senses") or []
    user_n = meta.get("user_senses")
    try:
        user_n = int(user_n) if user_n is not None else None
    except (TypeError, ValueError):
        user_n = None
    if user_n is None:
        user_n = sum(1 for m in meta_senses if isinstance(m, dict) and m.get("origin") == "user")
    user_n = max(0, min(int(user_n), len(senses)))

    kept: list[tuple[int, dict]] = []
    if user_n >= 1:
        dropped = 0
        for i, sense in enumerate(senses):
            if len(kept) >= user_n:
                dropped += 1
                continue
            m = meta_senses[i] if i < len(meta_senses) and isinstance(meta_senses[i], dict) else {}
            if m.get("origin") == "lookup":
                dropped += 1
                continue
            kept.append((i, sense))
        if dropped:
            notes.append(f"已按你录入的 {user_n} 条解释保留，AI 额外补的义项已省略")
        senses = [s for _, s in kept]
    else:
        kept = list(enumerate(senses))

    cleaned = []
    for (orig_i, sense) in kept:
        m = meta_senses[orig_i] if orig_i < len(meta_senses) and isinstance(meta_senses[orig_i], dict) else {}
        provided = [str(x) for x in (m.get("provided") or [])]
        if m.get("verified") is False:
            for field in _MEANING_FIELDS:
                if field not in provided:
                    sense[field] = ""
            if "examples" not in provided:
                sense["examples"] = []
            notes.append("有一条解释无法在词典中确认，已按原文保留，未补词性/音标/例句")
        elif "examples" not in provided and sense.get("examples"):
            # 模型补的例句必须真的含主体词，否则视为编造
            good = [ex for ex in sense["examples"]
                    if contains_headword(ex.get("en", ""), head, type_ == "phrase")]
            if len(good) != len(sense["examples"]):
                notes.append("有例句并未出现主体词，已丢弃")
            sense["examples"] = good
        if "meaning" in provided:
            sense["meaning"] = _fidelity(sense.get("meaning", ""), raw)
        cleaned.append(sense)
    data["senses"] = cleaned
    return {"data": data, "notes": notes, "multi": multi}


# ---------------------------------------------------------------- 词形
# 「一个词」的字符集：拉丁字母（含 é ï ñ ü 等扩展）、数字，以及内部的
# 撇号 / 连字符 / 点号。C++、C#、COVID-19、i18n、e.g.、résumé 都算一个词形。
# 这里是**唯一**的词形定义，span 提取、屈折、保真比较、匹配边界都用它。
_LATIN = "0-9A-Za-z\u00c0-\u024f\u1e00-\u1eff"
_WORD_PAT = rf"[{_LATIN}][{_LATIN}'\u2019.\-+#]*"
_WORD_RE = re.compile(_WORD_PAT)
_EN_RUN = re.compile(rf"{_WORD_PAT}(?:[ \t]+{_WORD_PAT})*")
_BOUND_L = rf"(?<![{_LATIN}])"
_BOUND_R = rf"(?![{_LATIN}])"

_VOWELS = set("aeiouyàáâãäåèéêëìíîïòóôõöùúûüýÿæœ")
# 键盘顺排片段：只收几乎不可能出现在真词里的。「erty」之类不要放进来 ——
# property / liberty / poverty 都会被误伤。
_KB_RUNS = ("asdf", "sdfg", "dfgh", "fghj", "ghjk", "qwer", "zxcv", "xcvb", "cvbn", "vbnm", "hjkl")


def headword_candidate(raw: str, type_: str) -> str:
    """从原始录入里取「最可能是主体」的那一段，只供本地形态粗判使用。"""
    text = (raw or "").strip()
    if not text or type_ == "sentence":
        return ""
    m = _WORD_RE.search(text)
    return m.group(0) if m else ""


def looks_like_gibberish(text: Any, type_: str = "word") -> bool:
    """本地粗判「这串字母不像英文单词」：省一次模型调用，并换一句更准的提示。

    宁可漏判、不可误判 —— 只要有一丝可能是真词就放行交给模型。所以只留三条硬特征：
      ① 完全没有元音（y 也算元音，rhythm / myths 不受影响）；
      ② 只有 1-2 种字母反复排列（aaaa / ababab）；
      ③ 含键盘顺排片段（asdf / qwer / zxcv 这类）。
    """
    if type_ == "sentence":
        return False
    word = re.sub(rf"[^{_LATIN}'\-]", "", str(text or "").strip())
    letters = [c.lower() for c in word if c.isalpha()]
    if len(letters) < 4:
        return False
    if not (set(letters) & _VOWELS):
        return True
    if len(set(letters)) <= 2 and len(letters) >= 5:
        return True
    low = "".join(letters)
    return any(run in low for run in _KB_RUNS)


_POS_ABBR = {"n", "v", "vt", "vi", "adj", "adv", "prep", "conj", "pron", "num",
             "art", "int", "aux", "phr", "pl", "sing", "abbr"}
_LATIN_LETTER = re.compile(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]")


def has_latin(text: Any) -> bool:
    """输入里有没有拉丁字母 —— 纯数字 / 纯中文 / 纯符号就没必要调模型了。"""
    return bool(_LATIN_LETTER.search(str(text or "")))


# 行首的列表标记：`1.` `1、` `(1)` `（1）` `[1]` `-` `•` `·` `*`
# 全角括号与中文顿号都要覆盖 —— 从 Word / 微信里粘出来的清单基本都是全角。
# 半角句点后必须跟空白或字母，否则 `3.14` 这种小数会被当成编号剥掉。
_LIST_MARK = re.compile(
    r"(?m)^[ \t]*(?:"
    r"[-*•·–—]+[ \t]+"                              # 项目符号 / 短横
    r"|[（(\[【]?\s*\d{1,2}\s*[)）\]】]\s*"          # (1) （1） [1] 【1】
    r"|\d{1,2}\s*(?:[.．](?=\s|[A-Za-z])|[、。])[ \t]*"  # 1.  1．  1、  1。
    r")"
)


def headword_span(raw: str, type_: str = "word") -> str:
    """从录入原文里抽出「主体那一段」，用于两件事：

    1. 判断用户是不是选错了类别（`duplicate sample` 在「单词」下应当提示改用「词组」）；
    2. 主键保真：卡片主体必须与用户写的这一段一致，模型不能自己截断或替换。

    做法：先剥掉行首的列表标记（`1.` `(1)` `-` `•` 等），再取第一段连续英文词，
    去掉末尾的词性缩写（`apple n. 苹果` → `apple`）。
    不剥标记的话，粘贴带编号的清单会把 `1. apple` 当成「两个词」，第一条就翻车。
    好句（sentence）不适用 —— 好句的原文回填由 `best_sentence` / `_raw_span` 负责。
    """
    text = _LIST_MARK.sub("", (raw or "").strip())
    if not text:
        return ""
    m = _EN_RUN.search(text)
    if not m:
        return ""
    words = m.group(0).split()
    while len(words) > 1 and words[-1].lower().strip(".") in _POS_ABBR:
        words.pop()
    return " ".join(words)


def headword_words(raw: str, type_: str = "word") -> list[str]:
    return headword_span(raw, type_).split()


_EDGE_PUNCT = ".,;:!?。，、；：！？()（）[]【】{}<>\"“”'‘’"


def hw_norm(text: Any) -> str:
    """主键归一化：只抹掉「大小写 / 多空格 / 连字符」，其余符号（+ # 重音 数字）保留。

    不能像 `_n()` 那样把符号全去掉 —— 否则 `C++` 会和 `C` 判成同一个词。
    """
    s = _s(text).strip().strip(_EDGE_PUNCT).strip()
    s = re.sub(r"\s+", " ", s).replace("-", " ")
    return s.lower()


def same_headword(a: Any, b: Any) -> bool:
    """两段文字是不是同一个主体（忽略大小写、空格、连字符，允许首尾标点差异）。"""
    x, y = hw_norm(a), hw_norm(b)
    return bool(x) and x == y


def clip(text: Any, limit: int = 30) -> str:
    """把用户输入塞进报错文案前的统一截断：500 个词的输入不该把弹窗撑满。"""
    s = re.sub(r"\s+", " ", _s(text)).strip()
    return s if len(s) <= limit else s[:limit].rstrip() + "…"


_SENT_END = re.compile(r"(?:[。！？…]+|[!?]+|\.+(?=\s|$|[\"'”’)\]）]))[\"'”’)\]）]*")


def _sentence_chunks(text: str) -> list[str]:
    """按句末标点把原文切成候选句（保留句末标点与收尾引号）。

    句点必须后接空白 / 引号 / 结尾才算断句，否则 `p.m.`、`e.g.`、`3.14` 会被切断。
    """
    chunks, last = [], 0
    for m in _SENT_END.finditer(text):
        chunks.append(text[last:m.end()])
        last = m.end()
    if last < len(text):
        chunks.append(text[last:])
    return [c.strip() for c in chunks if c.strip()]


def best_sentence(raw: str, hint: str = "") -> str:
    """从原文里取出「那一整句」，用于好句卡的主体保真。

    以前好句靠 `_raw_span` 回填：模型给半句（原文里找得到）就不换、给改写的整句
    （找不到）也不换，两种都直接出卡 —— 卡上背的就不是用户写的那句话了。
    这里改成「以原文为准」：模型说的就是整段原文时原样返回，否则切出候选句、
    挑与模型结果最像的那一整句。
    """
    text = _LIST_MARK.sub("", _s(raw)).strip()
    if not text or not has_latin(text):
        return ""
    hint_n = _n(hint)
    if hint_n and hint_n == _n(text):
        return text                      # 模型给的就是原文，一个字符都不用动
    chunks = [c for c in _sentence_chunks(text) if has_latin(c)]
    if not chunks:
        return ""
    if len(chunks) == 1 or not hint_n:
        return chunks[0]
    import difflib

    best, score = chunks[0], -1.0
    for c in chunks:
        ratio = difflib.SequenceMatcher(None, _n(c), hint_n).ratio()
        if ratio > score:
            best, score = c, ratio
    return best


def meaning_is_echo(data: dict[str, Any], head: str) -> bool:
    """释义是不是把主体原样抄了一遍（模型偶尔会这么「凑」一条解释）。

    是的话，报「没取到释义」会让用户以为是查询失败，得直说模型在抄。
    """
    head_n = _n(head)
    if not head_n:
        return False
    senses = data.get("senses") or []
    seen = False
    for s in senses:
        m = _s(s.get("meaning"))
        if not m:
            continue
        seen = True
        if _n(m) != head_n:
            return False
    return seen


def headword_verdict(meta: Any) -> dict[str, Any]:
    """读出模型对**主键本身**的判定（0.0.6 起）。

    这一层回答的是「这个词形有没有意义」，与「解释写了什么」完全无关：
      exists    —— 这个词形本身是否被词典收录为词条（apples 不算，apple 算）
      explained —— 能不能为**输入的这个词形本身**给出释义（靠映射到 lemma 才有义 = false）
      lemma     —— 规范词形；只有「这个词形不是词、只能猜你想写哪个词」时才与 headword 不同
    模型没给这一段时返回 None，交回给内容判据兜底（不误拦老模型）。
    """
    meta = meta if isinstance(meta, dict) else {}
    hw = meta.get("headword") if isinstance(meta.get("headword"), dict) else {}
    exists = hw.get("exists")
    explained = hw.get("explained")
    return {
        "exists": exists if isinstance(exists, bool) else None,
        "explained": explained if isinstance(explained, bool) else None,
        "lemma": _s(hw.get("lemma")),
        "reason": _s(hw.get("reason")),
    }


def lemma_matches(headword: Any, lemma: Any) -> bool:
    """headword 与 lemma 是否只是大小写 / 屈折变化的关系（是 → 说明这个词形本身立得住）。

    apples/apple、studies/study、running/run 都算匹配；
    acommodate/accommodate 不算 —— 那是「猜你想写哪个词」，不是同一个词。
    """
    h = _n(headword)
    l = _n(lemma)
    if not h or not l:
        return True                      # 没给依据，就不在这里否掉
    if h == l:
        return True
    for suffix in ("s", "es", "d", "ed", "ing", "er", "est", "ly"):
        if h == l + suffix:
            return True
    if h.endswith("ies") and l.endswith("y") and h[:-3] == l[:-1]:
        return True                      # studies / study
    if h.endswith("ing") and l.endswith("e") and h[:-3] == l[:-1]:
        return True                      # making / make
    if l and h in (l + l[-1] + "ing", l + l[-1] + "ed", l + l[-1] + "er", l + l[-1] + "est"):
        return True                      # running / run, stopped / stop
    return False


def meta_reason(meta: Any) -> str:
    """模型给出的一句话依据：只用于提示文案，不参与任何判定。"""
    meta = meta if isinstance(meta, dict) else {}
    for item in (meta.get("senses") or []):
        if isinstance(item, dict) and str(item.get("reason") or "").strip():
            return str(item["reason"]).strip()
    return ""


def contains_headword(text: Any, headword: str, is_phrase: bool = False) -> bool:
    """薄封装：避免 models 反向依赖 renderer。"""
    from . import renderer

    return renderer.contains_headword(str(text or ""), headword, is_phrase)
