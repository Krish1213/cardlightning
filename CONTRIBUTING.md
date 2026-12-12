# 参与贡献

谢谢你愿意改进「英语快卡」。这份文档写给第一次提 PR 的人，跟着做就行。

## 先聊聊，再动手

比较大的改动（改渲染结构、改数据结构、换打包方式）**请先开 issue 说明想法**，
避免你写了很久最后方向不一致。小修小补（错别字、文档、明确的 bug）直接提 PR 即可。

## 环境准备

需要 **Windows 10/11 + Python 3.13**（项目的窗口层依赖 pywebview / pythonnet，只支持 Windows）。

```bash
git clone <你的 fork 地址>
cd 英语快卡

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python run_cardlightning.py                 # 启动（源码模式）
python -m unittest discover -s tests -t tests -v   # 跑测试，必须全绿
```

开发者文档从 `docs/dev/00-开发者入口.md` 开始读；架构、数据规范、接口、渲染规范、打包流程都在 `docs/dev/`。

## 提交前自查

- [ ] `python -m unittest discover -s tests -t tests` 全绿（当前 233 条）
- [ ] 改了卡片结构 / 渲染 → 同步 `tests/test_faithful.py`（它用 Python 复刻前端拼装，逐字符比对导出 HTML）
- [ ] 改了 `_meta` / 提示词 → 同步 `docs/dev/05-AI提示词与容错.md` 与相关单测
- [ ] 改了 `.bat` 生成逻辑 → 确认仍是 **GBK + CRLF**（`tests/test_build_bat.py` 会拦）
- [ ] 界面上有可见变化 → 重拍 `docs/dev/baseline/` 的基线图
- [ ] 不要把 `data/`、`dist/`、`release/`、`.workbuddy/` 提交进来（`.gitignore` 已覆盖，别用 `git add -f` 绕过）

## 代码风格

- Python 只用标准库（运行期零第三方依赖是刻意设计），构建期依赖见 `requirements.txt`。
- 注释、文档、界面文案统一用中文；变量名用英文。
- 不要引入前端框架 / CDN / 网络字体：界面全部手写，离线可用。
- 「AI 不编造、结构由代码固定」是这个项目的底线：不要为了"卡片更完整"而放宽例句、音标、词性的校验。

## PR 要求

1. 一个 PR 一件事，标题写清楚做了什么（例：`fix: 短语动词例句被误删`）。
2. 描述里写：复现步骤 / 改了什么 / 怎么验证（贴命令或截图）。
3. 涉及界面的改动请附一张截图（浅色即可）。

## 许可证

本项目以 **AGPL-3.0-or-later** 发布。你提交的代码默认按同一许可证授权（inbound = outbound），
不需要签 CLA。提交即表示你确认这些代码由你原创、或你有权按 AGPL 授权。

## 行为准则

参与讨论与提交即表示同意遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
