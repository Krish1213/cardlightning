# 英语快卡 CardLightning

[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.13-3776ab.svg)](requirements.txt)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4.svg)](#系统要求)
[![Tests](https://img.shields.io/badge/tests-183%20passed-brightgreen.svg)](tests)

把**单词 / 词组 / 好句**随手粘进来，AI 整理成标准数据，用**确定性代码**渲染成统一格式的 Anki 卡片，再一键导出 CSV 批量导入 Anki。

> AI 只负责「理解与补全」，卡片的**结构、样式、排序全部由本地代码固定** —— 所以同一张卡片在软件里的预览、导出的 CSV、Anki 里的呈现，三者逐字符一致。

当前版本：**beta 0.1.0** · [下载最新版](../../releases/latest) · [更新记录](CHANGELOG.md)

![卡片预览](docs/screenshots/02-preview.png)

---

## 亮点

| 能力 | 说明 |
| --- | --- |
| 免安装 | 解压即用，双击 `英语快卡.exe`，无需装 Python / Node / 数据库 |
| 自带体检 | 分发给别人时先跑 `检查运行环境.bat`：自动补装 WebView2、查目录写入权限 |
| 真便携 | 卡片库 `data/cards.db`、配置、导出文件全部跟着文件夹走，拷到 U 盘即带走 |
| AI 可换 | 内置 DeepSeek / OpenAI / 通义千问 / 智谱 GLM / Kimi / Ollama，外加任意自定义 OpenAI 兼容网关 |
| 忠实优先 | 你录入的字段原样保留，AI 只补空缺，不擅自改写 |
| 可微调 | 对卡片内容提意见 → AI 改数据 → 同页刷新；支持逐级撤销；结构与样式被锁死 |
| 可手改 | 卡片背面点开就能改：解释、词性、音标、例句成对增删；改动不进导出 HTML，格式不变 |
| 不编造 | 你写的个性化解释查不到词典依据时，AI 只保留原话，不硬凑词性和例句 |
| 不丢卡 | 生成卡片后切到别的页面再回来，卡片预览与微调记录原样还在 |
| 效果一致 | 预览与 CSV 共用同一个渲染器，导入 Anki 后长得一模一样 |
| Key 加密 | API Key 用 Windows DPAPI 加密，仅本机可解，换机即失效 |

## 界面

| 制卡 | 卡片库 |
| --- | --- |
| ![制卡](docs/screenshots/01-compose.png) | ![卡片库](docs/screenshots/03-library.png) |

| 设置（浅色） | 设置（深色，含模型硬约束提示） |
| --- | --- |
| ![设置](docs/screenshots/04-settings.png) | ![深色设置](docs/screenshots/05-settings-dark.png) |

## 系统要求

- Windows 10 / 11（依赖 WebView2，Win11 自带；Win10 一般随 Edge 存在，缺失时用 `检查运行环境.bat` 自动装）
- 不需要装 Python / Node / 数据库；不需要联网也能用（AI 功能除外，可接本地 Ollama 完全离线）

## 快速开始（3 分钟）

1. 解压 `英语快卡_beta0.1.0_便携版.zip`，双击 **英语快卡.exe**。
   （第一次用不了就先双击 **检查运行环境.bat**，它会自己装好缺的组件。）
2. 打开「设置 → AI 模型」，选一个服务商（推荐 DeepSeek），粘贴 API Key，点「测试连接」。
   需要细调时展开「高级参数」：温度、top_p、输出上限、停止词、惩罚项、思考开关与推理强度，
   按服务商分别保存；模型有硬限制（如 Kimi K3 固定采样参数）会自动省略并给出说明。
3. 回到「制卡」：选 `单词 / 词组 / 好句`，把内容粘进输入框，点「AI 制卡」。
4. 在「卡片预览」页核对正反面 → 满意就点「导入卡片库」，不满意就在下方输入框提意见。
5. 「卡片数据库」勾选卡片 → 「导出卡片为 CSV」→ Anki `文件 → 导入` → 勾选「允许 HTML 字段」。

使用手册、Anki 导入指南、FAQ 都在开发包的 `docs/` 里；便携版根目录的 `更新记录.txt`
记录了每个版本改了什么，软件内「设置 → 关于 → 查看更新记录」也能看。

## 技术栈

- Python 3.13（内嵌运行时）+ 标准库 `http.server` / `sqlite3` / `urllib`
- 界面：原生 WebView2 窗口（pywebview）+ 手写 HTML/CSS/JS（零前端框架、零构建步骤）
- 打包：PyInstaller onedir

## 目录结构（便携版）

```
英语快卡/
├─ 英语快卡.exe              # 双击即用
├─ _internal/                # 运行时（Python、依赖、web 前端资源），勿删
├─ runtime/                  # WebView2 引导安装器（给系统里缺运行时的电脑用）
├─ 检查运行环境.bat          # 首次运行时点一下：自检 + 自动补装
├─ 备用启动-浏览器模式.bat   # 极端环境下的兜底启动方式
├─ 使用说明.txt
├─ 更新记录.txt
└─ data/                     # 首次运行自动生成：卡片库、配置、导出
```

## 二次开发

```bash
pip install -r requirements.txt
python run_cardlightning.py                 # 跑起来
python -m unittest discover -s tests -v     # 跑测试
python build/build.py                       # 重新出包
```

开发者请从 `docs/dev/00-开发者入口.md` 开始读；想贡献代码先看 [CONTRIBUTING.md](CONTRIBUTING.md)，
参与讨论请遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。第三方组件的许可见
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

## 版本与更新记录

版本号在 `app/paths.py`（`VERSION` / `CHANNEL`），更新记录在 `app/changelog.py`（唯一真源）。
`CHANGELOG.md`、便携版 `更新记录.txt`、程序内「查看更新记录」三处都由同一份数据生成：

```bash
python build/make_changelog.py     # 刷新 CHANGELOG.md
python build/build.py              # 出包时自动刷新全部三处
```

## 许可证

本项目以 **GNU Affero General Public License v3.0 or later（AGPL-3.0-or-later）** 发布，全文见 [LICENSE](LICENSE)。

一句话版（不具法律效力，以 LICENSE 为准）：

| 你可以 | 你需要 |
| --- | --- |
| 自由使用、修改、分发，包括自己改着用 | 分发修改版时**同样以 AGPL 开源**，并保留版权声明 |
| 用在个人学习、教学、非商业场合 | 如果把修改版做成网络服务，也要向使用者提供源码 |
| 基于它做二次开发并发布 | 不能把修改版改成闭源再卖 |

**商业授权**：如果你希望在闭源产品中集成、或不想承担 AGPL 的开源义务，可以联系作者获取商业授权
（本项目采用 AGPL + 商业授权双许可，版权归作者所有）。

随包分发的第三方组件（Python、pywebview、pythonnet、clr-loader、PyInstaller 引导器、
WebView2 引导安装器）另有各自的许可，见便携版目录下的 `第三方许可.txt`。

## 数据与隐私

- **卡片内容会发送给你自己配置的 AI 服务商**（DeepSeek / OpenAI / 通义 / 智谱 / Kimi / 本地 Ollama 等），
  用于生成与微调卡片。除此之外没有别的外发请求。
- **没有遥测、没有统计上报、没有账号体系**：软件只监听 `127.0.0.1` 的随机端口供本地窗口访问。
- **API Key 只存在本机**：用 Windows DPAPI 加密后写入 `data/config.json`，换一台机器无法解密。
- **卡片库、导出文件都是本地文件**：`data/cards.db` 与 `data/exports/`，拷走文件夹即搬走全部数据。
- 想彻底不联网：把服务商设为本地 Ollama，模型即可完全离线运行。

## 安全

发现安全问题请先私下联系作者，不要直接开公开 issue。细节见 [SECURITY.md](SECURITY.md)。
