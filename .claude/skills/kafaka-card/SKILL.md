---
name: kafaka-card
description: "用 KAFAKA-DIY-SDK 给 KARDS 离线版 KAFAKA 做自制卡（DIY 卡）：按需求自动组装事件、写 cards/*.toml、编效果（effects）、check / build / try 出 .kmod。用户要做新卡、改卡效果、做卡牌 mod 时用。做 AI 卡组不归这里，用 KAFAKA-AI-SDK。"
---

# 用 KAFAKA-DIY-SDK 交付自制卡

交付前运行 `python -X utf8 -m kafaka.sdk compat 新包.kmod 其他包.kmod`，检查与用户指定的其他包能否共存。没有其他包时只传新包。该命令不执行模组代码。以原始 PC v2.6 为兼容基线；区分编译、静态共存、实际加载与进局验证。不要在发行目录试玩。

收到卡牌需求后，在本机完成项目、编译与打包，交给玩家可导入的 `.kmod` 和可编辑工程。保留用户已有项目的编号、文件和无关卡牌。只询问会改变玩法且无法从上下文确定的问题。制卡只需解压后的 SDK，默认不安装到游戏。

## 从需求到成品

1. 在含 `kafaka/`、`bases/`、`docs/` 的 SDK 根目录运行命令。Python 3.11+，Windows 可把 `python` 换为 `py -3.13`。先执行 `python -X utf8 -m kafaka.sdk capabilities`。依赖或平台问题查 `docs/01-环境与命令.md`。
2. 把每张卡拆成类型、阵营、数值、关键词、打出目标、各事件的条件和动作。逐个区分己方与双方、在场与手牌、部署与召集、一次与持续。参照 `docs/03-设计思路.md`。需要配套衍生卡时一并做完。
3. 新项目运行 `python -X utf8 -m kafaka.sdk new <项目目录> <编号>`，用第一张卡替换生成的 `cards/supply_surge.toml`，其余卡一张一个 TOML。已有项目直接编辑。编号用 2–16 位小写字母或数字，字母开头；短名以小写字母开头、结尾，允许数字和单下划线。阵营、卡图、语言、平台见 `docs/02-项目与卡牌字段.md`。
4. 新效果优先写 `type`、可选 `target` 和 `[effects]`，参照 `examples/compose/cards/outpost.toml` 和 `docs/00-自动组装.md`。明确填 `nation`、`kredits`；单位还填 `attack`、`defense`、`operation_cost`。中英卡名和卡文都要写，关键词用字段，卡文只描述实际效果。卡图使用用户提供的素材，未指定时告知沿用骨架图。
5. 在 `docs/07-事件钩子.md` 查触发条件与参数，`docs/08-原语参考/README.md` 按用途找动作；运行 `python -X utf8 -m kafaka.sdk sig <名字>` 核对参数。写 `b:N` 前用 `enum <枚举名>` 查值。语法和配方见 `docs/06-effects语言.md`、`docs/09-常用配方.md`。不要把卡文当代码。
6. 运行 `python -X utf8 -m kafaka.sdk check <项目目录>`，修正问题并重跑。核对卡数、内部名、目标、增加和沿用的事件。每个场上回合效果都要核对 `IsLocatedOnBoard` 和 `IsSideActive`；监听其他卡时核对来源、阵营和递归触发。保证卡文、代码、辅助卡引用一致。
7. 运行 `python -X utf8 -m kafaka.sdk build <项目目录>`，确认本次输出 `<项目目录>/build/<编号>-<版本>.kmod`。交付实际文件路径、工程路径、卡数、支持平台和测试清单。玩家在启动器「模组」导入并启用，在收藏「自制」查找。用户明确要求安装且配置 `kafaka_home` 后才能运行 `try`。

## 特殊机制与排错

- 鼓励主动写项目级 Python。遇到动态候选池、批量结算、复杂计算，先读 `docs/14-Python探索.md`，再用 `show` 查相似官卡，写最小实验并验证。`capabilities` 是自动组装目录。目录未列出的能力仍可探查。交付时保留脚本、假设和复测步骤。

- `capabilities` 列出能自动装配的组合。`hooks` 查的是官卡原生入口。特殊目标、反制、抉择、衍生卡或目录外事件，按 `docs/04-选底板.md` 用 `find`、`hooks` 选 `base`，再补目录内事件。手选时删掉 `type` 和 `target`。未改写的原生事件会继续生效；不需要的写空字符串。完全复用官卡或维护旧 `kc:` 时看 `docs/05-kc原语序列.md`。
- 失败先用 `show <底板路径> [函数]` 和 `show BP_CardFunctions <原语名>` 对照，再查 `docs/10-测试与排错.md`、`docs/11-做不了时.md`。记录尝试、失败位置和缺少的能力。严禁悄悄改目标、删效果、把上次构建产物当本次成品。`py:` 会执行本地代码，仅在审阅可信脚本后使用，实验在独立副本做。
- `check` 验证编译，`build` 验证打包。没有实际对局就注明待实测，并列出应触发、应不触发和多份同名卡的预期。无需解包密钥，不改官卡、回调包或整包覆盖。AI 卡组与打法模型另用 KAFAKA-AI-SDK，见 `docs/13-AI卡组.md`。
