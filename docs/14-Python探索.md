# 用项目 Python 探索新效果

Agent 可以自己设计计算方法、生成重复逻辑、研究官卡函数。先明确游戏何时提供哪些数据。Python 在 `check`、`build` 时运行；对局里执行生成的蓝图。实时费用、目标和触发次数要留给蓝图读取。

## 最小实验：每张友方单位抽一张牌

在 `new` 生成的示例卡里保留卡名、阵营、费用等字段，改好中英卡文，删掉 `type`、`target` 和整个 `[effects]`，在顶层填：

```toml
base = "ANZAC/events/card_event_aans"
effect = "py:effects/supply.py"
```

在项目的 `effects/supply.py` 写：

```python
from kafaka.ue import kfx

def apply(ua):
    kfx.apply(ua, {'OnPlayedFromHand': '''
GetCardsOnBoardBySide(side=self.side, unitsOnly=true, includeCovertCards=true, cards->army)
if len($army) > 0
    DrawCardsFromDeckBySide(numCards=len($army))
end
'''})
```

`apply(ua)` 只修改当前新卡副本。先审阅脚本再执行 `check`，包括它导入的本地模块。这个例子演示脚本入口；简单效果直接写 `[effects]` 即可。需要编辑普通函数时，先用 `show <底板路径> <函数>` 看控制流，再参考 `kafaka/ue/kprog.py` 的 `Prog(ua, 函数名)`、`replace`、`apply`。给依赖的函数签名和语句加检查，匹配失败就停止。

## 三个可复用的探索思路

以下来自试制卡，队列时机和对局结果仍需实测。

- **动态开发池**：查 `USA/CovertOp/events/card_event_yank_the_army_weekly` 的 `OnOtherCardDeveloped`、事件图及 `GetChooseSpawnCards`。分开处理触发来源、过滤和选择。每次重建池，排除不可获得的卡；验证同回合两次独立开发、追加开发防递归、多份同卡和空池。
- **同批结算**：查 `Soviet/CallToArms/units/card_unit_211th_basargino_inv` 的进场方式判断。逐个累加符合条件的单位费用，首次入队，回放前锁定本次结算，换回合清理。用同一来源召集两张、两次独立召集各一张做对照。`AddToTriggerQueue` 回放 `OnPlayedFromHand`，要验证是否提前结算、额外触发部署或漏触发。队列边界属于待验证假设。
- **均分与余数**：先明确余数给谁。以总部优先为例，5 点分给 3 个目标应为 2、2、1。用 Python `divmod(total, count)` 算测试期望；蓝图可由脚本生成按目标数分支、从大到小比较并减去二进制倍数的语句。限定非负伤害和正目标数，覆盖 0 点、小于目标数、整除和单目标，验证分配总和等于原值、最大差不超过 1。

## 留下可复现的结果

在独立工程里一次只改一个机制。记录参考官卡、引擎输入、代码路径和预期输出。依次完成 `check`、`build`、回读产物、对局正反例，明确停在哪一步。只有在规则反复出现、语义一致、实测可靠时，再考虑把公共实现提取进 SDK。卡牌特有的取舍保留在工程中。
