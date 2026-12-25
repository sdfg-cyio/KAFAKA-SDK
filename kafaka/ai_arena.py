# -*- coding: utf-8 -*-
"""离线自对弈的对局进程（SDK 的 arena 命令用 KAFAKA 安装目录里的 runtime\\python 运行它）。

不 import kafaka 包：这里跑的是本机 KAFAKA 的 AI 内核（<安装目录>/native、proxy，已编译），
SDK 只负责把项目的 AI 卡组整理成 ai_mods 目录、把新卡数值写进任务文件。

    python ai_arena.py <任务.json> <结果.json>

任务：{home, ai_mods, cards: {卡名: 数值}, deck, opponents, games, step_s, level, workers}
对局规则与 lab_ai/arena.py 相同（简化版：无调度动画、反制只在当回合有效、大部分跨回合状态不模拟），
支持 classic、v7 和 live 决策路径。结果用于比较相对强弱。
"""
import json
import os
import random
import sys
import time
import traceback

SIDES = ('left', 'right')
MAX_TURNS = 30           # 每方最多回合数，超过按总部血量差判
MAX_STEPS = 40           # 一回合最多动作数（防死循环）
HQ_HP = 20
JOB = {}


# ---------- 进程初始化：接上本机内核、登记项目新卡 ----------
def setup(job):
    JOB.update(job)
    os.environ['KARDS_LOG_DIR'] = os.path.dirname(job['ai_mods'])
    home = job['home']
    for d in ('proxy', 'native'):
        p = os.path.join(home, d)
        if p not in sys.path:
            sys.path.insert(0, p)
    os.environ['KARDS_AI_MODS'] = job['ai_mods']
    import card_db
    used = set(card_db.NAME2CODE.values())
    letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
    free = (a + b for a in letters for b in letters if a + b not in used)
    for name, v in job.get('cards', {}).items():
        card_db.DB[name] = {
            'id': None, 'type': v.get('type') or 'order', 'kredits': v.get('kredits') or 0,
            'attack': v.get('attack') or 0, 'defense': v.get('defense') or 0, 'op': v.get('op') or 0,
            'attrs': set(v.get('attrs') or ()), 'faction': v.get('faction'), 'text': v.get('text') or '',
            'text_zh': v.get('text_zh') or '', 'reserved': False, 'rarity': v.get('rarity') or 'Standard',
            'title_zh': v.get('title_zh') or '',
        }
        if not card_db.NAME2CODE.get(name):       # 没装进 KAFAKA 的新卡：给个临时卡组码，只在这次对局里用
            c = next(free)
            card_db.NAME2CODE[name] = c
            card_db._codes.setdefault(c, []).append(name)
    import deck_mods
    original_run = deck_mods._run
    def capture(path, modname, *args, **kwargs):
        module = original_run(path, modname, *args, **kwargs)
        if modname.startswith('kmod_cards_') and getattr(module, '_kmod_skipped', None):
            JOB.setdefault('skipped_models', {})[modname[len('kmod_cards_'):]] = module._kmod_skipped
        return module
    deck_mods._run = capture
    import ai_decks
    for name in job.get('cards', {}):
        ai_decks.CODE2NAME.setdefault(card_db.NAME2CODE[name], name)
    import decks         # 导入时 deck_mods 从 KARDS_AI_MODS 加载项目的卡组
    deck_mods._run = original_run
    if job.get('overlay'):
        import deck_mods
        deck_mods._run(job['overlay'], 'arena_experimental_models')


def status():
    import deck_mods
    skipped = {key: dict(value) for key, value in getattr(deck_mods, 'CARD_SKIPPED', {}).items()}
    for key, value in JOB.get('skipped_models', {}).items():
        skipped.setdefault(key, {}).update(value)
    return {'decks': deck_mods.STATUS, 'cards': deck_mods.CARD_ERRORS, 'skipped_models': skipped}


# ---------- 对局状态（同 lab_ai/arena.py） ----------
def other(s):
    return 'right' if s == 'left' else 'left'


def _real(c, slot=None):
    c.real = c
    if slot is not None:
        c.slot = slot
    return c


def _mk(name, loc, side, cid, **kw):
    from sim import SC
    c = SC.new(name, side, cid, loc)
    c.real, c.can_attack, c.can_move = None, True, True
    c.slot = cid
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def draw_real(world, deck, side, n=1):
    import sim_rules as R
    from sim import SC, HAND_MAX
    for _ in range(n):
        if not deck[side]:
            R.fatigue(world, side)
            continue
        name = deck[side].pop()
        world.deck_n = dict(world.deck_n, **{side: len(deck[side])})
        hand = world.side[side]['hand']
        if len(hand) >= HAND_MAX:
            continue
        hand.append(_real(SC.new(name, side, world.new_id(), 'hand_' + side), len(hand)))


def sync_draws(world, deck):
    """效果里 R.draw 只给手牌塞“未知牌”并扣牌库张数：这里换成牌库里真实的牌"""
    from sim import SC, UNKNOWN
    for s in SIDES:
        target = world.deck_n.get(s)
        while target is not None and len(deck[s]) > target:
            nm = deck[s].pop()
            for i, c in enumerate(world.side[s]['hand']):
                if c.name == UNKNOWN:
                    world.side[s]['hand'][i] = _real(SC.new(nm, s, c.id, c.loc), c.slot)
                    break


def masked_view(world, me):
    """规划器看到的局面：对方手牌只剩张数"""
    from sim import SC, UNKNOWN
    e = other(me)
    en = dict(world.side[e])
    en['hand'] = [_real(SC.new(UNKNOWN, e, c.id, c.loc), c.slot) for c in world.side[e]['hand']]
    return {'turn': world.turn, 'playing': me, 'client': e, 'front_full': False,
            'side': {me: world.side[me], e: en}}


def new_game(plan, rng, first, levels):
    import ai_decks
    import buffs
    from sim import SC, card_db
    deck, opened = {}, {}
    for s in SIDES:
        # 和线上一样：mod 卡组按难度另配的卡表（deck.toml 的 levels）优先
        code = (getattr(plan[s], 'DECK_CODES', None) or {}).get(levels[s]) or plan[s].DECK_CODE
        d = list(ai_decks.parse_deck_code(code)[0])
        rng.shuffle(d)
        if buffs.LEVELS[levels[s]]['opening'] and getattr(plan[s], 'OPENING', None):
            d = buffs.opening(d, plan[s], rng, n=5)
            n = 4 if s == first else 5
            opened[s] = d[:n]
            d = d[n:][::-1]
        deck[s] = d
    cid = iter(range(100, 9999))
    side = {}
    for s in SIDES:
        n = 4 if s == first else 5
        hand_names = opened[s] if s in opened else [deck[s].pop() for _ in range(n)]
        if s not in opened:
            mk = getattr(plan[s], 'mulligan_keep', None)
            keep = mk() if callable(mk) else getattr(plan[s], 'keep', None)
            if keep is not None:
                for i, nm in enumerate(hand_names):
                    if deck[s] and not keep(nm, (card_db.get(nm) or {}).get('kredits')):
                        j = rng.randrange(len(deck[s]))
                        hand_names[i], deck[s][j] = deck[s][j], nm
        hand = [_real(SC.new(nm, s, next(cid), 'hand_' + s), i) for i, nm in enumerate(hand_names)]
        hq = _mk(plan[s].HQ, 'support_' + s, s, next(cid), df=HQ_HP, slot=-1)
        hq.type = 'location'
        hq.real = hq
        side[s] = {'hand': hand, 'support': [], 'front': [], 'kredits': 0, 'max_kredits': 0, 'hq': hq}
    return {'turn': 1, 'playing': first, 'client': other(first), 'front_full': False, 'side': side}, deck


def apply_buffs(world, deck, me, lv, memo, plan, rng):
    """难度加成：用线上 buffs.plan_turn 算出加什么，在对局状态上直接执行"""
    import buffs
    from sim import SC, HAND_MAX
    if lv == 'normal':
        return
    memo['ai_turn'] = memo.get('ai_turn', 0) + 1
    my = world.side[me]
    for kind, arg in buffs.plan_turn(lv, world, me, memo, plan, rng):
        if kind == 'hq':
            my['hq'].df += arg
            memo['buff_hq_done'] = True
        elif kind == 'player_hq':
            world.side[other(me)]['hq'].df += arg
            memo['buff_player_hq_done'] = True
        elif kind == 'print':
            if len(my['hand']) < HAND_MAX:
                my['hand'].append(_real(SC.new(arg, me, world.new_id(), 'hand_' + me), len(my['hand'])))
        elif kind == 'draw':
            draw_real(world, deck, me, 1)
        elif kind == 'kredit':
            my['kredits'] += 1


def winner_of(world):
    dead = [s for s in SIDES if world.side[s]['hq'].df <= 0]
    if len(dead) == 2:
        return 'draw'
    return other(dead[0]) if dead else None


def _mod_frames(ex):
    """异常堆栈里属于 mod 代码（deck.py / cards.py）的几帧，没有就给最后一帧"""
    tb = traceback.extract_tb(ex.__traceback__)
    root = os.path.normcase(os.path.abspath(JOB['ai_mods']))
    own = [f for f in tb if os.path.normcase(os.path.abspath(f.filename)).startswith(root)]
    pick = own[-3:] or tb[-1:]
    def rel(p):
        if not own:
            return os.path.basename(p)
        parts = os.path.relpath(p, JOB['ai_mods']).replace(os.sep, '/').split('/', 1)   # <mod 编号>/decks/... -> ai/decks/...
        return 'ai/' + parts[-1]
    return [f'{rel(f.filename)}:{f.lineno} {f.name}: {(f.line or "").strip()}' for f in pick], bool(own)


def action_data(action):
    if not action:
        return {'kind': 'end'}
    kind, card, *args = action
    target = args[0] if args else None
    return {'kind': kind, 'card': card.name, 'id': card.id,
            'target': getattr(target, 'id', target), 'option': args[1] if len(args) > 1 else None}


def snapshot(view):
    def describe(card):
        return {key: getattr(card, key, None) for key in ('id', 'name', 'atk', 'df', 'op', 'cost', 'guard', 'pinned', 'armor')}
    return {side: {'hq': describe(state['hq']), 'kredits': state['kredits'],
                   **{zone: list(map(describe, state[zone])) for zone in ('hand', 'front', 'support')}}
            for side, state in view['side'].items()}


def alternatives(view, side, log, plan):
    import planner
    from sim import Sim
    state = random.getstate()
    try:
        sim = Sim(view, side, log)
        context = planner.make_ctx(sim, plan)
        base = planner.evaluate(sim, plan, context)
        rows = []
        for candidate in planner.R.legal(sim):
            outcomes, _ = planner._outcomes(sim, candidate)
            delta = sum(planner.evaluate(out, plan, context) - base for out in outcomes) / len(outcomes)
            rows.append(dict(action_data(candidate), delta=round(delta, 3)))
        return sorted(rows, key=lambda row: -row['delta'])
    finally:
        random.setstate(state)


def decide(view, side, log, plan, stats, trace):
    import decks
    import live_ai
    import planner
    mode = JOB['mode']
    decks.ACTIVE = plan
    start = time.perf_counter()
    error = None
    if mode == 'live':
        live_ai.LAST.clear()
        action = live_ai.decide(view, side, log)
        via = live_ai.LAST.get('via', 'unknown')
        scores = live_ai.LAST.get('value')
        error = live_ai.LAST.get('v7_error') or live_ai.LAST.get('error')
        if via == 'planner' and not error:
            error = 'V7 未启用、跳过或未通过复核'
    else:
        engine = planner if mode == 'classic' else live_ai.v7_live._load()
        action, score, base, _ = engine.plan_turn(view, side, log, plan, time_limit=JOB['step_s'])
        via, scores = mode, (score, base)
    elapsed = round((time.perf_counter() - start) * 1000, 2)
    stats[via] = stats.get(via, 0) + 1
    if error:
        stats['fallbacks'] = stats.get('fallbacks', 0) + 1
    if trace is not None:
        row = dict(turn=view['turn'], side=side, via=via, scores=scores, ms=elapsed,
                   reason=error, action=action_data(action), state=snapshot(view))
        trace.append(row)
        if JOB['trace'] == 'full':
            try:
                row['classic_one_step'] = alternatives(view, side, log, plan)
            except Exception as exc:
                row['analysis_error'] = str(exc)
    return action


def play_game(args):
    """一局：mine 是项目卡组，opp 是对手。mine_first 决定先后手。返回结果字典"""
    seed, opp, mine_first = args
    import decks
    import live_ai
    import planner as P
    import sim_rules as R
    from sim import Sim, UNKNOWN
    rng = random.Random(seed)
    random.seed(seed)
    stats = {}
    trace = [] if JOB['trace'] != 'off' else None
    me_deck = JOB['deck']
    pm, po = decks.load(me_deck), decks.load(opp)
    if pm is None or po is None:
        return {'error': f'卡组加载失败：{me_deck if pm is None else opp}'}
    mine = 'left' if mine_first else 'right'
    plan = {mine: pm, other(mine): po}
    level = {mine: JOB.get('level', 'normal'), other(mine): JOB.get('opp_level', 'normal')}
    errs, plays, idle = [], {}, [0, 0, 0]
    seen, held = set(), {}      # 本卡组拿到过的每张牌 (卡名, id)；每张牌在回合结束时还在手里的次数
    try:
        st, deck = new_game(plan, rng, 'left', level)
    except Exception as ex:
        fr, own = _mod_frames(ex)
        return {'error': f'开局失败 {type(ex).__name__}: {ex}', 'where': fr}
    memos = {s: {} for s in SIDES}
    prev, turn_no, win, world = st, 0, None, None
    for t in range(MAX_TURNS * 2):
        me = SIDES[t % 2]
        turn_no += 1
        memo = memos[me]
        memo['deck_n'] = {s: len(deck[s]) for s in SIDES}
        tlog = live_ai.TurnLog(prev, me)
        tlog.memo = memo
        world = Sim(prev, me, tlog)
        for s in SIDES:
            for c in world.side[s]['hand'] + world.side[s]['support'] + world.side[s]['front'] + [world.side[s]['hq']]:
                c.real = c
        world.turn = turn_no
        world.ctx = {'plan': plan[me]}
        my = world.side[me]
        my['max_kredits'] = min(12, my['max_kredits'] + 1)
        my['kredits'] = my['max_kredits']
        if t:
            draw_real(world, deck, me, 1)
        apply_buffs(world, deck, me, level[me], memo, plan[me], rng)
        win = winner_of(world)
        for _step in range(MAX_STEPS):
            if win:
                break
            if me == mine:
                seen.update((c.name, c.id) for c in my['hand'] if c.name != UNKNOWN)
            view = masked_view(world, me)
            try:
                a = decide(view, me, tlog, plan[me], stats, trace)
            except Exception as ex:
                # 线上这时退回兜底打法；这里记下来、结束本回合
                fr, own = _mod_frames(ex)
                errs.append({'side': 'mine' if me == mine else 'opp', 'turn': (turn_no + 1) // 2,
                             'msg': f'{type(ex).__name__}: {ex}', 'where': fr, 'mod': own})
                a = None
            if a is None:
                break
            if me == mine and a[0] in ('play', 'deploy'):
                plays[a[1].name] = plays.get(a[1].name, 0) + 1
            live_ai.record(tlog, a)
            P.make_ctx(world, plan[me])
            R.apply(world, a)
            sync_draws(world, deck)
            tlog.carry(world)
            if a[0] == 'play':
                tlog.rebase(world, me)
            win = winner_of(world)
        if me == mine:
            for c in my['hand']:
                if c.name != UNKNOWN:
                    seen.add((c.name, c.id))
                    held[c.name] = held.get(c.name, 0) + 1
        if me == mine and my['max_kredits'] >= 8:
            idle[0] += my['kredits']
            idle[1] += 1
            idle[2] += 1 if (my['kredits'] >= 4 and any(c.name != UNKNOWN and c.cost is not None and c.cost <= my['kredits']
                                                        for c in my['hand'])) else 0
        if win:
            break
        for u in world.units(me):
            u.pinned = False
        prev = world
    if win is None:
        d = world.side['left']['hq'].df - world.side['right']['hq'].df
        win = 'left' if d >= 3 else ('right' if d <= -3 else 'draw')
    result = 'draw' if win == 'draw' else ('win' if win == mine else 'loss')
    got = {}
    for n, _cid in seen:
        got[n] = got.get(n, 0) + 1
    return {'seed': seed, 'opp': opp, 'first': mine_first, 'result': result, 'turns': (turn_no + 1) // 2,
            'routes': stats, 'trace': trace,
            'hq': [world.side[mine]['hq'].df, world.side[other(mine)]['hq'].df],
            'errors': errs[:20], 'n_errors': len(errs), 'plays': plays, 'idle': idle, 'got': got, 'held': held}


def coverage(names):
    """卡表里 AI 不认识效果的牌（同游戏日志里的 [覆盖率]）"""
    import audit
    import card_rules
    out = {}
    for n in sorted(set(names)):
        if n and not audit.modeled(n):
            out[n] = card_rules.text(n)[:160]
    return out


def scenario(spec):
    import card_db
    import decks
    import live_ai
    from sim import Sim
    if not isinstance(spec, dict) or set(spec) - {'left', 'right', 'turn', 'expect'}:
        raise ValueError('局面只接受 left、right、turn、expect')
    expected = spec.get('expect', {})
    if not isinstance(expected, dict) or set(expected) - {'kind', 'card', 'target', 'option', 'id'}:
        raise ValueError('expect 可指定 kind、card、target、option、id')
    random.seed(JOB['seed'])
    plan = decks.load(JOB['deck'])
    state, _ = new_game({'left': plan, 'right': plan}, random.Random(JOB['seed']), 'left', dict.fromkeys(SIDES, 'normal'))
    state['turn'] = int(spec.get('turn', 1))
    next_id = 1000
    for side in SIDES:
        data = spec.get(side, {})
        if not isinstance(data, dict) or set(data) - {'hq', 'kredits', 'hand', 'front', 'support'}:
            raise ValueError(f'{side} 字段错误')
        current = state['side'][side]
        current['hq'].df = int(data.get('hq', HQ_HP))
        current['kredits'] = current['max_kredits'] = int(data.get('kredits', 0))
        for zone in ('hand', 'support', 'front'):
            current[zone] = []
            items = data.get(zone, [])
            if not isinstance(items, list):
                raise ValueError(f'{side}.{zone} 需要数组')
            for slot, item in enumerate(items):
                card = {'name': item} if isinstance(item, str) else dict(item)
                name = card.pop('name')
                if not card_db.get(name) or set(card) - {'atk', 'df', 'op', 'cost', 'guard', 'pinned', 'armor', 'blitz'}:
                    raise ValueError(f'卡名或字段无效：{name}')
                location = 'front' if zone == 'front' else zone + '_' + side
                unit = _mk(name, location, side, next_id, **card)
                current[zone].append(_real(unit, slot))
                next_id += 1
    log = live_ai.TurnLog(state, 'left')
    world = Sim(state, 'left', log)
    view = masked_view(world, 'left')
    trace, routes = [], {}
    action = action_data(decide(view, 'left', log, plan, routes, trace))
    passed = all(action.get(key) == value for key, value in expected.items())
    return dict(action=action, expected=expected, passed=passed, trace=trace, routes=routes)


def main():
    job_path, out_path = sys.argv[1], sys.argv[2]
    with open(job_path, encoding='utf-8') as f:
        job = json.load(f)
    setup(job)
    st = status()
    res = {'status': st, 'settings': {key: job[key] for key in ('mode', 'seed', 'games', 'step_s', 'level', 'opp_level', 'trace')}}
    res['settings']['experimental_models'] = bool(job.get('overlay'))
    d = st['decks'].get(job['deck'])
    import live_ai
    if job['mode'] == 'v7' and getattr(live_ai, 'v7_live', None) is None:
        res['fatal'] = '本机内核没有 V7 适配层'
    elif d is None or d.get('error'):
        res['fatal'] = (d or {}).get('error') or f'项目里没有卡组 {job["deck"]}'
    elif job.get('scenario') is not None:
        try:
            res['scenario'] = scenario(job['scenario'])
        except Exception as exc:
            res['fatal'] = f'局面执行失败：{type(exc).__name__}: {exc}'
    else:
        import decks
        opps = job.get('opponents') or decks.listed()
        bad = [o for o in opps if o not in decks.PLANS]
        if bad:
            res['fatal'] = f'没有这些对手卡组：{"、".join(bad)}；可用：{"、".join(decks.listed())}'
        else:
            plan = decks.load(job['deck'])
            res['deck_list'] = sorted(set(getattr(plan, 'DECK_LIST', [])))
            res['coverage'] = coverage(res['deck_list'])
            jobs = [(job.get('seed', 7000) + i // 2, o, i % 2 == 0) for o in opps for i in range(job['games'])]
            t0 = time.time()
            n = max(1, min(job.get('workers') or os.cpu_count() or 2, 14, len(jobs)))
            if n == 1:
                res['games'] = [play_game(j) for j in jobs]
            else:
                from concurrent.futures import ProcessPoolExecutor
                with ProcessPoolExecutor(max_workers=n, initializer=setup, initargs=(job,)) as ex:
                    res['games'] = list(ex.map(play_game, jobs, chunksize=2))
            res['seconds'] = round(time.time() - t0, 1)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False)


if __name__ == '__main__':
    main()
