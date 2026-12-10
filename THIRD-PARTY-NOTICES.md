# 第三方组件与许可（源码视图）

本仓库**本体**以 [AGPL-3.0-or-later](LICENSE) 发布。

运行期业务代码只用 Python 标准库；下面这些只用于「窗口」与「打包」。完整许可原文由打包脚本
在生成便携版时汇总为 `第三方许可.txt`（见 `build/build.py::collect_licenses()`），
`docs/dev/09-第三方依赖与许可.md` 是更详细的备忘。

| 组件 | 版本 | 用途 | 许可证 | 项目 |
| --- | --- | --- | --- | --- |
| Python | 3.13.x | 运行时（随便携包内嵌） | PSF License | https://www.python.org |
| pywebview | 6.2.x | 原生窗口（WebView2 容器） | BSD 3-Clause | https://github.com/r0x0r/pywebview |
| pythonnet | 3.2.x | pywebview 的 Windows/.NET 后端 | MIT | https://github.com/pythonnet/pythonnet |
| clr-loader | 0.3.x | pythonnet 的运行时加载器 | MIT | https://github.com/pythonnet/clr-loader |
| PyInstaller | 6.22.x | 打包（仅构建期；引导器随 exe 分发） | GPLv2 **+ bootloader exception** | https://pyinstaller.org |
| Pillow | 13.x | 仅构建期生成图标 | HPND / PIL | https://python-pillow.org |
| Microsoft Edge WebView2 | 系统自带 | 渲染内核 | 微软专有（免费使用） | https://developer.microsoft.com/microsoft-edge/webview2/ |
| MicrosoftEdgeWebView2Setup.exe | 1.3.327.23 | `runtime/` 内的离线引导安装器 | 微软再分发条款 | 同上 |

## 需要注意的三点

1. **PyInstaller 的 bootloader exception** 允许把打包产物以任意许可分发，不会让本项目的 AGPL「传染」到
   你的闭源程序 —— 但本项目本身仍然是 AGPL。
2. **BSD-3 / MIT 要求二进制分发时复现版权声明与许可**，所以便携包必须带 `第三方许可.txt`；
   打包脚本已自动生成，`tests/test_build_licenses.py` 守着这条。
3. `runtime/MicrosoftEdgeWebView2Setup.exe` 是**微软官方原版**（数字签名 Microsoft Corporation，
   未做任何修改），按微软条款随应用提供，**不适用本项目的 AGPL**。如果你要再分发，请保持原样。
