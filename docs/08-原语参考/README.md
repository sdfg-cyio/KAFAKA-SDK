<!-- 本文件由 tools/gen_docs.py 生成，不要手改；改标注 data/annotations/ 或签名表后重跑 -->

# 原语参考

effects 代码能调用的全部原语：174 个 cardFunction 原语（官卡调用过的全部），75 个卡牌方法。已有语义标注的原语 174 个。

按类别找。每个原语有：一句话作用、签名、最短写法、每个参数的类型、默认值和含义、注意事项、官卡例子。「标注可信度」低的，含义是推测的，用之前对照官卡例子（`show`）确认。

| 类别 | 文件 | 原语 |
|---|---|---|
| 指挥点 | [指挥点.md](指挥点.md) | ChangeKreditCost、ChangeOperationCost、GiveKreditsBySide、GainKreditSlot、GetKreditsBySide、LoseKreditSlot、GetMaxKreditsBySide、GetTotalKreditsLostThisBattle… |
| 查询卡牌 | [查询卡牌.md](查询卡牌.md) | GetCardFromID、GetTargetedCard、GetLocationCardBySide、GetCardsOnBoardBySide、GetRandomCard、GetAllUnitsOnBoard、GetAllCards、GetAllCardsOnBoard… |
| 攻防数值 | [攻防数值.md](攻防数值.md) | ChangeAttack、ChangeDefense、FullyHealCard、AddAttackUntilEndOfTurn、ChangeHeavyArmor、AddDefenseToMultipleCards |
| 伤害与消灭 | [伤害与消灭.md](伤害与消灭.md) | DamageCard、DestroyCard、DamageMultipleCards、DestroyMultipleCards、RemoveCardFromBoard、MakeCardsFight、TriggerDestruction、RemoveMultipleCardsFromBoard… |
| 抽牌与牌库 | [抽牌与牌库.md](抽牌与牌库.md) | DrawCardsFromDeckBySide、GetDeckByside、DrawSpecificCardFromDeckBySide、selectCardToDraw、SpawnCardInDeckBySide、MoveCardToTopOfOwnersDeck、ShuffleDeckBySide、DiscardCardFromDeck… |
| 持久状态(JSON) | [持久状态.md](持久状态.md) | PersistCustomFields、JSON_Clear、JSON_GetInt、JSON_GetBool、JSON_SetInt、JSON_SetBool、JSON_GetIntArray、JSON_AddToIntArray… |
| 手牌 | [手牌.md](手牌.md) | SpawnCardInHandBySide、GetCardsInHandBySide、DiscardCardFromHand、selectTargetFromHand、GetRightMostCardInHand、MoveUnitFromBoardToOwnersHand、DiscardRandomCardFromHand、GetLeftMostCardInHand… |
| 自定义能力与规则 | [自定义能力与规则.md](自定义能力与规则.md) | CustomAbilityAdd、CustomAbilityRemove、AddGameplayRestriction、AddCustomGameplayTag、AddToTriggerQueue、RemoveCustomGameplayTag、RemoveGameplayRestriction、RemoveGameplaySideEffect… |
| 位置与控制 | [位置与控制.md](位置与控制.md) | IsLocationFull、MakeCardRetreat、ForceCardChangeLocation、TakeControlOfEnemyUnit、MoveUnitFromSupportToFrontLine、ChangeFrontlineLimiter、getFrontlineLimit、ReleaseControlOfEnemyUnit |
| 战局控制 | [战局控制.md](战局控制.md) | WhichStrategy、EndMatch、ForceEndTurn、IsUsingStrategy |
| 提示与文本 | [提示与文本.md](提示与文本.md) | ShowCampaignMessage、UpdateCampaignStarStatus、GiveStarForCampaign、ShowNotification、GotchaTriggered、AddToBattleLog、AddNumberToText、ShowTutorialMessage… |
| 生成与转化 | [生成与转化.md](生成与转化.md) | SpawnCardOnBattlefield、SpawnCardInFrontline、ConvertCard、SpawnMultipleCardsOnBattlefield、SpawnNextToCard |
| 关键词与状态 | [关键词与状态.md](关键词与状态.md) | GiveBlitz、PinUnit、MakeVeteran、RemoveBlitz、GiveFury、GiveGuard、GiveShock、RemoveFury… |
| 查询战局 | [查询战局.md](查询战局.md) | GetTurnNumber、GetDestroyedCardsCountBySide、DoesSideControlTheFrontline、RandomIntFromRangeWithStream、GetCardsPlayedFromHandThisTurn、GetCardsPlayedThisTurn、GetDestroyedCardsIDsThisBattle、GetCardsPlayedFromHandLastTurn… |
| 倒计时与计数 | [倒计时与计数.md](倒计时与计数.md) | SetCountdown、DecrementCountdown、IncrementObjectiveCounter、SetObjectiveCounter |
| 卡牌方法 | [卡牌方法.md](卡牌方法.md) | IsLocatedOnBoard、GetOppositeSide、IsUnit、IsSideActive、HasCampaignUpgrade、CampaignSetText、getTotalDefense、IsSameSideUnit… |

命令行速查：`python -X utf8 -m kafaka.sdk sig <名字>`。
