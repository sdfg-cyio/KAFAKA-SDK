# -*- coding: utf-8 -*-
"""导出官卡效果总表，放进 SDK 的 data/ 给作者和 agent 查（开发机上运行，需要 local.toml 指向一个 KAFAKA 安装）。
运行（platform 目录）：python -X utf8 tools/export_cards.py
产物：
  data/官卡效果总表.md      按阵营、类型分组，一张卡一行：中文名、内部名、数值、关键词、触发时机、卡文、底板路径
  data/official_cards.json  同样内容的机器可读版
数据来源：KAFAKA 安装目录 work/ 的卡牌数据（数值、卡文），官方 pak 的文件列表（底板路径），
Kardre/docs/KARDS积木字典/卡牌索引.json（每张卡蓝图里有哪些触发时机，由字节码反汇编得到）。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, PLAT)

from kafaka import basecards, env  # noqa: E402

INDEX = os.path.join(PLAT, '..', 'docs', 'KARDS积木字典', '卡牌索引.json')
OUT = os.path.join(PLAT, 'data')

# 常见触发时机的中文说明（蓝图里的事件函数名）
HOOKS = {
    'OnPlayedFromHand': '打出/部署时', 'CanPlayFromHand': '能否打出的条件', 'OnEndOfTurn': '回合结束时',
    'OnStartOfTurn': '回合开始时', 'GetPlayFromHandDamage': '打出时造成的伤害值', 'OnOtherCardPlayedFromHand': '其他卡打出时',
    'OnEnterPlay': '进场时', 'OnOtherCardEnterPlay': '其他卡进场时', 'OnDestroyed': '被消灭时',
    'OnOtherCardDestroyed': '其他卡被消灭时', 'OnCardReset': '卡被重置时', 'OnLeaveBoardOrOwner': '离场或易主时',
    'OnSuppressed': '被压制时', 'OnHandTargetSelected': '选了手牌目标后', 'OnBeforeOtherCardPlayedFromHand': '其他卡打出前',
    'OnStartOfGame': '对局开始时', 'OnOtherCardDrawnFromDeck': '其他卡被抽到时', 'OnAfterAttack': '攻击后',
    'OnCounterMeasureTriggered': '反制触发时', 'GetChooseSpawnCards': '抉择/开发的候选卡',
    'OnMoveToFrontline': '移至前线时', 'OnCardDealDamage': '造成伤害时', 'OnOtherCardDealDamage': '其他卡造成伤害时',
    'OnFrontlineOwnershipChange': '前线控制权变化时', 'OnCardDrawnFromDeck': '本卡被抽到时', 'OnBecomingVeteran': '升为老兵时',
    'OnCardSpawnedInHand': '本卡加入手中时', 'OnOtherCardSpawnedInHand': '其他卡加入手中时', 'OnAfterOtherCardAttacks': '其他卡攻击后',
    'OnOtherCardAttacks': '其他卡攻击时', 'OnOtherCardMoveToFrontline': '其他卡移至前线时',
}
SKIP_HOOKS = {'OnCreateCardApplyCampaignUpgrades', 'CampaignOnEndOfGame', 'ShouldHighlightInHand', 'OnCreateCard'}
TYPE_ZH = {'order': '指令', 'countermeasure': '反制', 'infantry': '步兵', 'tank': '坦克', 'artillery': '火炮',
           'fighter': '战斗机', 'bomber': '轰炸机'}
NATION_ORDER = ['Germany', 'Britain', 'Soviet', 'USA', 'Japan', 'France', 'Italy', 'Poland', 'Finland', 'Anzac']


def main():
    idx = json.load(open(INDEX, encoding='utf-8')) if os.path.exists(INDEX) else {}
    rows = []
    for p in basecards.card_paths():
        name = p.rsplit('/', 1)[-1]
        i = basecards.get(name)
        if not i:
            continue
        hooks = [h for h in (idx.get(name, {}).get('hooks') or {}) if not h.startswith('_') and h not in SKIP_HOOKS]
        rows.append({
            'base': p, 'name': name, 'title_zh': i['title_zh'], 'nation': i['faction'], 'type': i['type'],
            'rarity': i['rarity'], 'kredits': i['kredits'], 'attack': i['attack'], 'defense': i['defense'], 'op': i['op'],
            'keywords': [a for a in i['attrs'] if a != 'OnlySpawnable' and ':' not in a],
            'collectible': 'OnlySpawnable' not in i['attrs'],
            'hooks': hooks, 'text_zh': i['text_zh'], 'text_en': i['text'],
        })
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'official_cards.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)

    order = {n: k for k, n in enumerate(NATION_ORDER)}
    tord = {t: k for k, t in enumerate(TYPE_ZH)}
    rows.sort(key=lambda r: (order.get(r['nation'], 99), r['nation'] or '', tord.get(r['type'], 99), r['kredits'], r['name']))
    out = ['# 官卡效果总表', '',
           f'共 {len(rows)} 张（官方 1.62 PC 包里有卡牌数据的全部卡）。用法：搜中文名或卡文里的词，找到效果最接近的卡，'
           '把「底板」一列原样填进卡牌定义的 `base`。',
           '', '- **数值**：费用；单位卡另有 攻/防 和 行动花费。',
           '- **触发时机**：这张卡蓝图里有哪些事件。做卡时底板必须本来就有你要的触发时机，SDK 加不了新的。',
           '- 名字前标 **[衍生]** 的是只能由别的卡生成、收藏里没有的卡；拿它当底板，新卡也进不了收藏。',
           '', '触发时机对照：' + '；'.join(f'{k}＝{v}' for k, v in HOOKS.items()), '']
    cur = None
    for r in rows:
        key = (r['nation'], r['type'])
        if key != cur:
            cur = key
            out += ['', f'## {r["nation"]} · {TYPE_ZH.get(r["type"], r["type"])}', '',
                    '| 卡名 | 内部名 | 数值 | 关键词 | 触发时机 | 卡文 | 底板 |', '|---|---|---|---|---|---|---|']
        stats = f'{r["kredits"]}费' + (f' {r["attack"]}/{r["defense"]} 行{r["op"]}' if r['type'] not in ('order', 'countermeasure') else '')
        title = ('[衍生] ' if not r['collectible'] else '') + (r['title_zh'] or '')
        hooks = ' '.join(HOOKS.get(h, h) for h in r['hooks'])
        text = (r['text_zh'] or '').replace('|', '｜').replace('\n', ' ')
        out.append(f'| {title} | {r["name"]} | {stats} | {" ".join(r["keywords"])} | {hooks} | {text} | `{r["base"]}` |')
    with open(os.path.join(OUT, '官卡效果总表.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(out) + '\n')
    print(len(rows), '张，写到', OUT)


if __name__ == '__main__':
    main()
