# KAFAKA-SDK

这里共用一套 Python 工具。自制卡从下方 DIY 手册开始；制作人机卡组请读 [AI 开发手册](ai_sdk/README.md) 和 [AI Agent 指引](ai_sdk/AGENTS.md)。

## 给玩家的礼物：全部人机卡组

- [18 套常规卡表](data/ai/builtin_decks.json)：按卡组编号在 [打法源码](data/ai_ref/) 中查找 `deck_编号.py`，对照起手、留牌和攻击决策。
- [苏德战争](data/ai_ref/deck_soviet_ch.py) 是战役专用卡组。[竞技场](data/ai_ref/deck_draft.py) 按难度与性格动态组牌。两者均依赖游戏内核。
- [日德快攻](examples/jdblitz/) 是可编辑的模组工程。要做独立卡组，复制工程并更换模组编号和卡组名，避免与内置卡组重名。

## 源码版环境

在仓库根目录用 Python 3.11+ 运行 `python -X utf8 -m kafaka.sdk capabilities`。配置本地 `KAFAKA_HOME` 后可检查 `examples/jdblitz`。源码仓库不含游戏、`bases/`、`kafaka_base/` 和 `tools/repak/`；完整制卡和打包需要另备相应的本地开发资源。下文的解压即用说明适用于配齐资源的试用包。当前为私有审阅版。

## KAFAKA-DIY-SDK

共存检查：`python -X utf8 -m kafaka.sdk compat 新包.kmod 其他包.kmod`。核对模组编号、卡名、卡组名及声明文件。只读，不执行模组，不验证对局效果。请在独立安装副本上试玩。

解压后让 AI 打开这个目录，读 `AGENTS.md`，给它卡牌描述和可选卡图。可以直接说：**按本 SDK 做完这批卡，检查、构建并交付 .kmod 和工程，列出需要对局验证的效果。**

制卡入口：`docs/00-自动组装.md`。四事件示例：`examples/compose`。发行包在 `.agents/skills/` 和 `.claude/skills/` 提供同名 `kafaka-card` Skill。没有 Skill 支持的工具直接读 `AGENTS.md`。

KAFAKA 的 mod 平台：作者用 SDK 把 DIY 卡做成 `.kmod`，玩家机器上的合并器把启用的 `.kmod` 合并成一个 DIY 包。
设计见 Kardre/docs/KAFAKA平台架构书.md。

## 目录

| 路径 | 内容 |
|---|---|
| `kafaka/ue/` | UE 资产与字节码库，由 `tools/vendor_ue.py` 从开发树同步，**勿手改** |
| `kafaka/sdk/` | 作者用的 SDK：项目格式（project.py）、编译（compile.py）、命令行（`__main__.py`） |
| `kafaka/kmod.py` | .kmod 格式读写 |
| `kafaka/merge.py` | 合并器（玩家机器上运行，只拼表和打包） |
| `kafaka/codes.py` | DIY 卡组码本地分配 |
| `kafaka/env.py` | 本机环境：读环境变量或 `local.toml`（不进仓库） |
| `examples/` | 示例 mod：`demo`（三档各一张）、`zhaomu`（连锁开发）、`effects`（第三档 effects）；AI 卡组的示例 `aidecks`、`aistarter` 在 KAFAKA-AI-SDK 包里 |
| `docs/` | 分模块的使用说明，入口是 `AGENTS.md`；`07-事件钩子.md` 和 `08-原语参考/` 由 `tools/gen_docs.py` 生成 |
| `bases/` | 官方 1.62 包里的全部卡牌蓝图（`tools/export_bases.py` 导出），不进仓库，只打进试用包 |
| `kafaka_base/` | KAFAKA 2.6 的卡表和卡组码（`work/` 下 5 个 json，按安装目录布局），没配 kafaka_home 时 find 和 AI 卡组检查用；不进仓库，只打进试用包 |
| `data/` | 官卡效果总表（`tools/export_cards.py`）、底板事件表（`tools/export_hooks.py`）、原语语义标注 `annotations/` |

## 用法（在本目录下）

不需要配置（底板和卡表随试用包自带，见下面「维护」）；想用 `try` 直接装进本机游戏时写 `local.toml` 的 `kafaka_home`：

```
python -X utf8 -m kafaka.sdk find  <关键词>              # 找底板官卡
python -X utf8 -m kafaka.sdk new   <项目目录> <mod编号>
python -X utf8 -m kafaka.sdk check <项目目录>

# 产出 .kmod（KAFAKA 2.6 唯一的发布格式；玩家在启动器「模组」页导入，合并成 KAFAKA_DIY_9_P.pak）
python -X utf8 -m kafaka.sdk build <项目目录>
python -X utf8 -m kafaka.sdk try   <项目目录>    # 装进 kafaka_home 并合并
python -X utf8 -m kafaka.sdk merge
```

给 agent 的操作手册：`AGENTS.md`（入口）和 `docs/`。

## 卡牌定义（cards/*.toml）

| 字段 | 必填 | 说明 |
|---|---|---|
| `name` | 是 | 本 mod 内短名，小写字母/数字/单下划线，字母结尾。游戏内卡名是 `card_<类型>_<mod编号>__<name>` |
| `type` 或 `base` | 是 | 自动组装填 `type`，可指定 `target`；手选填 `base` 路径。运行 `python -X utf8 -m kafaka.sdk capabilities` 查组合 |
| `title_zh` `title_en` `text_zh` `text_en` | 是 | 卡名和卡文 |
| `nation` | | 自动组装必填，阵营见 `docs/02-项目与卡牌字段.md` |
| `kredits` `attack` `defense` `operation_cost` | | 自动组装必填费用，单位另填攻防和行动费。手选模式省略则沿用 |
| `history_zh/en` `hint_zh/en` `hq_zh/en` | | 历史简介、选牌提示、挂在总部上的效果说明，中英成对 |
| `choose` | | 抉择选项 `[["中","英"],["中","英"]]`，底板必须本来就是抉择牌 |
| `art` | | 卡图原图路径，非方图居中裁成方图 |
| `effect` | | 手选 `base` 时可用 `kc:` 原语序列或 `py:effects/文件名.py` 项目脚本。Python 扩展示例见 `docs/14-Python探索.md`。`ch:`、`ka:` 供维护者使用 |
| `effects` | | `[effects.事件名]` 表：用 kfx 效果语言改写底板的某个事件（`kafaka/ue/kfx.py`，说明见 `docs/06-effects语言.md`） |
| `tags` | | 额外游戏标签，如 `["autoplay"]` |

## 现状（v2.6，2026-12-22）

- 默认同时打包 PC 和 Android 资源，实际对局需分别验证。
- DIY 卡归常设的 DIY 套组（exe 枚举 DIY=27，收藏里显示「自制」+ 齿轮图标，和回调并列）。套组表的行、图标和收藏筛选按钮都在回调包里（`pc/callback_cardset.py` 的 DIY_ROW、`pc/callback_icon.py`）；回调包没有这一行时合并器自动退回回调套组（`merge.card_set_of`）。手机的 so 还没补这个枚举。
- 2.6 去掉了过渡做法 `pack`/`install`/`restore`（把卡并进回调包整包覆盖），代码在开发树 `backup_v26_diyset_1222/kafaka/sdk/callback.py`。
- AI 卡组（模块 4）：作者工具打成单独的 KAFAKA-AI-SDK 包（`ai_sdk/` 是它的入口手册，文档在 `docs/ai/`）。

## 维护：重新生成数据

开发树（Kardre）里改了字节码库或签名表后，在 platform 目录依次运行：

```
python tools/vendor_ue.py                                   # 同步 kafaka/ue/
python -X utf8 tools/export_hooks.py <官方解包的 Blueprints/Cards 目录>   # data/底板事件.json
python -X utf8 tools/gen_docs.py                            # docs/07、docs/08
python -X utf8 tools/export_bases.py                        # bases/（官方包更新后；要 local.toml 的 aes_key）
# kafaka_base/：KAFAKA 发了新版后，从新发行版复制 work/ 下 5 个 json（callback_cards_data、deck_codes_all、deck_codes_community、kards_cards_data、pak_cards_data）
python -X utf8 tools/export_ai_ref.py                       # data/ai/、data/ai_ref/（AI 内核改了后）
python -X utf8 tools/gen_ai_docs.py                         # docs/ai/A05～A07
python -X utf8 tools/build_sdk_zip.py <日期>                 # 打试用包 platform_dist/KAFAKA-DIY-SDK-试用版-<日期>.zip 和 KAFAKA-AI-SDK-…
```

签名表在开发树生成：`python -X utf8 -m pc.build_cardfn_sigs`（cardFunction 原语，来自积木字典）、
`python -X utf8 -m pc.build_bco_sigs <Cards 目录>`（卡牌方法，从官卡调用点归纳）、
`python -X utf8 -m pc.harvest_prop_templates2 <Cards 目录>`（新建局部变量用的属性模板）。
