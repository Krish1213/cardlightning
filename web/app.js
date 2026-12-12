/* =========================================================
   英语快卡 CardLightning · 前端逻辑（零依赖）
   ========================================================= */
(function () {
  "use strict";

  // 无障碍 / 自动化截图：?nomotion=1 时关闭全部动效
  if (new URLSearchParams(location.search).has("nomotion")) {
    document.body.classList.add("reduce-motion");
  }

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const TYPE_LABEL = { word: "单词", phrase: "词组", sentence: "好句" };
  const CARD_TYPES = ["word", "phrase", "sentence"];
  const REQUIRED = { word: "请录入主体单词", phrase: "请录入主体词组", sentence: "请录入主体好句" };
  const HEAD_PH = { word: "请输入单词", phrase: "请输入词组", sentence: "请输入好句" };
  // 底部输入框：卡片制作页一句话承担两件事，卡片编辑页只做微调
  const DOCK_PH = {
    create: "输入信息以制卡或进行卡片微调",
    edit: "如需微调，请在此输入微调意见",
  };
  // 与后端 models.MAX_RAW_CHARS 同值：超长先提示，不让它悄悄被截
  const MAX_RAW = 2000;

  const S = {
    page: "create",
    type: "word",
    draft: null,           // 当前页面正在编辑的那一张：{ payload, docs, parts, front_parts, name }
    // 两个页面各自的草稿 —— S.draft 只是「谁在前台」。
    // 卡片制作与卡片编辑共用同一张工作台，草稿分槽存，切页才不会把对方的卡顶掉。
    createDraft: null,
    editDraft: null,       // { id, type, draft, original, exported }
    dockText: { create: "", edit: "" },
    undo: [],              // [{payload}]
    history: [],
    rev: 0,
    imported: false,
    cards: [],
    stats: { total: 0, unexported: 0, by_type: {} },
    selected: new Set(),
    sort: { key: "created_at", dir: "desc" },
    settings: null,
    app: null,
    paths: {},
    limits: { senses: 30, examples: 3 },   // 由 /api/state 下发，界面按同一份数字拦
    busy: false,
    keyDirty: false,
    provider: "deepseek",
    changelog: null,
  };

  /* ------------------------------------------------------------ 基础工具 */
  async function api(path, body) {
    let res;
    try {
      res = await fetch(path, body === undefined ? {} : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      });
    } catch (err) {
      throw { message: "无法连接本地服务，请重启软件", code: "offline" };
    }
    let json = null;
    try { json = await res.json(); } catch (e) { /* ignore */ }
    if (!json) throw { message: "服务返回异常", code: "bad_response" };
    if (!json.ok) throw json.error || { message: "未知错误", code: "error" };
    return json.data;
  }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function icon(id, cls) {
    return `<svg class="ico ${cls || ""}"><use href="#i-${id}"/></svg>`;
  }

  function fmtTime(str) {
    if (!str) return "";
    const m = String(str).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/);
    if (!m) return str;
    return `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}`;
  }

  let toastSeq = 0;
  function toast(message, opts) {
    opts = opts || {};
    const stack = $("#toastStack");
    const el = document.createElement("div");
    el.className = "toast " + (opts.kind || "");
    el.dataset.id = String(++toastSeq);
    el.innerHTML =
      `<svg class="ico"><use href="#i-${opts.icon || (opts.kind === "bad" ? "info" : opts.kind === "ok" ? "check-circle" : "spark")}"/></svg>` +
      `<div class="toast-body">${opts.title ? `<b>${esc(opts.title)}</b>` : ""}<div>${esc(message)}</div></div>` +
      (opts.action ? `<button class="toast-act">${esc(opts.action.label)}</button>` : "");
    if (opts.action) {
      el.querySelector(".toast-act").addEventListener("click", () => {
        dismiss();
        opts.action.onClick();
      });
    }
    const dismiss = () => {
      if (!el.isConnected) return;
      el.classList.add("out");
      setTimeout(() => el.remove(), 320);
    };
    stack.appendChild(el);
    setTimeout(dismiss, opts.duration || 4200);
  }

  /* ------------------------------------------------------------ 弹窗 */
  let modalCloser = null;
  let modalOnClose = null;
  function modal(opts) {
    modalOnClose = opts.onClose || null;
    const root = $("#modalRoot");
    $("#modalTitle").textContent = opts.title || "提示";
    $("#modalBody").innerHTML = opts.body || "";
    const foot = $("#modalFoot");
    foot.innerHTML = "";
    const actions = opts.actions && opts.actions.length ? opts.actions : [{ label: "知道了", kind: "primary" }];
    actions.forEach((act) => {
      const b = document.createElement("button");
      b.className = "btn " + (act.kind === "primary" ? "btn-primary" : act.kind === "danger" ? "btn-ghost danger" : "btn-ghost");
      b.textContent = act.label;
      b.addEventListener("click", () => {
        closeModal();
        if (act.onClick) act.onClick();
      });
      foot.appendChild(b);
    });
    root.hidden = false;
    modalCloser = () => closeModal();
    const focusBtn = foot.querySelector(".btn-primary");
    if (focusBtn) setTimeout(() => focusBtn.focus(), 60);
  }
  function closeModal() {
    const root = $("#modalRoot");
    if (root.hidden) return;
    const box = root.querySelector(".modal");
    box.style.animation = "modalIn .22s var(--ease-soft) reverse both";
    setTimeout(() => {
      root.hidden = true;
      box.style.animation = "";
    }, 180);
    modalCloser = null;
    const fn = modalOnClose;
    modalOnClose = null;
    if (fn) { try { fn(); } catch (e) { /* ignore */ } }
  }
  $("#modalClose").addEventListener("click", closeModal);
  $("#modalRoot").addEventListener("click", (e) => {
    if (e.target.classList.contains("modal-backdrop")) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#modalRoot").hidden) closeModal();
  });

  /* ------------------------------------------------------------ 主题 */
  function resolveTheme(pref) {
    if (pref === "system") {
      return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    return pref === "dark" ? "dark" : "light";
  }
  function applyTheme(pref, accent, reduceMotion) {
    document.documentElement.dataset.theme = resolveTheme(pref || "light");
    document.documentElement.dataset.accent = accent || "violet";
    document.body.classList.toggle("reduce-motion", !!reduceMotion);
    $$("#themeCards .theme-card").forEach((c) => c.classList.toggle("active", c.dataset.theme === pref));
    $$("#accentRow .accent-dot").forEach((c) => c.classList.toggle("active", c.dataset.accent === (accent || "violet")));
  }
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (S.settings && S.settings.theme === "system") applyTheme("system", S.settings.accent);
  });

  /* ------------------------------------------------------------ 导航 */
  /**
   * 页面表：卡片制作（create）与卡片编辑（edit）共用同一张工作台 ——
   * 左正面、右背面、底部一个输入框 —— 所以两者都指向同一个 section，
   * 差别只在左上角控件、标题和右上角主按钮。手写与 AI 生成也因此共用同一套渲染。
   */
  const PAGE_META = {
    create: { view: "preview", nav: "create",
              title: "卡片<em>制作</em>",
              sub: "直接点卡面手写，或在下方输入信息让 AI 整理成标准卡片" },
    edit: { view: "preview", nav: "library",
            title: "卡片<em>编辑</em>", sub: "改完点右上角「保存修改」，写回卡片库里的这张卡" },
    library: { view: "library", nav: "library",
               title: "卡片<em>库</em>", sub: "筛选、管理并导出为 Anki 可直接导入的 CSV" },
    settings: { view: "settings", nav: "settings",
                title: "偏好<em>设置</em>", sub: "配置 AI 模型、界面主题与应用信息" },
  };

  /** 离开工作台前把当前这张卡存回自己的槽，回来时才不会被另一页顶掉 */
  function stashDraft() {
    if (S.page === "create" && S.draft) S.createDraft = S.draft;
    if (S.page === "edit" && S.editDraft && S.draft) S.editDraft.draft = S.draft;
    if (S.page === "create" || S.page === "edit") S.dockText[S.page] = refineInput.value;
  }

  /** 进入工作台时从槽里取回这张卡（单一入口，避免各处手动同步） */
  function takeDraft(page) {
    if (page === "create") return S.createDraft;
    if (page === "edit") return S.editDraft ? S.editDraft.draft : null;
    return null;
  }

  function go(page) {
    let meta = PAGE_META[page];
    if (!meta) return;
    if (page === "edit" && !S.editDraft) page = "library";
    meta = PAGE_META[page];

    stashDraft();
    S.page = page;
    S.draft = takeDraft(page);

    $("#pageTitle").innerHTML = meta.title;
    $("#pageSub").textContent = meta.sub;
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.page === meta.nav));
    $$(".view").forEach((v) => v.classList.remove("active"));
    const target = $("#view-" + meta.view);
    void target.offsetWidth;
    target.classList.add("active");
    $("#viewHost").scrollTop = 0;
    // 工作台锁死整页滚动，只让卡片内部滚，操作按钮不会被滚出视野
    const bench = meta.view === "preview";
    $("#viewHost").classList.toggle("is-locked", bench);

    if (bench) paintBench(page);
    if (page === "library") loadCards();
    if (page === "settings") fillSettings();
    if (bench) requestAnimationFrame(() => { renderPreview(); });
    // 进卡片制作页时手里没卡：开一张空白卡（部件由后端渲染，样式与导出同源）
    if (page === "create" && !S.draft) loadBlank(S.type, { silent: true });
  }

  /** 侧边栏「卡片制作」：手里有卡就接着改，没有就开一张空白卡 */
  function openCreate() {
    go("create");
  }

  $$(".nav-item").forEach((btn) => btn.addEventListener("click", () => {
    go(btn.dataset.page);
    if (history.replaceState) history.replaceState(null, "", "#" + btn.dataset.page);
  }));

  /* ------------------------------------------------------------ 卡片制作 / 卡片编辑 */
  const SEGS = $$(".seg").map((root) => ({
    root,
    thumb: root.querySelector(".seg-thumb"),
    btns: Array.from(root.querySelectorAll(".seg-btn")),
    scope: root.dataset.seg || "create",
  }));

  function layoutSeg() {
    SEGS.forEach(({ root, thumb, btns }) => {
      const btn = btns.find((b) => b.classList.contains("active")) || btns[0];
      if (!btn || !btn.offsetWidth) return;      // 隐藏时量不到宽度，跳过
      const pad = parseFloat(getComputedStyle(root).paddingLeft) || 0;
      thumb.style.width = btn.offsetWidth + "px";
      thumb.style.transform = `translateX(${btn.offsetLeft - pad}px)`;
    });
  }

  function markSegType(type) {
    SEGS.forEach(({ btns }) => btns.forEach((b) => b.classList.toggle("active", b.dataset.type === type)));
    layoutSeg();
  }

  function setType(type) {
    S.type = CARD_TYPES.includes(type) ? type : "word";
    markSegType(S.type);
  }

  SEGS.forEach(({ btns }) => {
    btns.forEach((b) => b.addEventListener("click", () => switchType(b.dataset.type)));
  });
  window.addEventListener("resize", () => { layoutSeg(); sizeDock(); fitFront(); });

  const LOAD_STEPS = [
    "识别已给出的字段…",
    "查询缺失的音标与释义…",
    "补齐例句与翻译…",
    "生成标准数据结构…",
    "渲染卡片预览…",
  ];
  let loadTimer = null;
  function setLoading(on) {
    S.busy = on;
    $("#loadVeil").hidden = !on;
    $("#btnRefine").disabled = on;
    $("#refineInput").disabled = on;
    const sub = $("#loadSub");
    if (on) {
      let i = 0;
      sub.textContent = LOAD_STEPS[0];
      clearInterval(loadTimer);
      loadTimer = setInterval(() => {
        i = (i + 1) % LOAD_STEPS.length;
        sub.textContent = LOAD_STEPS[i];
      }, 1500);
    } else {
      clearInterval(loadTimer);
      $("#btnRefine").disabled = false;
      $("#refineInput").disabled = false;
    }
  }

  /** 卡片还空着 → 提交就是「制卡」；卡上已经有内容 → 提交就是「微调」 */
  function isBlankCard() {
    const p = S.draft && S.draft.payload;
    if (!p) return true;
    if ((p.headword || "").trim() || (p.translation || "").trim()) return false;
    return !(p.senses || []).some((s) => (s.meaning || "").trim() || (s.pos || "").trim()
      || (s.phonetic || "").trim() || (s.plural || "").trim()
      || (s.examples || []).some((e) => (e.en || "").trim() || (e.zh || "").trim()));
  }

  function focusDock() { refineInput.focus(); }

  async function doDraft(opts) {
    if (S.busy) return;
    const allowMulti = !!(opts && opts.allowMulti);
    const allowLongWord = !!(opts && opts.allowLongWord);
    const raw = refineInput.value.trim();
    if (!raw) {
      modal({
        title: "还差一点内容",
        body: `<p class="quote bad">${REQUIRED[S.type]}</p>
               <p>在下方的输入框里写要制卡的${TYPE_LABEL[S.type]}，或者在卡片上直接手写。</p>`,
      });
      focusDock();
      return;
    }
    if (!hasModel()) {
      modal({
        title: "尚未配置 AI 模型",
        body: `<p>AI 制卡需要调用大模型。请先到「设置 → AI 模型」填写服务商与 API Key。</p>
               <p>不想配模型也能用：直接在卡面上手写；或者先打开一张<b>离线示例卡片</b>看看成品长什么样。</p>`,
        actions: [
          { label: "看离线示例", onClick: () => loadDemo(S.type) },
          { label: "去设置", kind: "primary", onClick: () => go("settings") },
        ],
      });
      return;
    }
    setLoading(true);
    try {
      const data = await api("/api/ai/draft", { type: S.type, raw, allow_multi: allowMulti,
                                                allow_long_word: allowLongWord });
      S.type = (data.payload && data.payload.type) || S.type;
      S.createDraft = data;
      S.draft = data;
      S.undo = [{ payload: structuredClone(data.payload) }];
      S.history = [];
      S.rev = 0;
      S.imported = false;
      resetEditState();
      markSegType(S.type);
      refineInput.value = "";
      S.dockText.create = "";
      sizeDock();
      if (S.page !== "create") go("create");
      else renderPreview();
      if (data.notes && data.notes.length) {
        toast(data.notes.join(" · "), { icon: "info", title: "已按你的原文保留" });
      }
    } catch (err) {
      if (err.code === "multiple_entries") {
        // 只列前 5 条：粘几十句进来时弹窗不该被列表撑爆
        const entries = err.entries || [];
        const shown = entries.slice(0, 5);
        const list = shown.map((x) => `<li>${esc(x)}</li>`).join("");
        const more = entries.length > shown.length
          ? `<p style="color:var(--muted);font-size:12px">等 ${entries.length} 条</p>` : "";
        modal({
          title: "一次只能生成一张卡片",
          body: `<p>输入里检测到 ${entries.length} 个主体：</p><ul>${list}</ul>${more}
                 <p>一张卡只能有一个主体（单词 / 词组 / 好句）。请把它们拆成多条，分别制卡。</p>
                 <p style="color:var(--muted);font-size:12px">如果确认这里其实只有一条内容（本地粗判误伤），
                 可以点「确认只有一条，继续」。</p>`,
          actions: [
            { label: "返回修改", kind: "primary", onClick: focusDock },
            { label: "确认只有一条，继续", onClick: () => doDraft({ allowMulti: true }) },
          ],
        });
      } else if (err.code === "missing_headword") {
        modal({ title: "缺少主体内容", body: `<p class="quote bad">${esc(err.message)}</p><p>AI 无法从输入中识别出主体${TYPE_LABEL[S.type]}。请把主体${TYPE_LABEL[S.type]}明确写进去。</p>` });
      } else if (err.code === "not_a_word") {
        modal({
          title: "看起来不是英文单词",
          body: `<p>${esc(err.message)}</p>
                 <p style="color:var(--muted);font-size:12px">这是本地拦截，没有消耗模型调用。</p>`,
          actions: [{ label: "返回修改", kind: "primary", onClick: focusDock }],
        });
      } else if (err.code === "unknown_headword") {
        // 主键层面判定：这个词形本身立不住（不是词 / 只是「猜你想写哪个词」）
        const sug = String(err.suggest || "").trim();
        const hint = String(err.hint || "").trim();
        const useSuggest = sug ? () => {
          const head = String(err.headword || "");
          const re = head ? new RegExp(head.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "i") : null;
          refineInput.value = re ? refineInput.value.replace(re, sug) : sug;
          S.dockText.create = refineInput.value;
          sizeDock();
          doDraft();
        } : null;
        modal({
          title: "没有查到这个词",
          body: `<p>${esc(err.message)}</p>`
            + (hint ? `<p class="quote">模型给出的依据：${esc(hint)}</p>` : "")
            + `<p style="color:var(--muted);font-size:12px">一张卡至少要有一个能解释的主体。如果是专有名词或自造词，把它的解释写进输入框再试即可。</p>`,
          actions: (useSuggest ? [{ label: `改用「${sug}」`, kind: "primary", onClick: useSuggest }] : [])
            .concat([{ label: "返回修改", kind: useSuggest ? "" : "primary", onClick: focusDock }]),
        });
      } else if (err.code === "wrong_type") {
        // 类别和输入形态不匹配：本地判出来的，零模型调用
        const next = ["sentence", "word"].includes(err.suggest_type) ? err.suggest_type : "phrase";
        modal({
          title: next === "sentence" ? "这更像一句话" : next === "word" ? "这更像一个单词" : "这更像一个词组",
          body: `<p>${esc(err.message)}</p>`
            + `<p style="color:var(--muted);font-size:12px">类别决定卡片的结构：单词卡只有一个主体单词，词组卡支持多个词。换对类别后结构才不会被截断。</p>`,
          actions: [
            { label: `改用「${TYPE_LABEL[next]}」类型`, kind: "primary", onClick: () => {
              setType(next); doDraft();
            } },
            // 专有名词（iPhone 15 / New York）确实可能只想当一个词条收，给个出口
            ...(err.allow_word ? [{ label: "仍按单词卡", onClick: () => doDraft({ allowLongWord: true }) }] : []),
            { label: "返回修改", onClick: focusDock },
          ],
        });
      } else if (err.code === "headword_changed") {
        modal({
          title: "卡片主体和输入不一致",
          body: `<p>${esc(err.message)}</p>
                 <p style="color:var(--muted);font-size:12px">为了避免你记的其实是另一个词，这种情况不会直接出卡。
                   可以点「返回修改」调整输入，或再点一次「提交」重试。</p>`,
          actions: [
            { label: "重试一次", kind: "primary", onClick: () => doDraft() },
            { label: "返回修改", onClick: focusDock },
          ],
        });
      } else if (err.code === "no_definition") {
        modal({
          title: "这次没取到释义",
          body: `<p>${esc(err.message)}</p>`,
          actions: [
            { label: "重试一次", kind: "primary", onClick: () => doDraft() },
            { label: "返回修改", onClick: focusDock },
          ],
        });
      } else {
        modal({
          title: "制卡失败",
          body: `<p class="quote bad">${esc(err.message)}</p><p>你可以在「设置 → AI 模型」里点「测试连接」排查，或切换到其他服务商后重试。</p>`,
          actions: [{ label: "去设置", kind: "primary", onClick: () => go("settings") }, { label: "关闭" }],
        });
      }
    } finally {
      setLoading(false);
    }
  }

  function resetEditState() {
    EDIT.open.clear();
    EDIT.snap = null;
    EDIT.dirty = false;
    clearTimeout(EDIT.timer);
    EDIT.drag = null;
    EDIT.suppressClick = false;
    document.body.classList.remove("is-card-drag");
  }

  /* ---------- 拖拽排序 ----------
     按下点落在卡片的「空白处」（不是可编辑文字、＋ 占位、× / ＋ 按钮）才能拖。
     · 义项卡（.sense-wrap）：在同一张卡片的义项之间上下移动
     · 例句卡（.ex-wrap）：只在本义项的例句区内部移动 —— 候选目标只取
       「同一个义项里直接的 .ex-wrap 兄弟」，所以从结构上就拖不出义项，
       也落不到解释 / 词性 / 音标那一行上。
     拖动过程中只挪 DOM（即时看到位置），松手才改 payload → 进撤销栈 → 重渲染。 */
  function dragZone(target) {
    if (!target || !target.closest || target.closest(".edit-field, button, .ghost-chip")) return null;
    const ex = target.closest(".ex-wrap");
    if (ex && backPaper.contains(ex)) return { kind: "example", wrap: ex };
    const sense = target.closest(".sense-wrap");
    if (sense && backPaper.contains(sense)) return { kind: "sense", wrap: sense };
    return null;
  }

  /** 与被拖卡片同组的其它卡片：义项 = 卡内全部义项；例句 = 同 义项下的例句 */
  function dragSiblings(d) {
    const sel = d.kind === "sense" ? ".sense-wrap" : ".ex-wrap";
    return Array.from(d.wrap.parentElement.querySelectorAll(":scope > " + sel))
      .filter((n) => n !== d.wrap);
  }

  function moveDrag(d, y) {
    // 拖到纸张上下边缘时自动滚动，长卡片也能拖着走
    const pr = backPaper.getBoundingClientRect();
    if (y > pr.bottom - 40) backPaper.scrollTop += 7;
    else if (y < pr.top + 40) backPaper.scrollTop -= 7;

    const list = dragSiblings(d);
    let ref = null;
    for (const n of list) {
      const r = n.getBoundingClientRect();
      if (y < r.top + r.height / 2) { ref = n; break; }
    }
    if (ref) {
      if (ref.previousElementSibling !== d.wrap) ref.parentElement.insertBefore(d.wrap, ref);
    } else {
      const last = list[list.length - 1];
      if (last && last.nextElementSibling !== d.wrap) last.after(d.wrap);
    }
  }

  function shiftIndex(i, from, to) {
    if (i === from) return to;
    if (from < to && i > from && i <= to) return i - 1;
    if (to < from && i >= to && i < from) return i + 1;
    return i;
  }

  /** EDIT.open 以 "义项:例句:字段" 为键，顺序变了要把键跟着挪 */
  function remapOpen(kind, si, from, to) {
    const next = new Set();
    EDIT.open.forEach((key) => {
      const parts = key.split(":");
      if (kind === "sense") parts[0] = String(shiftIndex(Number(parts[0]), from, to));
      else if (Number(parts[0]) === si && parts[1] !== "-") {
        parts[1] = String(shiftIndex(Number(parts[1]), from, to));
      }
      next.add(parts.join(":"));
    });
    EDIT.open = next;
  }

  function commitOrder(d) {
    const list = d.kind === "sense"
      ? Array.from(backPaper.querySelectorAll(".sense-wrap"))
      : Array.from(d.wrap.parentElement.querySelectorAll(":scope > .ex-wrap"));
    const to = list.indexOf(d.wrap);
    const from = Number(d.kind === "sense" ? d.wrap.dataset.si : d.wrap.dataset.ei);
    if (to < 0 || to === from) { renderBackPaper(); return; }

    if (d.kind === "sense") {
      S.draft.payload.senses.splice(to, 0, S.draft.payload.senses.splice(from, 1)[0]);
    } else {
      const sense = payloadSense(Number(d.wrap.dataset.si));
      if (!sense || !sense.examples) { renderBackPaper(); return; }
      sense.examples.splice(to, 0, sense.examples.splice(from, 1)[0]);
    }
    remapOpen(d.kind, Number(d.wrap.dataset.si), from, to);
    pushState();
    rerenderBack();
  }



  function endDrag(e, commit) {
    const d = EDIT.drag;
    if (!d || (e && e.pointerId !== d.id)) return;
    EDIT.drag = null;
    document.body.classList.remove("is-card-drag");
    if (!d.moved) {
      if (d.rerender) scheduleRerender();
      return;
    }
    d.wrap.classList.remove("is-dragging");
    try { backPaper.releasePointerCapture(d.id); } catch (err) { /* 已释放 */ }
    EDIT.suppressClick = true;
    setTimeout(() => { EDIT.suppressClick = false; }, 0);
    if (commit) commitOrder(d);
    else renderBackPaper();        // 被打断（窗口失焦等）：放回原位
  }


  function applyDraft(data, type) {
    S.type = type;
    S.createDraft = data;
    S.draft = data;
    S.undo = [{ payload: structuredClone(data.payload) }];
    S.history = [];
    S.rev = 0;
    S.imported = false;
    resetEditState();
    setType(type);
    if (S.page === "create") renderPreview();
    else go("create");
  }

  /* ---------- 卡片制作 / 卡片编辑：共用同一张工作台 ---------- */

  /** 一张什么都没写的卡：卡片制作从这里起步，卡片库里的卡编辑时也从它的结构出发 */
  function blankPayload(type) {
    const t = CARD_TYPES.includes(type) ? type : "word";
    if (t === "sentence") return { type: t, headword: "", translation: "" };
    const sense = { pos: "", meaning: "", examples: [] };
    if (t !== "phrase") { sense.phonetic = ""; sense.plural = ""; }
    return { type: t, headword: "", senses: [sense] };
  }

  /** 卡片制作：新建一张空白卡（渲染部件由后端出，保证与导出同源） */
  async function loadBlank(type, opts) {
    const t = CARD_TYPES.includes(type) ? type : "word";
    try {
      const data = await api("/api/render", { type: t, payload: blankPayload(t) });
      S.type = t;
      S.createDraft = data;
      S.draft = data;
      S.undo = [{ payload: structuredClone(data.payload) }];
      S.history = [];
      S.rev = 0;
      S.imported = false;
      resetEditState();
      markSegType(t);
      go("create");
      if (!(opts && opts.silent)) toast(`已新建一张空白${TYPE_LABEL[t]}卡，点卡面直接写`, { icon: "plus" });
    } catch (err) {
      toast(err.message, { kind: "bad", title: "新建卡片失败" });
    }
  }

  /** 卡片制作页左上角切类别：换成一张该类别的新空白卡（有内容时先问一句） */
  function switchType(type) {
    if (!CARD_TYPES.includes(type) || type === S.type) { markSegType(S.type); return; }
    const dirty = !isBlankCard();
    if (!dirty) { loadBlank(type); return; }
    markSegType(S.type);
    modal({
      title: `换成${TYPE_LABEL[type]}卡？`,
      body: `<p>当前这张卡里已经写了内容，切换类别会新建一张空白${TYPE_LABEL[type]}卡，现有内容不会保留。</p>`,
      actions: [
        { label: "取消" },
        { label: `新建${TYPE_LABEL[type]}卡`, kind: "primary", onClick: () => loadBlank(type) },
      ],
    });
  }

  /** 清空卡片：正反两面一起复位成一张空白卡（类别不变，底部输入框里的字保留） */
  function clearCard() {
    if (!S.draft || S.imported || isBlankCard()) return;
    const label = TYPE_LABEL[S.type];
    modal({
      title: "清空这张卡？",
      body: `<p>正反两面的主体、释义、例句会一起清掉，回到一张空白的${label}卡。</p>
             <p>清空之后「撤销修改」就找不回来了。</p>`,
      actions: [
        { label: "取消" },
        {
          label: "清空卡片", kind: "danger",
          onClick: async () => {
            await loadBlank(S.type, { silent: true });
            const stage = $("#previewStage");
            stage.animate(
              [{ opacity: 0.35, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }],
              { duration: 320, easing: "cubic-bezier(.22,1,.36,1)" }
            );
            toast(`已清空，回到空白${TYPE_LABEL[S.type]}卡`, { icon: "eraser" });
          },
        },
      ],
    });
  }

  /** 从卡片库点名称进来：载入那张卡，进「卡片编辑」 */
  async function openEdit(cardId) {
    const card = S.cards.find((c) => c.id === Number(cardId));
    if (!card) { toast("这张卡片可能已被删除，请刷新卡片库", { kind: "bad" }); return; }
    try {
      const data = await api("/api/render", { type: card.type, payload: card.payload });
      S.type = card.type;
      S.editDraft = {
        id: card.id,
        type: card.type,
        draft: data,
        original: JSON.stringify(data.payload),
        exported: !!card.exported,
      };
      S.draft = data;
      S.undo = [{ payload: structuredClone(data.payload) }];
      S.history = [];
      S.rev = 0;
      S.imported = false;
      resetEditState();
      markSegType(card.type);
      go("edit");
    } catch (err) {
      toast(err.message, { kind: "bad", title: "打开卡片失败" });
    }
  }

  /** 编辑页是否改过东西（返回时用来决定要不要问一句） */
  function editDirty() {
    if (!S.editDraft || !S.draft) return false;
    return JSON.stringify(S.draft.payload) !== S.editDraft.original;
  }

  async function loadDemo(type) {
    const t = ["word", "phrase", "sentence"].includes(type) ? type : "word";
    try {
      applyDraft(await api("/api/demo?type=" + t), t);
      toast("这是离线示例卡片，配置模型后即可用 AI 制卡", { icon: "info", title: "示例" });
    } catch (err) {
      toast(err.message, { kind: "bad" });
    }
  }

  /* ------------------------------------------------------------ 页面1b：预览 */
  function updateRevTag() {
    const tag = $("#revTag");
    tag.textContent = S.rev === 0 ? "初稿" : `第 ${S.rev} 次修改`;
    tag.classList.remove("pop");
    void tag.offsetWidth;
    tag.classList.add("pop");
    $("#btnReset").disabled = S.imported || S.undo.length <= 1;
    // 清空卡片：卡上什么都没有时无事可做，直接置灰（编辑页不显示这个按钮）
    $("#btnClear").disabled = S.imported || !S.draft || isBlankCard();
  }

  function renderPreview() {
    if (!S.draft) return;
    const d = S.draft;
    $("#previewType").textContent = TYPE_LABEL[S.type];
    $("#previewName").textContent = d.name || "—";
    updateRevTag();
    renderFrontPaper();
    renderBackPaper();
    setTimeout(fitFront, 60);
    setPrimaryAction();
  }

  /* 正反面都是宿主 DOM（不再用 iframe）：样式仍逐字来自 renderer，
     只是多了一层「编辑容器」—— 所以正面也能像背面一样直接点着改。 */
  const frontPaper = $("#frontPaper");
  const backPaper = $("#backPaper");

  function renderFrontPaper() {
    if (!frontPaper) return;
    const fp = S.draft && S.draft.front_parts;
    const locked = !!(S.draft && S.imported);
    // 正在正面输入时不重建：否则光标、输入法候选框会一起丢
    if (frontPaper.contains(document.activeElement)) return;
    const keepScroll = frontPaper.scrollTop;
    frontPaper.innerHTML = "";
    frontPaper.classList.toggle("is-locked", locked);
    if (!fp) return;

    const center = el("div", "front-center");
    center.dataset.si = "-1";           // 与背面同构：si=-1 表示字段落在 payload 顶层
    const shell = el("div", "card-shell");
    shell.setAttribute("style", fp.shell);
    const stage = el("div");
    stage.setAttribute("style", fp.stage);
    stage.appendChild(fieldNode(
      { field: fp.head.field || "headword", style: fp.head.style, text: fp.head.text },
      -1, null, HEAD_PH[S.type] || "点击写主体", "div", locked));
    shell.appendChild(stage);
    center.appendChild(shell);
    frontPaper.appendChild(center);
    frontPaper.scrollTop = keepScroll;
    fitFront();
  }

  /** 正面：内容比卡面矮就垂直居中，撑破了改顶对齐（与原来 iframe 的处理同一套判断） */
  function fitFront() {
    const paper = frontPaper;
    const center = paper && paper.querySelector(".front-center");
    if (!center) return;
    center.classList.remove("is-overflow");
    const shell = center.firstElementChild;
    if (shell && shell.getBoundingClientRect().height > center.clientHeight + 1) {
      center.classList.add("is-overflow");
    }
  }

  /* ============================================================
     背面可编辑
     ------------------------------------------------------------
     DOM 结构、内联样式、高亮 HTML 全部来自后端 renderer.back_parts()，
     这里只负责拼装 + 挂编辑控件，所以「编辑界面」与「导出到 Anki 的卡片」
     是同一份样式来源。控件（× / +）是宿主元素，绝不会进入导出 HTML。
     ============================================================ */
  const EDIT = { snap: null, dirty: false, open: new Set(), timer: 0, drag: null, suppressClick: false };

  backPaper.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || EDIT.drag || backPaper.classList.contains("is-locked")) return;
    const zone = dragZone(e.target);
    if (!zone) return;
    EDIT.drag = { kind: zone.kind, wrap: zone.wrap, x: e.clientX, y: e.clientY,
                  id: e.pointerId, moved: false, rerender: false };
  });

  backPaper.addEventListener("pointermove", (e) => {
    const d = EDIT.drag;
    if (!d || e.pointerId !== d.id) return;
    if (!d.moved) {
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) < 6) return;   // 手抖不算拖
      d.moved = true;
      try { backPaper.setPointerCapture(e.pointerId); } catch (err) { /* 旧内核无捕获也能拖 */ }
      d.wrap.classList.add("is-dragging");
      document.body.classList.add("is-card-drag");
    }
    moveDrag(d, e.clientY);
  });
  backPaper.addEventListener("pointerup", (e) => endDrag(e, true));
  backPaper.addEventListener("pointercancel", (e) => endDrag(e, false));

  function el(tag, cls) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    return n;
  }

  function fieldKey(si, ei, field) {
    return `${si}:${ei === null || ei === undefined ? "-" : ei}:${field}`;
  }

  /** 可编辑字段：内容用 textContent（除非后端给了带高亮的 html）。 */
  function fieldNode(spec, si, ei, ph, tag, locked) {
    const n = el(tag || "span", "edit-field");
    if (spec.style) n.setAttribute("style", spec.style);
    n.dataset.si = String(si);
    if (ei !== null && ei !== undefined) n.dataset.ei = String(ei);
    n.dataset.field = spec.field;
    n.dataset.ph = ph || "";
    if (!locked) {
      n.setAttribute("contenteditable", "plaintext-only");
      n.setAttribute("spellcheck", "false");
      n.setAttribute("role", "textbox");
      n.setAttribute("aria-label", ph || spec.field);
    }
    if (spec.html) n.innerHTML = spec.html;
    else n.textContent = spec.text || "";
    return n;
  }

  function ghostNode(si, ei, field, label) {
    const n = el("span", "ghost-chip" + (ei === null ? "" : " ghost-small"));
    n.dataset.si = String(si);
    if (ei !== null && ei !== undefined) n.dataset.ei = String(ei);
    n.dataset.field = field;
    n.textContent = `+ ${label}`;
    n.title = `添加${label}`;
    return n;
  }

  function delNode() {
    const b = el("button", "card-del");
    b.type = "button";
    b.textContent = "×";
    b.title = "删除";
    return b;
  }

  function exampleNode(ex, si, ei, locked) {
    const wrap = el("div", "ex-wrap");
    wrap.dataset.si = String(si);
    wrap.dataset.ei = String(ei);
    const body = el("div", "ex-body");
    body.setAttribute("style", ex.style);
    body.appendChild(fieldNode({ ...ex.en, field: "en" }, si, ei, "英文例句", "div", locked));
    const zh = fieldNode({ ...ex.zh, field: "zh" }, si, ei, "中文翻译", "div", locked);
    body.appendChild(zh);
    wrap.appendChild(body);
    if (!locked) wrap.appendChild(delNode());
    return wrap;
  }

  function senseNode(sp, si, locked) {
    const wrap = el("div", "sense-wrap");
    wrap.dataset.si = String(si);

    const body = el("div", "sense-body");
    body.setAttribute("style", sp.style);

    const headRow = el("div");
    headRow.setAttribute("style", sp.head_row);
    headRow.appendChild(fieldNode(sp.meaning, si, null, "解释", "span", locked));
    if (sp.pos.text.trim() || EDIT.open.has(fieldKey(si, null, "pos"))) {
      headRow.appendChild(fieldNode(sp.pos, si, null, "词性", "span", locked));
    } else if (!locked) {
      headRow.appendChild(ghostNode(si, null, "pos", "词性"));
    }
    body.appendChild(headRow);

    if (sp.meta.items.length) {
      const metaRow = el("div");
      metaRow.setAttribute("style", sp.meta.style);
      sp.meta.items.forEach((item) => {
        if (item.text.trim() || EDIT.open.has(fieldKey(si, null, item.field))) {
          const wrapItem = el("span");
          wrapItem.setAttribute("style", sp.meta.item_style);
          const label = el("span");
          label.setAttribute("style", sp.meta.label_style);
          label.textContent = item.label;
          const value = fieldNode(
            { field: item.field, style: item.mono ? sp.meta.phon_style : "", text: item.text },
            si, null, item.label, "span", locked);
          wrapItem.append(label, value);
          metaRow.appendChild(wrapItem);
        } else if (!locked) {
          metaRow.appendChild(ghostNode(si, null, item.field, item.label));
        }
      });
      body.appendChild(metaRow);
    }

    (sp.examples || []).forEach((ex, ei) => body.appendChild(exampleNode(ex, si, ei, locked)));

    if (!locked) {
      const addEx = el("button", "add-ex");
      addEx.type = "button";
      addEx.innerHTML = `${icon("plus")}例句`;
      addEx.title = "新增一对例句 + 翻译";
      body.appendChild(addEx);
    }

    wrap.appendChild(body);
    if (!locked) wrap.appendChild(delNode());
    return wrap;
  }

  function addSenseNode() {
    const b = el("button", "add-sense");
    b.type = "button";
    b.innerHTML = icon("plus");
    b.title = "新增一条解释（副键）";
    return b;
  }

  function renderBackPaper() {
    if (!backPaper) return;
    const parts = S.draft && S.draft.parts;
    const locked = !!(S.draft && S.imported);
    const scrollTop = backPaper.scrollTop;
    backPaper.innerHTML = "";
    backPaper.classList.toggle("is-locked", locked);
    if (!parts) return;

    const shell = el("div", "card-shell");
    shell.setAttribute("style", parts.shell);

    shell.appendChild(fieldNode(
      { field: parts.head.field || "headword", style: parts.head.style, text: parts.head.text },
      -1, null, HEAD_PH[S.type] || "点击写主体", "div", locked));

    if (parts.kind === "sentence") {
      const trans = parts.translation;
      const block = el("div");
      block.setAttribute("style", trans.style);
      const label = el("span");
      label.setAttribute("style", trans.label_style);
      label.textContent = trans.label;
      block.appendChild(label);
      block.appendChild(fieldNode({ field: "translation", html: trans.html, text: trans.text },
        -1, null, "中文翻译", "span", locked));
      shell.appendChild(block);
    } else {
      const divider = el("div");
      divider.setAttribute("style", parts.divider.style);
      shell.appendChild(divider);
      parts.senses.forEach((sp, si) => shell.appendChild(senseNode(sp, si, locked)));
      if (!locked) shell.appendChild(addSenseNode());
    }

    backPaper.appendChild(shell);
    backPaper.scrollTop = scrollTop;
  }

  function payloadSense(si) {
    const senses = (S.draft && S.draft.payload && S.draft.payload.senses) || [];
    return senses[si];
  }

  function setFieldValue(node, text) {
    const p = S.draft.payload;
    const field = node.dataset.field;
    const siRaw = node.dataset.si;
    const si = siRaw === undefined ? null : Number(siRaw);
    const ei = node.dataset.ei === undefined ? null : Number(node.dataset.ei);
    if (si === null || si < 0) { p[field] = text; return; }
    const sense = payloadSense(si);
    if (!sense) return;
    if (ei === null) { sense[field] = text; return; }
    const ex = (sense.examples || [])[ei];
    if (ex) ex[field] = text;
  }

  /** 把当前 payload 压进撤销栈（与栈顶相同就不压）。 */
  function pushState() {
    const cur = JSON.stringify(S.draft.payload);
    const top = S.undo.length ? JSON.stringify(S.undo[S.undo.length - 1].payload) : null;
    if (cur === top) return false;
    S.undo.push({ payload: structuredClone(S.draft.payload) });
    S.rev += 1;
    updateRevTag();
    return true;
  }

  function scheduleRerender() {
    clearTimeout(EDIT.timer);
    EDIT.timer = setTimeout(() => {
      if (EDIT.drag) { EDIT.drag.rerender = true; return; }   // 正在按住 / 拖拽，松手后再刷
      if (backPaper.contains(document.activeElement)) return;   // 还在编辑，别重建 DOM
      rerenderBack();
    }, 240);
  }

  async function rerenderBack() {
    if (!S.draft) return;
    try {
      const data = await api("/api/render", { type: S.type, payload: S.draft.payload });
      S.draft.parts = data.parts;
      S.draft.front_parts = data.front_parts;
      S.draft.docs = data.docs;
      S.draft.name = data.name;
      renderPreview();
    } catch (err) {
      toast(err.message, { kind: "bad", title: "刷新卡片失败" });
    }
  }

  function focusField(si, ei, field) {
    const sel = ei === null
      ? `[data-si="${si}"][data-field="${field}"]:not([data-ei])`
      : `[data-si="${si}"][data-ei="${ei}"][data-field="${field}"]`;
    const node = backPaper.querySelector(sel);
    if (!node) return;
    node.focus();
    const range = document.createRange();
    range.selectNodeContents(node);
    range.collapse(false);
    const sel2 = window.getSelection();
    sel2.removeAllRanges();
    sel2.addRange(range);
  }

  function limitOf(key, fallback) {
    const lim = (S.limits && S.limits[key]) || fallback;
    return Number(lim) || fallback;
  }

  async function addSense() {
    const p = S.draft.payload;
    p.senses = p.senses || [];
    const cap = limitOf("senses", 30);
    if (p.senses.length >= cap) {
      toast(`一张卡最多 ${cap} 条义项，超出后无法保存`, { kind: "bad", title: "已达上限" });
      return;
    }
    p.senses.push({ pos: "", meaning: "", phonetic: "", plural: "", examples: [] });
    pushState();
    await rerenderBack();
    focusField(p.senses.length - 1, null, "meaning");
  }

  async function addExample(si) {
    const sense = payloadSense(si);
    if (!sense) return;
    sense.examples = sense.examples || [];
    const cap = limitOf("examples", 3);
    if (sense.examples.length >= cap) {
      toast(`每条义项最多 ${cap} 个例句，超出后无法保存`, { kind: "bad", title: "已达上限" });
      return;
    }
    sense.examples.push({ en: "", zh: "" });
    pushState();
    await rerenderBack();
    focusField(si, sense.examples.length - 1, "en");
  }

  async function removeNode(kind, si, ei) {
    const p = S.draft.payload;
    if (kind === "sense") {
      if (!p.senses || !p.senses[si]) return;
      p.senses.splice(si, 1);
    } else {
      const sense = payloadSense(si);
      if (!sense || !sense.examples || !sense.examples[ei]) return;
      sense.examples.splice(ei, 1);
    }
    EDIT.open.clear();
    pushState();
    await rerenderBack();
  }

  /* 正反面共用一套字段事件：都挂在工作台上，靠 .edit-field 定位具体字段。
     这样「在正面写主体」和「在背面写释义」走同一条代码路径，不会两边行为不一致。 */
  const benchStage = $("#previewStage");

  benchStage.addEventListener("focusin", (e) => {
    const node = e.target.closest(".edit-field");
    if (!node) return;
    EDIT.snap = JSON.stringify(S.draft.payload);
    EDIT.dirty = false;
  });

  benchStage.addEventListener("input", (e) => {
    const node = e.target.closest(".edit-field");
    if (!node) return;
    EDIT.dirty = true;
    setFieldValue(node, node.textContent);
    if (node.dataset.field === "headword") syncHeadword(node);
  });

  benchStage.addEventListener("focusout", (e) => {
    const node = e.target.closest(".edit-field");
    if (!node) return;
    const empty = !node.textContent.trim();
    if (empty) node.innerHTML = "";
    if (EDIT.dirty) {
      EDIT.dirty = false;
      pushState();
      scheduleRerender();
    }
    if (empty) {
      const si = node.dataset.si, ei = node.dataset.ei, field = node.dataset.field;
      if (si !== undefined && Number(si) >= 0) {
        EDIT.open.delete(fieldKey(Number(si), ei === undefined ? null : Number(ei), field));
      }
      scheduleRerender();
    }
  });

  /* ---------- 例句下划线：Ctrl+U ----------
     只对「例句 / 例句翻译」两个字段生效 —— 主体、释义、词性、音标都不响应。
     标注按**文字片段**存进 payload（example.hl.en / .hl.zh），渲染仍旧由后端
     renderer 产出，所以界面上看到的与导出 CSV 里的完全一致；
     改字之后片段还在就还标、没了就自然失效，不需要维护字符偏移。 */
  function exFieldOf(node) {
    if (!node || !node.dataset || node.dataset.ei === undefined) return null;
    const field = node.dataset.field;
    if (field !== "en" && field !== "zh") return null;
    const sense = payloadSense(Number(node.dataset.si));
    const ex = sense && (sense.examples || [])[Number(node.dataset.ei)];
    return ex ? { ex, field } : null;
  }

  function hlNodeOf(range) {
    const c = range.commonAncestorContainer;
    const el2 = c && c.nodeType === 3 ? c.parentElement : c;
    return el2 && el2.closest ? el2.closest(".hl") : null;
  }

  function toggleMark(node) {
    const slot = exFieldOf(node);
    if (!slot) return;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount || sel.isCollapsed) {
      toast("先选中要标注的文字，再按 Ctrl+U", { icon: "info" });
      return;
    }
    const range = sel.getRangeAt(0);
    if (!node.contains(range.commonAncestorContainer)) return;
    const text = String(sel.toString()).replace(/\s+/g, " ").trim();
    if (!text) return;
    slot.ex.hl = slot.ex.hl || {};
    const list = Array.isArray(slot.ex.hl[slot.field]) ? slot.ex.hl[slot.field] : [];
    slot.ex.hl[slot.field] = list;

    const inside = hlNodeOf(range);
    if (inside) {
      // 取消：自动标注（主体词）不在名单里，取消不了，也不该取消
      const idx = list.indexOf(inside.textContent);
      if (idx < 0) {
        toast("这是主体词的自动标注，取消不了", { icon: "info" });
        return;
      }
      list.splice(idx, 1);
      const parent = inside.parentNode;
      while (inside.firstChild) parent.insertBefore(inside.firstChild, inside);
      inside.remove();
      if (!list.length) delete slot.ex.hl[slot.field];
      pushState();
      toast("已取消下划线标注", { icon: "info" });
      return;
    }

    const style = (S.draft.parts && S.draft.parts.hl_style) || "";
    const span = document.createElement("span");
    span.className = "hl";
    if (style) span.setAttribute("style", style);
    span.appendChild(range.extractContents());
    range.insertNode(span);
    // 光标落到标注后面，可以接着打字
    sel.removeAllRanges();
    const after = document.createRange();
    after.setStartAfter(span);
    after.collapse(true);
    sel.addRange(after);

    if (!list.includes(text)) list.push(text);
    pushState();
    toast("已加下划线标注（再按 Ctrl+U 取消）", { kind: "ok", icon: "check" });
  }

  benchStage.addEventListener("keydown", (e) => {
    const node = e.target.closest(".edit-field");
    if (!node) return;
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey
        && (e.key === "u" || e.key === "U")) {
      // 始终拦下：WebView2 里 Ctrl+U 默认是「查看源码」，绝不能放它过去
      e.preventDefault();
      if (!exFieldOf(node)) {
        toast("下划线标注只用于例句与例句翻译", { icon: "info" });
        return;
      }
      toggleMark(node);
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      e.target.blur();
    }
  });

  /** 主体只存在 payload.headword：改了一侧，另一侧、标题栏、部件缓存要立刻跟上 */
  function syncHeadword(node) {
    const text = node.textContent;
    $$("#previewStage .edit-field[data-field='headword']").forEach((n) => {
      if (n !== node && n.textContent !== text) n.textContent = text;
    });
    const nm = $("#previewName");
    if (nm) nm.textContent = text.trim() || "—";
    // 顺手把部件里的文本也改掉：失焦后的重建直接用这份缓存，不改就会把刚写的字刷没
    if (S.draft) {
      if (S.draft.front_parts && S.draft.front_parts.head) S.draft.front_parts.head.text = text;
      if (S.draft.parts && S.draft.parts.head) S.draft.parts.head.text = text;
    }
  }

  backPaper.addEventListener("click", (e) => {
    if (EDIT.suppressClick) { EDIT.suppressClick = false; return; }   // 刚拖完的那一下点击不当作操作
    const del = e.target.closest(".card-del");
    if (del) {
      const wrap = del.parentElement;
      const si = Number(wrap.dataset.si);
      const ei = wrap.dataset.ei === undefined ? null : Number(wrap.dataset.ei);
      removeNode(wrap.classList.contains("sense-wrap") ? "sense" : "example", si, ei);
      return;
    }
    const addS = e.target.closest(".add-sense");
    if (addS) { addSense(); return; }
    const addE = e.target.closest(".add-ex");
    if (addE) { addExample(Number(addE.closest(".sense-wrap").dataset.si)); return; }
    const ghost = e.target.closest(".ghost-chip");
    if (ghost) {
      const si = Number(ghost.dataset.si);
      const ei = ghost.dataset.ei === undefined ? null : Number(ghost.dataset.ei);
      EDIT.open.add(fieldKey(si, ei, ghost.dataset.field));
      renderBackPaper();
      focusField(si, ei, ghost.dataset.field);
    }
  });

  benchStage.addEventListener("paste", (e) => {
    const node = e.target.closest(".edit-field");
    if (!node) return;
    e.preventDefault();
    const text = (e.clipboardData || window.clipboardData).getData("text/plain");
    document.execCommand("insertText", false, text.replace(/\s*\n\s*/g, " "));
  });

  /** 右上角主按钮随页面变：卡片编辑是「保存修改」，另外两个都是把卡存进卡片库 */
  function setPrimaryAction() {
    const btn = $("#btnImport");
    if (!btn) return;
    if (S.page === "edit") {
      btn.innerHTML = `${icon("check")}保存修改`;
      btn.disabled = false;
      btn.title = "把这次的修改写回这张卡片";
      return;
    }
    if (S.imported) {
      btn.innerHTML = `${icon("check")}已导入卡片库`;
      btn.disabled = true;
      btn.title = "";
      return;
    }
    btn.innerHTML = `${icon("import")}导入卡片库`;
    btn.disabled = false;
    btn.title = "";
  }

  /** 工作台头部：卡片制作与卡片编辑只在这些控件上有差别 */
  function paintBench(page) {
    const create = page === "create";
    const edit = page === "edit";
    $("#previewH2").textContent = edit ? "卡片编辑" : "卡片制作";
    // 卡片制作是一级页面（侧边栏已高亮），顶部不再重复标题 / 名称 / 修订标签
    $("#previewTitle").hidden = create;
    // 修订标签只在编辑页之外有意义，而编辑页明确不要它 —— 于是它整体不再显示
    $("#revTag").hidden = true;
    $("#btnBack").hidden = create;             // 制作页左上角放类型切换器，没有返回键
    $("#btnBack").title = "返回卡片库";
    $("#segManual").hidden = !create;
    // 清空卡片只在制作页出现：编辑页清空等于丢掉库里那张卡的草稿，语义不同
    $("#btnClear").hidden = !create;
    if (create) { markSegType(S.type); setTimeout(layoutSeg, 20); }
    // 底部输入框：制作页「制卡或微调」，编辑页只做微调
    refineInput.placeholder = create ? DOCK_PH.create : DOCK_PH.edit;
    refineInput.value = S.dockText[create ? "create" : "edit"] || "";
    refineInput.title = create && isBlankCard()
      ? "当前卡片还是空白的：提交会按「AI 制卡」处理" : "";
    sizeDock();
    setPrimaryAction();
  }

  $("#btnBack").addEventListener("click", () => {
    if (S.page === "edit") leaveEdit();
  });

  /** 卡片编辑页返回卡片库：改过东西就先问一句，别让人白改一场 */
  function leaveEdit() {
    const back = () => { S.editDraft = null; S.draft = null; go("library"); };
    if (!S.editDraft || !editDirty()) { back(); return; }
    modal({
      title: "放弃这次修改？",
      body: "<p>这张卡片上有还没保存的改动，返回卡片库会丢失它们。</p>",
      actions: [
        { label: "继续编辑" },
        { label: "放弃修改", kind: "danger", onClick: back },
      ],
    });
  }

  $("#btnClear").addEventListener("click", clearCard);

  $("#btnReset").addEventListener("click", async () => {
    if (S.undo.length <= 1) return;
    S.undo.pop();
    const prev = S.undo[S.undo.length - 1];
    S.draft = { payload: structuredClone(prev.payload), docs: S.draft.docs, parts: S.draft.parts,
                front_parts: S.draft.front_parts, name: S.draft.name };
    if (S.history.length) S.history.pop();
    S.rev = Math.max(0, S.rev - 1);
    S.imported = false;
    EDIT.open.clear();
    await rerenderBack();
    const stage = $("#previewStage");
    stage.animate(
      [{ opacity: 0.35, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }],
      { duration: 320, easing: "cubic-bezier(.22,1,.36,1)" }
    );
  });

  /* 右上角主按钮：编辑页=保存修改，制作页=导入卡片库 */
  $("#btnImport").addEventListener("click", async () => {
    if (S.page === "edit") { await saveEdit(); return; }
    if (!S.draft || S.imported) return;
    if (isBlankCard()) {
      modal({
        title: "这张卡还是空的",
        body: `<p>卡片上还没有主体和解释，没法存进卡片库。</p>
               <p>可以直接在卡面上手写，或者在下方输入框里描述要做的卡片，再点「提交」。</p>`,
        actions: [{ label: "知道了", kind: "primary" }],
      });
      return;
    }
    const btn = $("#btnImport");
    const name = S.draft.name || "这张卡";
    btn.disabled = true;
    try {
      const res = await api("/api/cards", { type: S.type, payload: S.draft.payload });
      S.stats = res.stats || S.stats;
      refreshStats();
      // 存完直接开下一张空白卡：连着做同一种卡不用每次重新选类别
      await loadBlank(S.type, { silent: true });
      toast(`「${name}」已入库，可在卡片库里导出`, {
        kind: "ok", title: "导入成功",
        action: { label: "去卡片库", onClick: () => go("library") },
      });
    } catch (err) {
      btn.disabled = false;
      modal({ title: "还差一点内容", body: `<p class="quote bad">${esc(err.message)}</p>` });
    }
  });

  /** 卡片编辑页：把改动写回卡片库里的这一张 */
  async function saveEdit() {
    if (!S.editDraft || !S.draft) return;
    const btn = $("#btnImport");
    const wasExported = !!S.editDraft.exported;
    btn.disabled = true;
    try {
      const res = await api("/api/cards/update", {
        id: S.editDraft.id,
        type: S.editDraft.type,
        payload: S.draft.payload,
      });
      const name = (res.card && res.card.name) || S.draft.name || "这张卡";
      S.stats = res.stats || S.stats;
      S.editDraft = null;
      S.draft = null;
      go("library");
      if (wasExported) {
        toast(`「${name}」已保存。这张卡之前导出过，记得重新导出一份 CSV，否则 Anki 里还是旧内容`, {
          kind: "ok", title: "保存成功", duration: 9000,
        });
      } else {
        toast(`「${name}」已保存`, { kind: "ok", title: "保存成功" });
      }
    } catch (err) {
      btn.disabled = false;
      modal({ title: "保存失败", body: `<p class="quote bad">${esc(err.message)}</p>` });
    }
  }

  const refineInput = $("#refineInput");
  function sizeDock() {
    refineInput.style.height = "auto";
    refineInput.style.height = Math.min(refineInput.scrollHeight, 264) + "px";
  }
  refineInput.addEventListener("input", () => {
    if (S.page in S.dockText) S.dockText[S.page] = refineInput.value;
    refineInput.title = S.page === "create" && isBlankCard()
      ? "当前卡片还是空白的：提交会按「AI 制卡」处理" : "";
    sizeDock();
  });

  /**
   * 底部这一个按钮，含义由卡片自己决定：
   * · 卡片还是空白 → 「制卡」：把输入框里的内容交给 AI 整理成一张卡；
   * · 卡片已有内容 → 「微调」：按输入框里的意见改这张卡。
   * 卡片编辑页永远是微调（那里改的是库里已有的卡）。
   */
  async function submitDock() {
    if (S.busy) return;
    if (!S.draft) { await loadBlank(S.type); return; }
    if (S.page !== "edit" && isBlankCard()) { await doDraft(); return; }
    await doRefine();
  }
  refineInput.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); submitDock(); }
  });

  async function doRefine() {
    if (S.busy || !S.draft) return;
    const instruction = refineInput.value.trim();
    if (!instruction) {
      modal({ title: "还没写意见", body: "<p>请在下方输入你希望调整的内容，例如「换一个更生活的例句」。</p>" });
      refineInput.focus();
      return;
    }
    if (!hasModel()) {
      modal({ title: "尚未配置 AI 模型", body: "<p>微调同样需要调用大模型，请先到设置页配置。</p>", actions: [{ label: "去设置", kind: "primary", onClick: () => go("settings") }, { label: "关闭" }] });
      return;
    }
    const btn = $("#btnRefine");
    btn.disabled = true;
    btn.classList.add("loading");
    const old = btn.innerHTML;
    btn.innerHTML = `${icon("refresh")}提交中`;
    try {
      const data = await api("/api/ai/refine", {
        type: S.type,
        payload: S.draft.payload,
        instruction,
        history: S.history,
      });
      S.undo.push({ payload: structuredClone(data.payload) });
      S.history.push(instruction);
      S.draft = { payload: data.payload, docs: data.docs, parts: data.parts,
                  front_parts: data.front_parts, name: data.name };
      if (S.page === "edit" && S.editDraft) S.editDraft.draft = S.draft;
      EDIT.open.clear();
      S.rev += 1;
      S.imported = false;
      refineInput.value = "";
      if (S.page in S.dockText) S.dockText[S.page] = "";
      sizeDock();
      renderPreview();
      toast("已按意见更新卡片", { kind: "ok" });
    } catch (err) {
      if (err.code === "rejected") {
        modal({
          title: "该修改不支持",
          body: `<p class="quote bad">${esc(err.message)}</p><p>微调只作用于卡片内容（例句、释义、音标、解释条目），卡片结构、字段与排版由标准模板统一控制，以保证导入 Anki 后效果一致。</p>`,
        });
      } else if (err.code === "invalid_result") {
        // 不是用户表述的问题：模型自己把卡改坏了，别把锅甩回去
        modal({
          title: "这次没改成",
          body: `<p>模型这次把卡片改坏了（比如把所有解释都删了），已保留原样，没有动你当前的卡片。</p>
                 <p>可以直接再点一次「提交」重试，或者换一种更具体的说法。</p>`,
          actions: [{ label: "知道了", kind: "primary" }],
        });
      } else {
        modal({ title: "微调失败", body: `<p class="quote bad">${esc(err.message)}</p><p>请重试，或换一种表述方式。</p>` });
      }
    } finally {
      btn.disabled = false;
      btn.classList.remove("loading");
      btn.innerHTML = old;
      refineInput.focus();
    }
  }
  $("#btnRefine").addEventListener("click", submitDock);

  /* ------------------------------------------------------------ 页面2：卡片库 */
  function refreshStats() {
    $("#statTotal").textContent = S.stats.total || 0;
    $("#statUnexported").textContent = S.stats.unexported || 0;
    $("#statSelected").textContent = S.selected.size;
    const badge = $("#navCount");
    badge.textContent = S.stats.total || 0;
    badge.hidden = !S.stats.total;
  }

  async function loadCards() {
    try {
      const data = await api("/api/cards");
      S.cards = data.cards || [];
      S.stats = data.stats || { total: 0, unexported: 0, by_type: {} };
      const valid = new Set(S.cards.map((c) => c.id));
      S.selected = new Set([...S.selected].filter((id) => valid.has(id)));
      renderTable();
      refreshStats();
    } catch (err) {
      toast(err.message, { kind: "bad", title: "读取卡片库失败" });
    }
  }

  function sortedCards() {
    const list = S.cards.slice();
    const { key, dir } = S.sort;
    const sign = dir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      let x = a[key] == null ? "" : a[key];
      let y = b[key] == null ? "" : b[key];
      if (key === "type") { x = a.type; y = b.type; }
      if (key === "name") { x = a.name; y = b.name; }
      if (typeof x === "string" && typeof y === "string") {
        return x.localeCompare(y, "zh-Hans-CN") * sign;
      }
      return (x - y) * sign;
    });
    return list;
  }

  function renderTable() {
    const body = $("#cardBody");
    const list = sortedCards();
    $("#libEmpty").hidden = list.length > 0;
    body.innerHTML = list.map((c) => {
      const sel = S.selected.has(c.id);
      const typeCls = c.type === "phrase" ? "t-phrase" : c.type === "sentence" ? "t-sentence" : "";
      const exported = c.last_exported_at
        ? `<span class="time-cell">${fmtTime(c.last_exported_at)}</span>`
        : `<span class="unexported">未导出</span>`;
      return `<tr data-id="${c.id}" class="${sel ? "selected" : ""}">
        <td><label class="cb"><input type="checkbox" data-check="${c.id}" ${sel ? "checked" : ""}><span></span></label></td>
        <td><div class="cell-name"><b class="name-link" role="button" tabindex="0" data-open="${c.id}" title="点击编辑「${esc(c.name)}」">${esc(c.name)}</b><span>${esc(c.summary || "—")}</span></div></td>
        <td><span class="tag type-tag ${typeCls}">${esc(c.type_label)}</span></td>
        <td><span class="time-cell">${fmtTime(c.created_at)}</span></td>
        <td>${exported}</td>
      </tr>`;
    }).join("");

    $$("#cardBody input[data-check]").forEach((cb) => {
      cb.addEventListener("change", () => {
        const id = Number(cb.dataset.check);
        if (cb.checked) S.selected.add(id); else S.selected.delete(id);
        cb.closest("tr").classList.toggle("selected", cb.checked);
        syncCheckAll();
        refreshStats();
      });
    });
    // 卡片名称 = 进卡片编辑页的入口
    $$("#cardBody .name-link").forEach((n) => {
      const open = () => openEdit(n.dataset.open);
      n.addEventListener("click", open);
      n.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
      });
    });
    syncCheckAll();
    updateSortIndicators();
  }

  function syncCheckAll() {
    const all = $("#checkAll");
    const boxes = $$("#cardBody input[data-check]");
    const checked = boxes.filter((b) => b.checked).length;
    all.checked = boxes.length > 0 && checked === boxes.length;
    all.indeterminate = checked > 0 && checked < boxes.length;
  }

  $("#checkAll").addEventListener("change", (e) => {
    const on = e.target.checked;
    S.selected.clear();
    if (on) S.cards.forEach((c) => S.selected.add(c.id));
    $$("#cardBody input[data-check]").forEach((cb) => {
      cb.checked = on;
      cb.closest("tr").classList.toggle("selected", on);
    });
    refreshStats();
  });

  function updateSortIndicators() {
    $$(".data-table th.sortable").forEach((th) => {
      const active = th.dataset.sort === S.sort.key;
      th.classList.toggle("sorted", active);
      th.classList.toggle("desc", active && S.sort.dir === "desc");
      th.classList.toggle("asc", active && S.sort.dir === "asc");
    });
  }

  $$(".data-table th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (S.sort.key === key) S.sort.dir = S.sort.dir === "asc" ? "desc" : "asc";
      else S.sort = { key, dir: key.includes("_at") ? "desc" : "asc" };
      renderTable();
    });
  });

  $("#btnSelectUnexported").addEventListener("click", () => {
    S.selected = new Set(S.cards.filter((c) => !c.last_exported_at).map((c) => c.id));
    renderTable();
    refreshStats();
    const n = S.selected.size;
    toast(n ? `已勾选 ${n} 张未导出卡片` : "没有未导出的卡片", { kind: n ? "ok" : "", icon: n ? "check-circle" : "info" });
  });

  $("#btnClearExport").addEventListener("click", () => {
    const ids = [...S.selected];
    if (!ids.length) return needSelection();
    api("/api/cards/clear-export", { ids }).then((res) => {
      S.cards = res.cards || [];
      S.stats = res.stats || S.stats;
      S.selected.clear();
      renderTable();
      refreshStats();
      toast(`已清除 ${res.cleared} 张卡片的导出记录`, { kind: "ok" });
    }).catch((err) => toast(err.message, { kind: "bad", title: "操作失败" }));
  });

  $("#btnDelete").addEventListener("click", () => {
    const ids = [...S.selected];
    if (!ids.length) return needSelection();
    const names = S.cards.filter((c) => ids.includes(c.id)).slice(0, 3).map((c) => c.name);
    modal({
      title: `确认删除 ${ids.length} 张卡片？`,
      body: `<p>以下卡片将从卡片库中永久移除，此操作不可撤销：</p>
             <p class="quote bad">${esc(names.join("、"))}${ids.length > 3 ? ` 等 ${ids.length} 张` : ""}</p>`,
      actions: [
        { label: "取消" },
        {
          label: "删除", kind: "danger", onClick: async () => {
            try {
              const res = await api("/api/cards/delete", { ids });
              S.cards = S.cards.filter((c) => !ids.includes(c.id));
              S.stats = res.stats;
              S.selected.clear();
              renderTable();
              refreshStats();
              toast(`已删除 ${res.deleted} 张卡片`, { kind: "ok" });
            } catch (err) {
              toast(err.message, { kind: "bad", title: "删除失败" });
            }
          }
        },
      ],
    });
  });

  $("#btnExport").addEventListener("click", () => {
    const ids = [...S.selected];
    if (!ids.length) return needSelection();
    const btn = $("#btnExport");
    btn.disabled = true;
    api("/api/cards/export", { ids }).then((res) => {
      S.cards = res.cards || [];
      S.stats = res.stats || S.stats;
      renderTable();
      refreshStats();
      modal({
        title: "导出完成",
        body: `<p>已导出 <b>${res.count}</b> 张卡片：</p>
               <p class="quote">${esc(res.file)}</p>
               <p><b>导入 Anki：</b>文件 → 导入 → 选择该 CSV → 笔记类型选「基础」→
               勾选「允许 HTML 字段」→ 字段分隔符选「逗号」→ 导入。</p>
               <p style="color:var(--muted);font-size:12px">卡片样式已内联在字段中，导入后与软件内预览一致。</p>`,
        actions: [
          { label: "打开文件夹", onClick: () => { api("/api/open-folder", { which: "exports" }).catch(() => {}); } },
          { label: "知道了", kind: "primary" },
        ],
      });
    }).catch((err) => {
      toast(err.message, { kind: "bad", title: "导出失败" });
    }).finally(() => { btn.disabled = false; });
  });

  function needSelection() {
    modal({ title: "还没有选择卡片", body: "<p>请先在左侧勾选要操作的卡片，或点击「选中所有未导出」。</p>" });
  }

  $("#btnGoCreate").addEventListener("click", () => openCreate());

  /* ------------------------------------------------------------ 页面3：设置 */
  function hasModel() {
    const s = S.settings;
    if (!s) return false;
    const p = s.providers[s.active_provider] || {};
    const isLocal = s.active_provider === "ollama";
    return !!p.model && (p.has_key || isLocal);
  }

  function refreshModelChip() {
    const s = S.settings;
    const chip = $("#modelChip");
    if (!s) return;
    const pid = s.active_provider;
    const preset = (s.presets || []).find((p) => p.id === pid) || { label: pid };
    const entry = s.providers[pid] || {};
    const ok = hasModel();
    chip.classList.toggle("offline", !ok);
    $("#modelName").textContent = ok ? `${preset.label} · ${entry.model || ""}` : "未配置模型";
    chip.title = ok ? `当前模型：${preset.label} / ${entry.model}` : "点击前往设置配置模型";
  }

  function renderProviders() {
    const s = S.settings;
    const grid = $("#providerGrid");
    grid.innerHTML = (s.presets || []).map((p) => {
      const entry = s.providers[p.id] || {};
      const active = p.id === S.provider;
      return `<button class="provider-card ${active ? "active" : ""}" data-pid="${p.id}" title="${esc(p.hint || "")}">
        ${entry.has_key ? '<i class="keyed"></i>' : ""}
        <b>${esc(p.label)}</b>
        <small>${esc(entry.model || p.model || "—")}</small>
      </button>`;
    }).join("");
    $$("#providerGrid .provider-card").forEach((card) => {
      card.addEventListener("click", () => {
        S.provider = card.dataset.pid;
        renderProviders();
        fillProviderFields(S.provider);
      });
    });
  }

  function fillProviderFields(pid) {
    const s = S.settings;
    const entry = (s.providers || {})[pid] || {};
    const preset = (s.presets || []).find((p) => p.id === pid) || {};
    $("#inpKey").value = "";
    $("#inpKey").placeholder = entry.has_key ? (entry.key_hint || "已保存") : (pid === "ollama" ? "本地模型无需 Key" : "sk-...");
    $("#keyHint").textContent = entry.has_key
      ? "已保存（留空则保持原 Key 不变）"
      : "Key 只保存在本机，使用 Windows DPAPI 加密";
    $("#inpBase").value = entry.base_url || preset.base_url || "";
    $("#inpModel").value = entry.model || preset.model || "";
    S.keyDirty = false;
    $("#testResult").textContent = "";
    $("#testResult").className = "test-result";
    renderModelChips(preset.models || []);
    paintEndpoint();
    renderParams(pid);
  }

  /* ------------------------------------------------ 高级参数（spec 驱动） */
  const PARAM_GROUPS = [
    ["sampling", "采样"],
    ["limit", "输出与截断"],
    ["penalty", "重复惩罚"],
    ["thinking", "思考 / 推理"],
  ];
  const PARAM_GROUP_ORDER = PARAM_GROUPS.map((g) => g[0]);

  function presetOf(pid) {
    return ((S.settings && S.settings.presets) || []).find((p) => p.id === pid) || {};
  }

  /** 取某服务商的参数草稿；缺省时按 spec 的默认值建一份 */
  function paramsOf(pid) {
    if (!S.settings) S.settings = {};
    if (!S.settings.params) S.settings.params = {};
    if (!S.settings.params[pid]) {
      const draft = { extra_json: "" };
      (presetOf(pid).param_specs || []).forEach((sp) => { draft[sp.key] = sp.default; });
      S.settings.params[pid] = draft;
    }
    const draft = S.settings.params[pid];
    // 补齐新增参数：老配置 / 新版加的 spec 不会显示成空白
    (presetOf(pid).param_specs || []).forEach((sp) => {
      if (!(sp.key in draft)) draft[sp.key] = sp.default;
    });
    if (typeof draft.extra_json !== "string") draft.extra_json = "";
    return draft;
  }

  /** 当前模型命中的硬约束（由后端 params.model_rules 下发，前端不重复维护） */
  function modelRule() {
    const model = ($("#inpModel") && $("#inpModel").value || "").trim();
    if (!model) return null;
    for (const rule of (S.settings.model_rules || [])) {
      try { if (new RegExp(rule.pattern, "i").test(model)) return rule; } catch (e) { /* 忽略坏正则 */ }
    }
    return null;
  }

  function renderParams(pid) {
    const specs = presetOf(pid).param_specs || [];
    const vals = paramsOf(pid);
    const host = $("#paramGroups");

    const byGroup = {};
    specs.forEach((sp) => {
      const g = PARAM_GROUP_ORDER.includes(sp.group) ? sp.group : "sampling";
      (byGroup[g] = byGroup[g] || []).push(sp);
    });

    host.innerHTML = renderParamGroups(byGroup, vals);
    host.querySelectorAll("[data-pkey]").forEach((el) => {
      const key = el.dataset.pkey;
      const spec = specs.find((sp) => sp.key === key) || { kind: "text" };
      if (el.tagName === "SELECT") {
        el.addEventListener("change", () => {
          vals[key] = readParam(el, spec);
          paintEffective();
        });
      } else {
        el.addEventListener("input", () => {
          vals[key] = readParam(el, spec);
          paintParamValue(el);
          paintEffective();
        });
      }
    });

    const extra = $("#inpExtra");
    if (extra) extra.value = vals.extra_json || "";
    host.querySelectorAll("input[type='range']").forEach((r) => paintParamValue(r));

    applyModelRules();
    paintEffective();
  }

  function renderParamGroups(byGroup, vals) {
    return PARAM_GROUPS.filter(([g]) => byGroup[g]).map(([g, label]) => `
      <section class="param-group">
        <div class="param-group-title">${label}</div>
        <div class="param-grid">
          ${byGroup[g].map((sp) => paramField(sp, vals[sp.key])).join("")}
        </div>
      </section>`).join("");
  }

  function paramField(sp, value) {
    const hint = sp.hint ? `<span class="field-hint">${esc(sp.hint)}</span>` : "";
    if (sp.kind === "select") {
      const opts = sp.options || [];
      const hasBlank = opts.some((o) => o.value === "");
      const list = hasBlank ? opts : [{ value: "", label: "不发送" }].concat(opts);
      const html = list.map((o) =>
        `<option value="${esc(o.value)}"${String(value == null ? "" : value) === String(o.value) ? " selected" : ""}>${esc(o.label)}</option>`
      ).join("");
      return `<label class="field param" data-pwrap="${esc(sp.key)}">
        <span class="field-label">${esc(sp.label)}</span>
        <select class="param-select" data-pkey="${esc(sp.key)}">${html}</select>${hint}
      </label>`;
    }
    if (sp.kind === "stoplist") {
      return `<label class="field param" data-pwrap="${esc(sp.key)}">
        <span class="field-label">${esc(sp.label)}</span>
        <input type="text" data-pkey="${esc(sp.key)}" value="${esc(value || "")}" placeholder="留空表示不发送">${hint}
      </label>`;
    }
    if (sp.key === "temperature") {
      const v = value == null ? sp.default : value;
      return `<label class="field param" data-pwrap="${esc(sp.key)}">
        <span class="field-label">${esc(sp.label)} <b data-pval>${v}</b></span>
        <div class="param-range">
          <input type="range" data-pkey="${esc(sp.key)}" min="${sp.min}" max="${sp.max}"
                 step="${sp.step}" value="${v}">
        </div>${hint}
      </label>`;
    }
    const step = sp.kind === "int" ? 1 : (sp.step || 0.1);
    return `<label class="field param" data-pwrap="${esc(sp.key)}">
      <span class="field-label">${esc(sp.label)}</span>
      <input type="number" data-pkey="${esc(sp.key)}" min="${sp.min}" max="${sp.max}" step="${step}"
             value="${value == null ? "" : value}" placeholder="不发送">${hint}
    </label>`;
  }

  function readParam(el, spec) {
    if (spec.kind === "select") return el.value;
    if (spec.kind === "stoplist") return el.value.trim();
    if (el.value === "") return null;
    const num = spec.kind === "int" ? parseInt(el.value, 10) : Number(el.value);
    return Number.isFinite(num) ? num : null;
  }

  function paintParamValue(el) {
    if (el.type !== "range") return;
    const pct = ((Number(el.value) - Number(el.min)) / (Number(el.max) - Number(el.min))) * 100;
    el.style.background =
      `linear-gradient(90deg, var(--accent) 0%, var(--accent) ${pct}%, var(--line) ${pct}%)`;
    const wrap = el.closest("[data-pwrap]");
    const label = wrap && wrap.querySelector("[data-pval]");
    if (label) label.textContent = Number(el.value).toFixed(2).replace(/0$/, "");
  }

  /** 模型硬约束：禁用会被省略的参数，并提示被强制项 */
  function applyModelRules() {
    const rule = modelRule();
    const omit = new Set((rule && rule.omit) || []);
    const force = (rule && rule.force) || {};
    const notice = $("#paramNotice");
    if (rule && rule.notice) {
      notice.hidden = false;
      notice.innerHTML = `<b>该模型有硬性限制</b> · ${esc(rule.notice)}`;
    } else {
      notice.hidden = true;
      notice.innerHTML = "";
    }
    $$("#paramGroups [data-pwrap]").forEach((wrap) => {
      const key = wrap.dataset.pwrap;
      const off = omit.has(key);
      wrap.classList.toggle("is-off", off);
      const ctrl = wrap.querySelector("[data-pkey]");
      if (ctrl) ctrl.disabled = off;
      let tag = wrap.querySelector(".force-tag");
      if (key in force) {
        if (!tag) {
          tag = document.createElement("span");
          tag.className = "field-hint force-tag";
          wrap.appendChild(tag);
        }
        tag.textContent = `该模型强制为 ${force[key]}`;
      } else if (tag) {
        tag.remove();
      }
    });
  }

  /** 右侧「生效参数」：只列真正会发出去的字段 */
  function paintEffective() {
    const pid = S.provider;
    const specs = presetOf(pid).param_specs || [];
    const vals = paramsOf(pid);
    const rule = modelRule();
    const omit = new Set((rule && rule.omit) || []);
    const chips = [];
    specs.forEach((sp) => {
      const v = vals[sp.key];
      if (v === null || v === undefined || v === "" || omit.has(sp.key)) return;
      let text = v;
      if (sp.kind === "select") {
        const opt = (sp.options || []).find((o) => o.value === v);
        if (opt) text = opt.label;
        else if (v === "true" || v === "false") text = v === "true" ? "是" : "否";
      }
      chips.push(`<span class="eff-chip">${esc(sp.key)}=${esc(String(text))}</span>`);
    });
    if (vals.extra_json) chips.push('<span class="eff-chip">extra_json</span>');
    const box = $("#effSummary");
    if (box) box.innerHTML = chips.length ? chips.join("") : "<i>全部为默认值</i>";
    updateAdvBadge();
  }

  function updateAdvBadge() {
    const specs = presetOf(S.provider).param_specs || [];
    const vals = paramsOf(S.provider);
    let changed = 0;
    specs.forEach((sp) => {
      const cur = vals[sp.key];
      if (String(cur == null ? "" : cur) !== String(sp.default == null ? "" : sp.default)) changed += 1;
    });
    if (vals.extra_json) changed += 1;
    const badge = $("#advBadge");
    if (badge) badge.textContent = changed ? `已改 ${changed} 项` : `${specs.length + 1} 项可调`;
  }

  function renderModelChips(models) {
    const box = $("#modelChips");
    if (!box) return;
    box.innerHTML = models.map((m) =>
      `<button class="model-chip-btn" data-model="${esc(m)}" title="使用 ${esc(m)}">${esc(m)}</button>`
    ).join("");
    box.querySelectorAll(".model-chip-btn").forEach((b) => {
      b.classList.toggle("on", b.dataset.model === $("#inpModel").value.trim());
      b.addEventListener("click", () => {
        $("#inpModel").value = b.dataset.model;
        box.querySelectorAll(".model-chip-btn").forEach((x) => x.classList.toggle("on", x === b));
        paintEndpoint();
      });
    });
  }

  /** 与后端 _endpoint_candidates 同规则，只为「让你看见实际请求到哪」 */
  function primaryEndpoint(base) {
    const b = String(base || "").trim().replace(/\/+$/, "");
    if (!b) return "";
    if (/\/chat\/completions$/i.test(b)) return b;
    const versioned = /\/v\d+(\.\d+)?$/i.test(b) || b.includes("/compatible-mode") || b.includes("/paas/");
    return b + "/chat/completions";   // 与后端一致：先按你写的调，失败再自动补 /v1
  }

  function paintEndpoint() {
    const el = $("#endpointHint");
    if (!el) return;
    const url = primaryEndpoint($("#inpBase").value);
    el.textContent = url ? `实际请求：${url}` : "";
  }

  /** 侧边栏版本行：只显示版本号（如 beta 0.2.0），不再跟「便携版 / 开发版」后缀 */
  function paintVersion() {
    const label = (S.app && S.app.label) || "beta 0.2.0";
    const el = $("#verLine");
    if (el) el.textContent = label;
  }

  function fillSettings() {
    if (!S.settings) return;
    const s = S.settings;
    S.provider = s.active_provider || "deepseek";
    renderProviders();
    fillProviderFields(S.provider);
    if (!s.params) s.params = {};
    $("#inpTimeout").value = s.timeout || 90;
    $("#swJson").checked = !!s.structured_output;
    applyTheme(s.theme, s.accent, s.reduce_motion);
    const label = (S.app && S.app.label) || "beta 0.2.0";
    $("#aboutVer").textContent = label;
    $("#aboutData").textContent = (S.paths && S.paths.data) || "—";
    $("#aboutMode").textContent = (S.app && S.app.frozen) ? "portable" : "dev";
    $("#aboutData").title = (S.paths && S.paths.data) || "";
    $("#aboutLicense").textContent = (S.app && S.app.license) || "AGPL-3.0-or-later";
    const repo = (S.app && S.app.repo) || "";
    const repoEl = $("#aboutRepo");
    repoEl.textContent = repo ? repo.replace(/^https?:\/\//, "") : "—";
    repoEl.title = repo ? "点击在浏览器中打开" : "未配置项目主页";
    repoEl.classList.toggle("is-link", !!repo);
    paintVersion();
  }

  $("#inpKey").addEventListener("input", () => { S.keyDirty = true; });
  $("#inpBase").addEventListener("input", paintEndpoint);
  $("#inpModel").addEventListener("input", () => {
    $$("#modelChips .model-chip-btn").forEach((b) =>
      b.classList.toggle("on", b.dataset.model === $("#inpModel").value.trim()));
    applyModelRules();
    paintEffective();
  });

  // ?adv=1 直接展开高级参数（自动化截图与回归用）
  if (new URLSearchParams(location.search).has("adv")) {
    const advBody = $("#advBody");
    if (advBody) {
      advBody.hidden = false;
      $("#btnAdv").setAttribute("aria-expanded", "true");
      // 截图 / 回归时把高级参数滚进视野，不然截到的是折叠状态
      setTimeout(() => {
        const block = $("#advBlock");
        const host = $("#viewHost");
        if (!block || !host) return;
        // 这里必须关掉 smooth：无头截图不会等平滑滚动动画走完
        const b = block.getBoundingClientRect(), h = host.getBoundingClientRect();
        if (b.top > h.bottom - 40) {             // 已经露头就别滚
          const prev = host.style.scrollBehavior;
          host.style.scrollBehavior = "auto";
          host.scrollTop = block.offsetTop - 6;
          host.style.scrollBehavior = prev;
        }
      }, 450);
    }
  }

  $("#btnAdv").addEventListener("click", () => {
    const body = $("#advBody");
    const open = body.hidden;
    body.hidden = !open;
    $("#btnAdv").setAttribute("aria-expanded", open ? "true" : "false");
  });

  $("#inpExtra").addEventListener("input", () => {
    const box = $("#inpExtra");
    const text = box.value.trim();
    const draft = paramsOf(S.provider);
    if (!text) {
      box.classList.remove("bad");
      draft.extra_json = "";
      paintEffective();
      return;
    }
    try {
      const obj = JSON.parse(text);
      if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
        throw new Error("must be object");
      }
      box.classList.remove("bad");
      draft.extra_json = text;
      $("#extraHint").textContent = "JSON 合法";
      $("#extraHint").classList.remove("bad-hint");
    } catch (e) {
      box.classList.add("bad");
      $("#extraHint").textContent = "JSON 不合法，保存时会被忽略";
    }
    paintEffective();
  });

  $("#btnResetParams").addEventListener("click", async () => {
    const pid = S.provider;
    const draft = { extra_json: "" };
    (presetOf(pid).param_specs || []).forEach((sp) => { draft[sp.key] = sp.default; });
    S.settings.params[pid] = draft;
    renderParams(pid);
    try {
      const res = await api("/api/settings", { provider: pid, reset_params: true });
      S.settings = res.settings;
      fillSettings();
      toast("已恢复该服务商的默认参数", { kind: "ok" });
    } catch (err) {
      toast(err.message, { kind: "bad" });
    }
  });

  $("#btnToggleKey").addEventListener("click", () => {
    const inp = $("#inpKey");
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    $("#btnToggleKey").innerHTML = `<svg class="ico"><use href="#i-${show ? "eye-off" : "eye"}"/></svg>`;
  });

  function collectAI() {
    const body = {
      provider: S.provider,
      active_provider: S.provider,
      base_url: $("#inpBase").value.trim(),
      model: $("#inpModel").value.trim(),
      params: paramsOf(S.provider),
      // 一并提交其它服务商的草稿：切换过服务商也不会丢掉改动
      params_map: S.settings.params || {},
      timeout: Number($("#inpTimeout").value) || 90,
      structured_output: $("#swJson").checked,
    };
    const key = $("#inpKey").value.trim();
    if (key) body.api_key = key;
    else if (S.keyDirty) body.api_key = "";
    return body;
  }

  function baseUrlProblem() {
    const v = $("#inpBase").value.trim();
    if (!v) return "请填写 Base URL（例如 https://api.deepseek.com）";
    if (!/^https?:\/\//i.test(v)) return "Base URL 需以 http:// 或 https:// 开头";
    if (!$("#inpModel").value.trim()) return "请填写模型名（可点下方候选切换）";
    return "";
  }

  $("#btnSaveAI").addEventListener("click", async () => {
    const btn = $("#btnSaveAI");
    btn.disabled = true;
    try {
      const res = await api("/api/settings", collectAI());
      S.settings = res.settings;
      fillSettings();
      refreshModelChip();
      toast("AI 配置已保存", { kind: "ok" });
    } catch (err) {
      toast(err.message, { kind: "bad", title: "保存失败" });
    } finally { btn.disabled = false; }
  });

  $("#btnTest").addEventListener("click", async () => {
    const btn = $("#btnTest");
    const out = $("#testResult");
    const problem = baseUrlProblem();
    if (problem) {
      out.className = "test-result bad";
      out.textContent = problem;
      return;
    }
    const body = {
      provider: S.provider,
      base_url: $("#inpBase").value.trim(),
      model: $("#inpModel").value.trim(),
      params: paramsOf(S.provider),
    };
    const key = $("#inpKey").value.trim();
    if (key) body.api_key = key;
    btn.disabled = true;
    out.className = "test-result busy";
    out.textContent = "正在连接…";
    try {
      const res = await api("/api/ai/test", body);
      out.className = "test-result " + (res.ok ? "ok" : "bad");
      out.textContent = res.message;
      if (res.ok && res.endpoint) {
        const el = $("#endpointHint");
        if (el) el.textContent = `实际请求：${res.endpoint}`;
      }
      toast(res.ok ? `连接正常（${res.latency_ms} ms）` : res.message,
        { kind: res.ok ? "ok" : "bad", title: res.ok ? "测试通过" : "测试失败" });
    } catch (err) {
      out.className = "test-result bad";
      out.textContent = err.message;
    } finally { btn.disabled = false; }
  });

  $$("#themeCards .theme-card").forEach((card) => {
    card.addEventListener("click", () => {
      const pref = card.dataset.theme;
      if (S.settings) S.settings.theme = pref;
      applyTheme(pref, (S.settings && S.settings.accent) || "violet");
      api("/api/settings", { theme: pref }).catch(() => {});
    });
  });

  $$("#accentRow .accent-dot").forEach((dot) => {
    dot.addEventListener("click", () => {
      const acc = dot.dataset.accent;
      if (S.settings) S.settings.accent = acc;
      applyTheme((S.settings && S.settings.theme) || "light", acc);
      api("/api/settings", { accent: acc }).catch(() => {});
    });
  });

  $("#btnOpenData").addEventListener("click", () => {
    api("/api/open-folder", { which: "data" }).catch((e) => toast(e.message, { kind: "bad" }));
  });
  $("#btnOpenExports").addEventListener("click", () => {
    api("/api/open-folder", { which: "exports" }).catch((e) => toast(e.message, { kind: "bad" }));
  });

  const QUICK_HTML = `
    <div class="qs">
      <p class="qs-lead">从零到一张能导进 Anki 的卡片，一共 5 步。左侧导航随时可以跳回对应页面。
        「卡片制作」一页既能手写，也能让 AI 帮你写。</p>

      <div class="qs-step"><span class="qs-num">1</span><div class="qs-body">
        <p class="qs-title">配置 AI（只需一次；也可以完全不用）</p>
        <p class="qs-desc">「设置 → AI 模型」选服务商（推荐 DeepSeek），粘贴 API Key，点「测试连接」看到绿色即通。
          Key 在服务商控制台的 API Keys 页创建，只存在本机（DPAPI 加密）。
          不想配模型也行：卡面上点着写，一样能制卡、导出。</p></div></div>

      <div class="qs-step"><span class="qs-num">2</span><div class="qs-body">
        <p class="qs-title">在「卡片制作」选类别，把内容交给 AI</p>
        <p class="qs-desc">左上角选「单词 / 词组 / 好句」，在下方输入框里写内容或粘贴零散资料，点「提交」。
          卡片还是空白时，提交就是<b>制卡</b>：AI 只补你没写的字段，<b>你写的解释原样保留</b>。
          <b>一次只放一个主体</b>，放多个会弹窗提醒你拆开。</p></div></div>

      <div class="qs-step"><span class="qs-num">3</span><div class="qs-body">
        <p class="qs-title">在卡片上直接改（正反面都能改）</p>
        <p class="qs-desc">正面是主体，点一下直接改；改完背面和卡片名称会跟着变。背面：点文字即可编辑；
          鼠标移到义项 / 例句上，右上角浮出红色 <b>×</b>；义项下方圆形 <b>+</b> 新增一条解释；
          例句卡里也能加/删整对例句。<br>
          选中例句或例句翻译里的字，按 <b>Ctrl+U</b> 可以加下划线标注（再按一次取消）。<br>
          调顺序用拖拽：按住义项卡的<b>空白处</b>上下拖；按住例句卡空白处拖，只在该义项内部换位。<br>
          改错了点右上「撤销修改」。</p></div></div>

      <div class="qs-step"><span class="qs-num">4</span><div class="qs-body">
        <p class="qs-title">卡上有内容了，同一个输入框就变成「微调」</p>
        <p class="qs-desc">卡片不是空白时，在下方输入框写意见（例如「换一个更生活的例句」），点「提交」，
          AI 只改你要求的地方，其余字段逐字保留。</p></div></div>

      <div class="qs-step"><span class="qs-num">5</span><div class="qs-body">
        <p class="qs-title">存入卡片库 → 导出 CSV → 导入 Anki</p>
        <p class="qs-desc">确认无误点「导入卡片库」（成功后自动开下一张空白卡）；到「卡片库」
          勾选卡片 →「导出卡片为 CSV」，文件在 <code>data/exports</code>。
          卡片库里的名称可以直接点进去改，改完点「保存修改」。<br>
          Anki → 文件 → 导入 → 选 CSV；笔记类型 <b>Basic（基础）</b>，字段分隔符 <b>逗号</b>，
          <b>务必勾选「允许 HTML 字段」</b>。卡片样式全部内联，换电脑也不掉样式。</p></div></div>

      <div class="qs-warn"><p class="qs-sub">三个最容易踩的坑</p>
        <ul>
          <li>一次粘了多个单词 / 句子 → 会弹窗提醒，拆成多条分别制卡。</li>
          <li>自己写的个性化解释没被补词性 / 例句 → 这是故意的（避免编造），需要就手动加。</li>
          <li>整页不滚动；卡片太长时鼠标放在卡片上滚轮，只在卡片内部滚。</li>
        </ul></div>
    </div>`;
  function markQuickSeen() {
    if (S.settings && S.settings.quick_start_seen) return;
    if (S.settings) S.settings.quick_start_seen = true;
    api("/api/settings", { quick_start_seen: true }).catch(() => { /* 忽略：下次再弹一次也无妨 */ });
  }
  function showQuickStart() {
    modal({ title: "快速上手", body: QUICK_HTML, onClose: markQuickSeen,
            actions: [{ label: "去配置 AI", onClick: () => go("settings") },
                      { label: "知道了", kind: "primary" }] });
  }
  $("#btnGuide").addEventListener("click", showQuickStart);
  $("#btnGuideIn").addEventListener("click", showQuickStart);

  /* 左下角帮助卡：收起后只剩圆形「？」图标，点它重新展开；状态记在数据目录里 */
  function setHelpMin(min, persist) {
    const card = $("#helpCard");
    card.classList.toggle("is-min", !!min);
    card.setAttribute("aria-expanded", min ? "false" : "true");
    if (min) card.setAttribute("role", "button");
    else card.removeAttribute("role");
    if (S.settings) S.settings.help_min = !!min;
    if (persist) api("/api/settings", { help_min: !!min }).catch(() => { /* 记不住也只是下次还原样展开 */ });
  }
  $("#btnHelpMin").addEventListener("click", (e) => { e.stopPropagation(); setHelpMin(true, true); });
  $("#helpCard").addEventListener("click", () => {
    if ($("#helpCard").classList.contains("is-min")) setHelpMin(false, true);
  });
  $("#modelChip").addEventListener("click", () => go("settings"));

  /* ------------------------------------------------------------ 更新记录 */
  function renderChangelog(data) {
    const cur = data.current || {};
    const items = (data.releases || []).map((rel) => {
      const isNow = rel.version === cur.version;
      const groups = (rel.groups || []).map((g) => `
        <p class="cl-group-title">${esc(g.name)}</p>
        <ul class="cl-list">${g.items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`).join("");
      return `<div class="cl-item ${isNow ? "current" : ""}">
        <div class="cl-head">
          <span class="cl-ver">${esc(rel.version)}</span>
          <span class="cl-tag">${esc(rel.channel || "beta")}</span>
          ${isNow ? '<span class="cl-now">当前版本</span>' : ""}
          <span class="cl-date">${esc(rel.date || "")}</span>
        </div>
        <p class="cl-title">${esc(rel.title || "")}</p>
        ${rel.summary ? `<p class="cl-sum">${esc(rel.summary)}</p>` : ""}
        ${groups}
      </div>`;
    }).join("");
    return `<div class="cl">${items}
      <p class="cl-foot">更新记录随程序一起保存；开发包内的 CHANGELOG.md 与这里同源。</p></div>`;
  }

  async function showChangelog() {
    let data = S.changelog;
    if (!data) {
      try {
        data = await api("/api/changelog");
        S.changelog = data;
      } catch (err) {
        toast(err.message, { kind: "bad", title: "读取更新记录失败" });
        return;
      }
    }
    modal({ title: "更新记录", body: renderChangelog(data), actions: [{ label: "知道了", kind: "primary" }] });
  }
  $("#btnChangelog").addEventListener("click", showChangelog);

  /* ------------------------------------------------------------ 许可与主页 */
  function copyText(text) {
    const fallback = () => {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.cssText = "position:fixed;left:-9999px;top:0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        toast("地址已复制", { kind: "ok" });
      } catch (e) {
        toast(text, { icon: "info", title: "请手动复制" });
      }
      ta.remove();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("地址已复制", { kind: "ok" })).catch(fallback);
    } else {
      fallback();
    }
  }

  function repoUrl() {
    return (S.app && S.app.repo) || "";
  }

  function openRepo(url) {
    const target = url || repoUrl();
    if (!target) {
      toast("这一版没有配置项目主页", { kind: "bad" });
      return;
    }
    api("/api/open-url", { url: target })
      .then(() => toast("已在浏览器中打开项目主页", { kind: "ok" }))
      .catch((err) => modal({
        title: "打开失败",
        body: `<p class="quote bad">${esc(err.message)}</p>`,
        actions: url ? [{ label: "关闭" }] : [
          { label: "关闭" },
          { label: "复制地址", onClick: () => copyText(target) },
        ],
      }));
  }

  function showLicense() {
    const lic = (S.app && S.app.license) || "AGPL-3.0-or-later";
    const repo = repoUrl();
    modal({
      title: "许可信息",
      body: `
        <p class="qs-lead"><b>${esc((S.app && S.app.name) || "英语快卡")}
          ${esc((S.app && S.app.en_name) || "CardLightning")}</b> 以
          <b>GNU AGPL-3.0-or-later</b> 发布，采用「AGPL + 商业授权」双许可。</p>

        <div class="qs-step"><span class="qs-num">1</span><div class="qs-body">
          <p class="qs-title">个人、学习与教学</p>
          <p class="qs-desc">可自由运行、修改和分发。分发（含修改后的版本）时须保留版权与许可声明，
            并以同一许可公开完整源码。</p></div></div>

        <div class="qs-step"><span class="qs-num">2</span><div class="qs-body">
          <p class="qs-title">商业与闭源使用</p>
          <p class="qs-desc">若要在闭源产品或商业服务中使用而不公开源码，需另行取得商业授权。</p></div></div>

        <div class="qs-step"><span class="qs-num">3</span><div class="qs-body">
          <p class="qs-title">第三方组件</p>
          <p class="qs-desc">程序用到 Python、pywebview、pythonnet、clr-loader、PyInstaller 等组件，
            各自的许可原文见程序目录下的 <code>第三方许可.txt</code>。</p></div></div>

        <div class="qs-step"><span class="qs-num">4</span><div class="qs-body">
          <p class="qs-title">许可全文</p>
          <p class="qs-desc">本项目 <code>${esc(lic)}</code> 的完整文本见程序目录下的
            <code>LICENSE.txt</code>。${repo ? `源码与问题反馈：<code>${esc(repo)}</code>` : ""}</p></div></div>
      `,
      actions: [
        { label: "关闭" },
        ...(repo ? [{ label: "打开项目主页", kind: "primary", onClick: () => openRepo() }] : []),
      ],
    });
  }

  $("#btnLicense").addEventListener("click", showLicense);
  $("#btnRepo").addEventListener("click", () => openRepo());
  $("#aboutRepo").addEventListener("click", () => { if ($("#aboutRepo").classList.contains("is-link")) openRepo(); });

  /* ------------------------------------------------------------ 启动 */
  let booted = false;
  async function boot() {
    if (booted) return;
    booted = true;
    let state = window.__BOOT_STATE__ || null;
    for (let attempt = 0; attempt < 3 && !state; attempt++) {
      try {
        state = await api("/api/state");
      } catch (err) {
        if (attempt === 2) { toast(err.message, { kind: "bad", title: "初始化失败" }); }
        else await new Promise((r) => setTimeout(r, 350));
      }
    }
    if (state) {
      try {
        S.settings = state.settings;
        S.app = state.app;
        S.stats = state.stats;
        S.paths = state.paths;
        S.limits = state.limits || S.limits;
        applyTheme(S.settings.theme, S.settings.accent, S.settings.reduce_motion);
        refreshModelChip();
        refreshStats();
        paintVersion();
        if (S.settings.help_min) setHelpMin(true, false);
      } catch (err) {
        toast(err.message, { kind: "bad", title: "初始化失败" });
      }
    }
    go("create");
    setType(S.type || "word");
    layoutSeg();
    setTimeout(layoutSeg, 120);
    setTimeout(layoutSeg, 600);
    if (window.__BOOT_DEMO__) {
      applyDraft(window.__BOOT_DEMO__, window.__BOOT_DEMO__.type || "word");
      return;
    }
    // ?changelog=1 直接弹出更新记录（自动化截图与回归用）
    const qs = new URLSearchParams(location.search);
    if (qs.has("changelog")) {
      setTimeout(showChangelog, 260);
    }
    if (qs.has("quick")) setTimeout(showQuickStart, 300);
    // 首次启动自动弹一次「快速上手」；截图/回归模式不弹，免得遮住界面
    const automate = qs.has("nomotion") || qs.has("diag");
    if (!automate && S.settings && !S.settings.quick_start_seen) {
      setTimeout(showQuickStart, 800);
    }
    // 旧链接里可能还留着 #manual / #preview，统一落到卡片制作
    const hash = (location.hash || "").replace("#", "");
    if (hash === "manual" || hash === "preview") go("create");
    else if (PAGE_META[hash]) go(hash);
    if (!hasModel()) {
      setTimeout(() => {
        toast("还没配置 AI 模型：可以先在卡面上手写，或去「设置」填好 API Key 再用 AI 制卡", {
          duration: 6000, icon: "bolt", title: "提示",
          action: { label: "去设置", onClick: () => go("settings") },
        });
      }, 700);
    }
  }

  /**
   * ?verify=1：自动走一遍「载入卡片 → 切到卡片库 → 切到设置 → 点回卡片制作」，
   * 把导航结果一并写进 diag.log，用于回归「切页不丢卡」。
   */
  async function runFlowCheck() {
    const out = {};
    try {
      applyDraft(await api("/api/demo?type=word"), "word");
      out.afterDraft = { page: S.page, hasCard: !!S.draft };
      go("library");
      out.afterLibrary = { page: S.page };
      go("settings");
      out.afterSettings = { page: S.page };
      openCreate();
      out.afterBack = {
        page: S.page,
        previewActive: document.querySelector("#view-preview").classList.contains("active"),
        frontLoaded: !!document.querySelector("#frontPaper .card-shell"),
        backRendered: !!document.querySelector("#backPaper .card-shell"),
        backFields: document.querySelectorAll("#backPaper .edit-field").length,
        backSenses: document.querySelectorAll("#backPaper .sense-wrap").length,
        undoDisabled: document.querySelector("#btnReset").disabled,
        imported: S.imported,
        keptCard: (S.draft && S.draft.payload.headword) || "",
      };
      // 空白卡：提交应当是「制卡」，不是「微调」
      out.blankDetect = { blankNow: isBlankCard() };
      await loadBlank("word", { silent: true });
      out.blankAfterNew = isBlankCard();
      // 新建后切走再回来，卡还在（不会被重置成空）
      go("library");
      go("create");
      out.backFromLibrary = { page: S.page, hasCard: !!S.draft };
    } catch (err) {
      out.error = String(err && err.message ? err.message : err);
    }
    return out;
  }

  /**
   * ?verify=edit：用真实 DOM 事件把「背面编辑」走一遍（改字、加条、加例句、删、撤销），
   * 结果写进 diag.log。不是单元测试的替代，而是确认事件委托、数据回写、撤销栈真的接上了。
   */
  async function runEditCheck() {
    const out = {};
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const q = (sel) => backPaper.querySelector(sel);
    const type = async (node, text) => {
      node.focus();
      node.textContent = text;
      node.dispatchEvent(new Event("input", { bubbles: true }));
      node.blur();
      await wait(60);
    };
    try {
      applyDraft(await api("/api/demo?type=word"), "word");
      await wait(120);
      out.start = { senses: S.draft.payload.senses.length,
                    fields: backPaper.querySelectorAll(".edit-field").length,
                    ghost: backPaper.querySelectorAll(".ghost-chip").length };

      // ① 改释义（直接点击卡片内部编辑）
      const meaning = q('[data-si="0"][data-field="meaning"]:not([data-ei])');
      await type(meaning, "自定义释义");
      out.editMeaning = S.draft.payload.senses[0].meaning;

      // ② 清空音标 → 失焦后应回退成「+ 音标」占位
      const phon = q('[data-si="1"][data-field="phonetic"]');
      await type(phon, "");
      await wait(320);
      out.ghostAfterClear = !!q('.ghost-chip[data-si="1"][data-field="phonetic"]');

      // ③ 新增副键
      backPaper.querySelector(".add-sense").click();
      await wait(240);
      out.afterAddSense = S.draft.payload.senses.length;

      // ④ 点占位词性 → 变成可编辑，填入 n.
      const ghostPos = q('.ghost-chip[data-field="pos"]');
      if (ghostPos) ghostPos.click();
      await wait(60);
      const lastSi = S.draft.payload.senses.length - 1;
      const posField = q(`[data-si="${lastSi}"][data-field="pos"]:not([data-ei])`);
      if (posField) await type(posField, "n.");
      out.newPos = S.draft.payload.senses[lastSi] && S.draft.payload.senses[lastSi].pos;

      // ⑤ 新增一对例句
      q('.sense-wrap[data-si="0"] .add-ex').click();
      await wait(240);
      const exCount = S.draft.payload.senses[0].examples.length;
      out.afterAddEx = exCount;
      const exSi = 0, exEi = exCount - 1;
      const en = q(`[data-si="${exSi}"][data-ei="${exEi}"][data-field="en"]`);
      const zh = q(`[data-si="${exSi}"][data-ei="${exEi}"][data-field="zh"]`);
      if (en) await type(en, "He is resilient.");
      if (zh) await type(zh, "他很有韧性。");
      out.newExample = S.draft.payload.senses[0].examples[exEi];

      // ⑥ 删掉刚加的例句
      const exDel = q(`.ex-wrap[data-si="0"][data-ei="${exEi}"] .card-del`);
      if (exDel) exDel.click();
      await wait(240);
      out.afterDelEx = S.draft.payload.senses[0].examples.length;

      // ⑦ 删掉刚加的副键
      const senseDel = q(`.sense-wrap[data-si="${lastSi}"] > .card-del`);
      if (senseDel) senseDel.click();
      await wait(240);
      out.afterDelSense = S.draft.payload.senses.length;

      // ⑧ 撤销两步，应回到「自定义释义」但音标仍在的状态
      out.undoBefore = { rev: S.rev, stack: S.undo.length, disabled: $("#btnReset").disabled };
      $("#btnReset").click();
      await wait(320);
      $("#btnReset").click();
      await wait(320);
      out.undoAfter = { rev: S.rev, stack: S.undo.length, meaning: S.draft.payload.senses[0].meaning };

      // ⑨ 编辑后导出的 HTML 必须仍然来自 renderer（不含编辑控件）
      const back = S.draft.docs.back;
      out.exportClean = {
        hasDeleteBtn: back.includes("card-del"),
        hasGhost: back.includes("ghost-chip"),
        hasAdd: back.includes("add-sense"),
        singleLine: !back.includes("\n"),
      };
    } catch (err) {
      out.error = String(err && err.message ? err.message : err);
    }
    return out;
  }

  /** ?verify=multi：验证「一次只能一个主体」的弹窗（同行用分号分隔也要能拦住）。 */
  async function runMultiCheck() {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const out = {};
    try {
      await loadBlank("word", { silent: true });
      refineInput.value = "happy 高兴; sad 难过";
      S.dockText.create = refineInput.value;
      await doDraft();
      await wait(260);
      const body = $("#modalBody");
      out.modalOpen = !$("#modalRoot").hidden;
      out.title = $("#modalTitle").textContent;
      out.hasEntries = body.textContent.includes("happy") && body.textContent.includes("sad");
      out.buttons = $$("#modalFoot .btn").map((b) => b.textContent.trim());
      out.page = S.page;
    } catch (err) {
      out.error = String(err && err.message ? err.message : err);
    }
    return out;
  }

  if (new URLSearchParams(location.search).has("diag")) {
    window.__errs = [];
    window.addEventListener("error", (e) => window.__errs.push(String(e.message)));
    window.addEventListener("unhandledrejection", (e) => window.__errs.push("rej:" + String(e.reason)));
    setTimeout(async () => {
      const verify = new URLSearchParams(location.search).get("verify");
      if (verify === "multi") {
        window.__flow = await runMultiCheck();
      } else if (verify === "edit") {
        window.__flow = await runEditCheck();
      } else if (verify) {
        window.__flow = await runFlowCheck();
      }
      const cs = (el) => {
        if (!el) return null;
        const s = getComputedStyle(el);
        return { opacity: s.opacity, display: s.display, animation: s.animationName + "/" + s.animationFillMode + "/" + s.animationPlayState, transform: s.transform, cls: el.className };
      };
      const payload = {
        theme: document.documentElement.dataset.theme,
        viewport: { w: window.innerWidth, h: window.innerHeight, dpr: window.devicePixelRatio,
                    bodyH: document.body.getBoundingClientRect().height,
                    appH: (document.querySelector(".app") || {}).clientHeight },
        views: Array.from(document.querySelectorAll(".view")).map((v) => ({ id: v.id, cls: v.className, cs: cs(v) })),
        nav: Array.from(document.querySelectorAll(".nav-item")).map((n) => n.className),
        panel: cs(document.querySelector("#view-settings .panel")),
        main: cs(document.querySelector(".main")),
        host: cs(document.querySelector("#viewHost")),
        toast: cs(document.querySelector(".toast")),
        errs: window.__errs,
        flow: window.__flow || null,
        stateLoaded: !!S.settings,
        stateKeys: S.settings ? Object.keys(S.settings) : null,
        providerCards: document.querySelectorAll("#providerGrid .provider-card").length,
        hostLocked: document.querySelector("#viewHost").classList.contains("is-locked"),
        hostScrollable: (() => {
          const h = document.querySelector("#viewHost");
          return { clientH: h.clientHeight, scrollH: h.scrollHeight, overflow: getComputedStyle(h).overflowY };
        })(),
        frames: (() => {
          const front = document.querySelector("#frontPaper");
          const frontCenter = front && front.querySelector(".front-center");
          const frontShell = front && front.querySelector(".card-shell");
          const paper = document.querySelector("#backPaper");
          const paperShell = paper && paper.querySelector(".card-shell");
          return [
            { sel: "#frontPaper", clientH: front ? front.clientHeight : null,
              centerH: frontCenter ? frontCenter.clientHeight : null,
              shellH: frontShell ? Math.round(frontShell.getBoundingClientRect().height) : null,
              overflowY: front ? getComputedStyle(front).overflowY : null,
              justify: frontCenter ? getComputedStyle(frontCenter).justifyContent : null },
            { sel: "#backPaper", clientH: paper ? paper.clientHeight : null,
              shellH: paperShell ? Math.round(paperShell.getBoundingClientRect().height) : null,
              overflowY: paper ? getComputedStyle(paper).overflowY : null },
          ];
        })(),
        rects: ["#view-settings .panel", "#advBody", "#paramNotice", "#effSummary", ".view-host"].map((sel) => {
          const el = document.querySelector(sel);
          if (!el) return { sel, missing: true };
          const r = el.getBoundingClientRect();
          const cs = getComputedStyle(el);
          return { sel, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width),
                   h: Math.round(r.height), sw: el.scrollWidth, ws: cs.whiteSpace,
                   parentW: el.parentElement ? Math.round(el.parentElement.getBoundingClientRect().width) : 0 };
        }),
      };
      fetch("/api/diag", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    }, 1500);
  }

  document.addEventListener("DOMContentLoaded", boot);
  if (document.readyState !== "loading") boot();
})();
