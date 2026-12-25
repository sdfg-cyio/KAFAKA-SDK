# A02 项目与 deck.toml

## 目录

```
<项目>/mod.toml                       mod 编号、名字、版本（和 DIY 卡项目同一个文件）
<项目>/cards/*.toml                   新卡（可选；只做 AI 卡组的项目没有这个目录）
<项目>/ai/cards.py                    新卡的 AI 模型（可选，见 A07）
<项目>/ai/decks/<卡组名>/deck.toml     卡组信息和卡表
<项目>/ai/decks/<卡组名>/deck.py       打法（见 A03、A05）
```

一个 mod 可以只有卡、只有 AI 卡组，或者两者都有。一个项目里可以放多套卡组。

**卡组名**（目录名）：小写字母、数字、下划线，字母开头，3～41 个字符；不能和内置卡组、别的 mod 的卡组重名，建议带作者或 mod 前缀（如 `wl_panzer_rush`）。

## deck.toml

```toml
ai_api = 1                                  # 必填。AI 接口版本，和 KAFAKA 不一致就不加载
title = "德芬谜语"                           # 启动器里显示的名字
main = "Germany"                            # 主国：Germany / Britain / Soviet / Japan / USA
ally = "finland"                            # 盟国：germany britain soviet japan usa france italy poland finland anzac，不能和主国相同
hq = "card_location_reykjavik_neutral"      # 总部卡名
commander = "伊蕾娜"                         # 可选：AI 玩家名（不写就随机）
avatar = "avatar_blitzmadel"                # 可选：头像物品名，只能用游戏已有的
archetype = "midrange"                      # 可选：rush / midrange / control
mix_weight = 1.0                            # 可选：在随机池里被抽中的权重（0～10），普通 1

[cards]                                     # 必填：卡名 = 张数（1～4），共 39 张（不含总部），最多 40
card_unit_15_aufklarungs = 3
card_event_bismarck = 1
supply_surge = 2                            # 本 mod 的新卡可以写短名（cards/*.toml 的 name），build 时换成全名

[levels.hell]                               # 可选：某个难度单独一份卡表，没写的难度用 [cards]
card_unit_15_aufklarungs = 4

[emotes]                                    # 可选：AI 发表情
open = "emote_hello_stranger"               # 开局
low_hp = "emote_..."                        # 自己总部血少时
kill_hq = "emote_..."                       # 打掉对方总部时
wipe = "emote_..."                          # 清场时
key = "emote_..."                           # 打出招牌牌时
key_card = "card_unit_sturm_brigade_rhodos" # 招牌牌（不写就取 CORE 里费用最高的）
armed = "emote_..."                         # 埋下反制时
armed_alts = ["emote_nice_attempt"]         # armed 的备选，随机挑
```

字段的实际效果：

| 字段 | 效果 |
|---|---|
| `archetype` | `rush` 的卡组在玩家开了「无快攻」时不会被随机到；另外两个只是标注 |
| `mix_weight` | 玩家在启动器勾了多套卡组时，每局按权重随机挑一套；彩蛋卡组可以写 0.15 |
| `levels.<难度>` | 难度档 easy / normal / veteran / elite / hell。整份替换，不是增量 |
| `commander` / `avatar` | 只改显示 |

卡名一律写内部名（`card_unit_` / `card_event_` / `card_location_` 开头），用 `find` 查。卡表引用了本机没有的卡（基座没有、提供它的 mod 没启用）时，卡组在启动器里灰掉并写明缺哪张，不会悄悄换卡。

**组卡规则**：KAFAKA 不强制游戏的组卡规则（盟国卡最多 12 张、精英 1 张、特殊 2 张、只能用主国/盟国/中立的卡），`check` 只提示。想让对手卡组「像正常玩家组的」就照规则来。

## deck.py 里自动有的常量

加载时注入，deck.py 直接用，**不要自己再写**：

| 常量 | 内容 |
|---|---|
| `NAME` | 卡组名（目录名） |
| `TITLE` `MAIN` `ALLY` `HQ` | deck.toml 里的值（ALLY 是小写） |
| `DECK_LIST` | 卡表展开成的卡名列表（每张按张数重复） |
| `DECK_CODE` `DECK_CODES` | 卡组码（内核内部用） |
| `MOD` | 所属 mod 编号 |

## 发布

`build` 产出 `.kmod`，玩家在启动器「模组管理」导入。第一次启用带代码的 mod 时启动器会让玩家确认信任（见 A09）。mod 卡组**不进默认随机池**，玩家在「AI 卡组」页勾选才会出场；自定义房间的 AI 卡组下拉里也能直接选。
