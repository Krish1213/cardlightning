## 这个 PR 做了什么

<!-- 一句话说清，例如：修好 shoot up 的例句被误删 -->

## 关联 issue

<!-- 例如：Closes #12；没有就写「无」 -->

## 怎么验证的

<!-- 贴命令或步骤，例如：
     python -m unittest discover -s tests -t tests → 233 passed
     手工：词组卡输入 shoot up → 每条义项都有例句
-->

## 自查

- [ ] `python -m unittest discover -s tests -t tests` 全绿
- [ ] 改了结构 / 渲染 → 同步了 `tests/test_faithful.py`
- [ ] 改了提示词 / `_meta` → 同步了 `docs/dev/05-AI提示词与容错.md`
- [ ] 界面有可见变化 → 附截图，并重拍了 `docs/dev/baseline/`
- [ ] 没有提交 `data/`、`dist/`、`release/`、`.workbuddy/`
- [ ] 同意以 AGPL-3.0-or-later 授权本次贡献
