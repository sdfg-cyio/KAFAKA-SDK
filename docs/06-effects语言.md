# effects：给底板的事件写新效果（第三档）

> 状态：编译器已完成，字节码结构对照官卡核过；**还没有在游戏里验证过**。用到时请用户重点测，结果记进 `10-测试与排错.md` 的验证表。

`effects` 让你在一个事件（打出时、友方回合开始时、被消灭时……）里写任意顺序的原语调用，并支持条件、遍历、变量。它是第二档 `kc:` 的超集：`kc:` 只能写打出时、只能顺序执行、底板只能用三张指定的卡；`effects` 能用任何「能改写」的底板，写它已有的任何事件。

## 1. 在卡牌文件里怎么写

```toml
name = "sweeper"
base = "Britain/Allegiance/events/card_event_lend_lease"
# ……名字、卡文等字段同前……

[effects.OnPlayedFromHand]
mode = "replace"          # 可省略，默认 replace
code = '''
GetCardsOnBoardBySide(side=enemy, unitsOnly=true, cards->foes)
for $u in $foes
    $u.getTotalDefense(totalDefense->d)
    if $d <= 2
        DestroyCard(card=$u)
    end
end
'''
```

- 键是事件名（区分大小写）。一张卡可以写多个事件，每个一节 `[effects.事件名]`。
- 只写代码时可以简写：`effects.OnPlayedFromHand = '''…'''`。
- `effect` 和 `effects` 只能二选一。
- TOML 里多行代码用三个单引号 `'''…'''`，里面的反斜杠和引号不用转义。

### mode

| mode | 效果 |
|---|---|
| `replace`（默认） | 这个事件触发时只执行你的代码，底板原来在这个事件上的效果不再执行 |
| `before` | 先执行你的代码，再接着执行底板原来的效果。你的代码里写了 `return` 就不会执行原效果 |

底板的**其它事件**不受影响，照旧执行。比如底板「部署时 +1+1、友方回合开始时抽牌」，你只改写 `OnStartOfTurn`，部署效果还在。卡文要如实写出所有仍然生效的效果。

### 能写哪些事件

用 `capabilities` 查能补入的事件。手选底板还可改写原生事件，查法：

- `python -X utf8 -m kafaka.sdk hooks <底板路径>`：这张底板有哪些事件、能不能写 effects。
- `python -X utf8 -m kafaka.sdk hooks <事件名>`：列出带这个事件、能写 effects 的底板，事件少的排前面（改起来干净）。

每个事件什么时候触发、带什么参数，见 `07-事件钩子.md`。注意很多事件**双方回合都会触发**（如 `OnStartOfTurn`），官卡都会先判断是不是自己的回合，见第 6 节配方。

## 2. 语句

一行一条；同一行也可以用 `;` 隔开多条。`#` 后面是注释。缩进随意，只为好看。

| 写法 | 作用 |
|---|---|
| `原语名(参数, …)` | 调用 cardFunction 原语，见 `08-原语参考/` |
| `self.方法(参数, …)` | 调用这张卡自己的方法（BaseCardObject），见 `08-原语参考/卡牌方法.md` |
| `$卡.方法(参数, …)` | 调用另一张卡的方法 |
| `draw=2`、`spawn_hand=卡名` 等 | 第二档的老原语照样能用，见 `05-kc原语序列.md` |
| `if 条件` … `elif 条件` … `else` … `end` | 条件分支，`elif`、`else` 都可省略；`elif` 可以连写多个，整串只要一个 `end` |
| `for $x in $数组` … `end` | 遍历数组（如 `GetCardsOnBoardBySide` 输出的 cards） |
| `set $n = 值`、`set $n = 值 + 值`、`set $n = 值 - 值` | 整数变量赋值与加减 |
| `add $数组 值` | 往数组末尾加一项；数组不存在就新建：值是 `$卡` 建卡数组，是卡名 `card_xxx` 建卡名数组，否则建整数数组。每次事件开始时自动清空 |
| `remove $数组[下标]` | 删掉第几项（从 0 数），后面的项往前挪。从卡池里不重复地抽牌用它 |
| `return` | 立即结束这个事件 |

### 参数怎么写

- **按名字**：`DamageCard(card=$hq, amount=3)`。推荐，看得清楚。
- **按位置**：`DamageCard($hq, 3)`，顺序同签名。可以和按名字混用（位置参数在前）。
- **不写**：用这个参数的默认值。默认值是官卡里最常见的写法（比如 `damagerCardID` 默认 `self.cardID`）。没有默认值的参数必须写，`check` 会报出来。
- **输出参数**（签名里带 ▶ 的）：不用写，SDK 自动建一个变量，名字就是参数名，之后用 `$参数名` 读。同名会被后一次调用覆盖，所以要留住的结果用 `参数名->自己起的名字`，如 `GetLocationCardBySide(card->hq, side=enemy)` 之后用 `$hq`。
- **引用参数**：少数带 ▶ 的参数其实是**传入**的数组，签名里标成输出只是因为它按引用传。比如 `GetRandomCard` 的 `cards`（候选卡）、`DamageMultipleCards`/`DestroyMultipleCards` 的卡编号数组。这时写 `cards=$foes` 传入已有变量。原语参考里这类参数的含义会写「实际是传入」。

查签名：`python -X utf8 -m kafaka.sdk sig 名字`（名字可以只写一部分）。

## 3. 值

| 写法 | 含义 |
|---|---|
| `self` | 这张卡本身 |
| `self.cardID`、`self.side` | 这张卡的编号、阵营（阵营 = 当前主人） |
| `enemy` | 对方阵营（SDK 自动先调 `GetOppositeSide`） |
| `$名字` | 变量 |
| `$名字.cardID`、`$名字.side` | 变量里那张卡的编号、阵营等字段 |
| `$event.参数名` | 事件自带的参数，如打出时的 `$event.targetCard`、回合开始的 `$event.turnnumber`；参数名见 `07-事件钩子.md` |
| `len($数组)` | 数组有几项（整数）。可以直接放进参数、`set`、条件里：`if len($hand) > 3` |
| `$数组[下标]`、`$数组[下标].字段` | 取第几项（从 0 数），下标可以是数字或整数变量；越界时取到空值或 0。如 `$hand[0]`、`$pool[$i]`、`$foes[$i].cardID` |
| `3`、`-1` | 整数。参数是枚举类型时自动写成字节 |
| `0.4` | 小数 |
| `true`、`false` | 布尔 |
| `b:2` | 字节/枚举的原始值（`ChangeAttack` 的 changeType：`b:1` 增加、`b:2` 设为）。**每个数字代表什么查 `12-枚举速查.md`**（或 `python -X utf8 -m kafaka.sdk enum 枚举名`），别凭名字猜 |
| `"文字"` | 字符串（JSON 键名等） |
| `card_unit_xxx` | 卡名常量（游戏内部名；自己 mod 的卡写完整内部名 `card_类型_mod编号__短名`） |
| `null` | 空对象 |
| `newtext` | 一个空的文本变量（个别原语要传，签名里已默认，一般不用写） |

**同一张卡可以出现在不同位置**：「卡」在原语里有两种传法，一种是卡对象（类型 `Object<BaseCardObject>`），一种是卡编号（`Int`，参数名多叫 xxxID）。手里有卡对象 `$c`、参数要编号时写 `$c.cardID`；手里有编号 `$id`、要卡对象时先 `GetCardFromID($id, card->c)`。

## 4. 条件

| 写法 | 含义 |
|---|---|
| `$b` | 布尔变量为真 |
| `not 条件` | 取反 |
| `valid $c` | `$c` 不是空（比如 `GetTargetedCard` 没选到目标时是空） |
| `A > B`，还有 `<` `>=` `<=` `==` `!=` | 整数比较；两边可以是数字、变量、`$卡.字段` |
| `$u.side == self.side`、`$u.side != enemy` | 阵营比较（位置 `location` 也一样），只能用 `==` `!=` |
| `条件 and 条件`、`条件 or 条件` | 与、或；`or` 优先级低，复杂的用嵌套 `if` 写更清楚 |

## 5. 变量的有效范围

- 变量在**整个事件**里都能用，包括 `if`/`for` 外面。在 `if` 分支里第一次赋值的变量，分支没执行时它的值是上一次留下的（见下条），用之前想清楚。
- **变量会保留上次触发时的值。** 蓝图把这些变量存在卡牌对象上，事件结束不清零。所以计数器每次都要先 `set $n = 0` 再累加；`add` 建的数组 SDK 会在事件开头自动清空。
- `for $x in …` 的 `$x` 是当前这一项；循环结束后它停在最后一项。
- 不要靠变量跨回合记数：它没有同步到对端、存档里也没有。要跨回合记数，用 JSON 状态原语（`JSON_SetInt`/`JSON_GetInt` + `PersistCustomFields`），见 `08-原语参考/持久状态.md`。

## 6. 配方

**友方回合开始时才做（单位卡常用开头）**——`OnStartOfTurn` 双方回合都会触发，官卡（如「第 3 空降猎兵团」）都先查：

```
self.IsSideActive(self.side, active->mine)
self.IsLocatedOnBoard(isIt->onboard)
if not $mine or not $onboard
    return
end
# 下面写效果
```

**对敌方总部造成伤害**：

```
GetLocationCardBySide(card->hq, side=enemy)
DamageCard(card=$hq, amount=3)
```

**对每个敌方单位做点什么**：

```
GetCardsOnBoardBySide(side=enemy, unitsOnly=true, cards->foes)
for $u in $foes
    ChangeAttack(card=$u, amount=-1, changeType=b:1)
end
```

**数组有几项**直接用 `len`：

```
GetCardsInHandBySide(side=self.side, cards->hand)
if len($hand) > 0
    DamageCard(card=$event.targetCard, amount=len($hand))
end
```

**统计满足条件的数量**：

```
set $n = 0
GetCardsOnBoardBySide(side=self.side, unitsOnly=true, cards->mine)
for $u in $mine
    $u.IsTank(isIt->tank)
    if $tank
        set $n = $n + 1
    end
end
if $n > 0
    ChangeAttack(card=self, amount=$n, changeType=b:1)
end
```

更多按效果分类的配方见 `09-常用配方.md`。

## 7. 限制

- 目录外事件需要原生入口。手选白板或不兼容的事件图时换用 `type` 或其他底板。
- 卡的「能不能打出、要不要选目标」（CanPlayFromHand 一类）是函数不是事件，effects 改不了。需要选目标的指令，要找本来就选同类目标的底板，在 `OnPlayedFromHand` 里用 `$event.targetCard`。
- `set` 只做整数加减；乘除、文本拼接还没有。
- 只支持 cardFunction 原语和卡牌方法；别的引擎函数（如 GameplayTag 判断）还没有。
- `check` 只检查写法和签名；底板有没有这个事件、变量类型对不对，要到编译时才知道。`check` 会试编译，所以也会报出来。

## 8. 读官卡反汇编（show 的输出）

`show <底板路径>` 把官卡的每个函数打印成一行一条语句。对照着翻译成 effects：

| 反汇编 | effects 写法 |
|---|---|
| `== OnStartOfTurn` … `ExecuteUbergraph_X(10)` | 事件函数只是跳进 ubergraph 的入口 10；效果在 `== ExecuteUbergraph_X` 里从入口往下读 |
| `self.cardFunction.DrawCardsFromDeckBySide(self.cardID, self.side, 1, …)` | `DrawCardsFromDeckBySide(numCards=1)`（其余参数同默认值可省） |
| `BaseCardObject.IsSideActive(self.side, L:…_active)` | `self.IsSideActive(self.side, active->a)` |
| `L:Item.BaseCardObject.IsTank(L:…_isIt)` | `$item.IsTank(isIt->t)` |
| `L:x = KismetMathLibrary.BooleanAND(L:a, L:b)` 再 `if not (L:x) jump @…` | `if $a and $b` … `end` |
| `L:x = KismetMathLibrary.EqualEqual_ByteByte(L:c.self.side, self.side)` | `$c.side == self.side` |
| `obj:…KismetArrayLibrary.Array_Get(L:arr, L:i, L:item)` 加计数器、`Less_IntInt`、`jump` | `for $item in $arr` … `end` |
| `push_flow` / `pop_flow` | 蓝图的执行流栈，翻译时忽略，按逻辑写成 if/for |
| `L:K2Node_Event_targetCard` | `$event.targetCard` |
| `self.tempCard` 这类 | 底板自己声明的成员变量：可以当值读（`self.tempCard`），不能赋值；要存东西用自己的变量 |

左边的数字是语句在文件里的位置，`jump @…` 的目标用的是另一套（内存）偏移，两者对不上是正常的，不用管。

## 9. 常见报错

| 报错 | 原因 |
|---|---|
| `没有原语 X` | 名字拼错，或者它不是 cardFunction 原语。用 `sig` 查 |
| `X 的参数 Y 必须写` | 这个参数没有默认值 |
| `X 是输出参数，只能写 ->变量名 或不写` | 给输出参数传了值 |
| `变量 $x 还没有定义` | 用在定义之前，或拼错；输出参数才会建变量 |
| `底板没有事件 X，只能用它有的：…` | 换底板，或换事件 |
| `底板的 ubergraph 改不了` | 换底板，`hooks 事件名` 列出的都能用 |
| `for 只能遍历原语输出的数组变量` | `for` 后面要跟数组变量，不能跟 `$x.字段` |
