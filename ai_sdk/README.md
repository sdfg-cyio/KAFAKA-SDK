# KAFAKA-AI-SDK

兼容原始 PC v2.6：`ai/cards.py` 的标准 `card`、`@on` 注册在模拟和打包时自动复用已存在的整卡模型，原始工程不改写。先加载的模型优先，复用不保证效果一致。查看 `arena` 报告的 `status.skipped_models`，逐项验证缺失钩子。用 `python -X utf8 -m kafaka.sdk compat 新包.kmod 其他包.kmod` 检查包间重名与声明文件。

新流程见 `docs/ai/A11-实验与复盘.md`。让 Agent 保留指定卡表、补模型、编写局面测试、跑配对实验、复盘，再交付工程和 `.kmod`。示例 `examples/aistarter` 包含两道局面题、模型对照和 Python 调参脚本。

给 KARDS 离线版 KAFAKA 做 **AI 卡组** 的工具：写一套卡组和它的打法，人机对战时 AI 就用它；也能给 mod 新卡写 AI 模型，让 AI 会用这些卡。

- 和 AI 助手一起做：让助手先读 `AGENTS.md`。
- 自己做：从 `docs/ai/A01-环境与命令.md` 读起，`docs/ai/A03-设计思路.md` 是最重要的一篇。
- 示例：`examples/aidecks`、`examples/aistarter`。

## 环境

- Windows，Python 3.11 或更新。
- 离线对战测试（`arena`）要本机装着 KAFAKA v2.6 或更新版本。在包根目录建 `local.toml`（照 `local.toml.example`）写上安装目录：

  ```toml
  kafaka_home = "D:/games/KAFAKA-2.6"
  ```

## 最快试一下

```
python -X utf8 -m kafaka.sdk check examples/aistarter
python -X utf8 -m kafaka.sdk arena examples/aistarter
```

做 DIY 新卡用另一个包 KAFAKA-DIY-SDK。两个包的命令行代码相同，可以放在一起用。
