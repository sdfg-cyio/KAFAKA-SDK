"""按类型和目标选择骨架，登记 1.62 的标准事件。"""
import struct
from pathlib import Path

from kafaka.ue import composer, kfx, ue4_uasset
from . import keywords
from .project import ProjectError


SHELLS = {
    'infantry': {
        'none': 'ANZAC/units/card_unit_4th_brigade_nz',
        'unit': 'Britain/NavalWarfare/units/card_unit_queens_own',
        'friendly_unit': 'Germany/BloodIron/units/card_unit_62_infantry_regiment',
        'enemy_unit': 'Britain/CovertOp/units/card_unit_no_9_commando',
        'any_target': 'Britain/Allegiance/units/card_unit_welsh_guards',
    },
    'order': {
        'none': 'ANZAC/events/card_event_aans',
        'unit': 'Britain/Allegiance/events/card_event_grounded',
        'friendly_unit': 'Britain/NavalWarfare/events/card_event_chain_home',
        'enemy_unit': 'Britain/Base/events/card_event_monty',
    },
    'artillery': {
        'none': 'Britain/Base/units/card_unit_3_7_inch_aa_gun',
        'enemy_unit': 'Britain/Allegiance/units/card_unit_4_5_inch_medium_gun',
    },
    'fighter': {
        'none': 'Britain/WorldAtWar/units/card_unit_spitfire_mk_iia',
        'enemy_ground_unit': 'Germany/Breakthrough/units/card_unit_fw_190_f',
        'friendly_ground_unit': 'Poland/units/card_unit_spitfire_mk_v_pol',
    },
    'bomber': {
        'none': 'Britain/Allegiance/units/card_unit_manchester_ia',
        'friendly_unit': 'Britain/WorldAtWar/units/card_unit_tiger_moth',
        'enemy_unit': 'Japan/Allegiance/units/card_unit_d4y_suisei',
    },
    'tank': {'none': 'Germany/Allegiance/units/card_unit_panzer_iii_h'},
}

DIRECT = {
    'OnPlayedFromHand': 'ANZAC/units/card_unit_14th_brigade_nz',
    'OnDestroyed': 'Italy/units/card_unit_5th_bersaglieri',
    'OnAfterAttack': 'ANZAC/units/card_unit_dingo_armored_car',
    'OnBeforeAttack': 'Germany/Legions/units/card_unit_heinkel_he_115_inv',
    'OnReceiveDamage': 'Japan/Base/units/card_unit_33rd_recon',
    'OnSurvivedCombat': 'Britain/BloodIron/units/card_unit_bloody_eleventh',
    'OnMoveToFrontline': 'France/units/card_unit_2e_zouaves',
    'OnFullyRepaired': 'USA/Breakthrough/units/card_unit_60th_infantry_regiment',
    'OnAfterChangeAttack': 'Germany/NavalWarfare/units/card_unit_sd_kfz_10_38',
    'OnAfterGainDefense': 'Soviet/CovertOp/units/card_unit_su_100',
}
LISTEN = {
    'OnStartOfTurn': 'Britain/Homefront/units/card_unit_britain_25_pounder_home',
    'OnEndOfTurn': 'Britain/Breakthrough/units/card_unit_short_sunderland',
    'OnOtherCardPlayedFromHand': 'ANZAC/units/card_unit_16th_infantry_brigade',
    'OnOtherCardReceiveDamage': 'Soviet/Allegiance/units/card_unit_34th_guards',
    'OnOtherCardDealDamage': 'Britain/BrothersInArms/units/card_unit_blenheim_mk_i',
    'OnOtherCardDiscarded': 'Japan/Base/units/card_unit_nakajima_b5n',
    'OnOtherCardRevealed': 'Soviet/CovertOp/units/card_unit_186th_recon_company',
    'OnOtherCardMoveToFrontline': 'Poland/units/card_unit_37mm_bofors_gun',
    'OnAfterOtherCardAttacks': 'Britain/BloodIron/units/card_unit_70th_brigade',
    'OnAfterOtherCardGainDefense': 'Britain/CallToArms/units/card_unit_essex_regiment',
    'OnAfterOtherCardChangeAttack': 'Germany/BloodIron/units/card_unit_panzer_iv_h',
    'OnOtherCardSuppressed': 'USA/NavalWarfare/units/card_unit_the_123s',
    'OnOtherCardSalvaged': 'Japan/WinterWar/units/card_unit_winter_regiment',
    'OnOtherCardBecomingVeteran': 'ANZAC/units/card_unit_maori_battalion',
    'OnOtherCardSurvivedCombat': 'Britain/BloodIron/units/card_unit_slashers',
    'OnOtherCardForecasted': 'ANZAC/units/card_unit_2_2nd_pioneers',
    'OnOtherUnitPinned': 'Britain/Allegiance/units/card_unit_cromwell_mk_iv',
    'OnOtherCardLoseSmokescreen': 'Japan/BloodIron/units/card_unit_hirosaki_regiment',
    'OnBeforeUnitsFight': 'Germany/CallToArms/units/card_unit_580_infantry_regiment',
    'OnBeforeOtherCardDestroyed': 'Germany/Base/units/card_unit_marder_iii_h',
    'OnIntelTriggered': 'Britain/Legions/units/card_unit_intel_fusiliers',
}
SOURCES = DIRECT | LISTEN


def resolve(card):
    kind = card.get('type')
    target = card.get('target', 'none')
    if 'base' in card:
        raise ProjectError('type 与 base 二选一；手选底板自带目标规则')
    if not isinstance(kind, str) or kind not in SHELLS:
        raise ProjectError('type 可选：' + '、'.join(SHELLS))
    if not isinstance(target, str) or target not in SHELLS[kind]:
        raise ProjectError(f'{kind} 支持的 target：' + '、'.join(SHELLS[kind]) + '；其他规则用 hooks 查手选底板')
    required = ['nation', 'kredits']
    stats = ['attack', 'defense', 'operation_cost']
    if kind != 'order':
        required.extend(stats)
    elif any(field in card for field in stats):
        raise ProjectError('指令不填 attack、defense、operation_cost')
    missing = [key for key in required if key not in card]
    if missing:
        raise ProjectError('自动组装缺少 ' + '、'.join(missing))
    if 'effect' in card or 'choose' in card:
        raise ProjectError('type 使用 [effects]；effect 或 choose 请手选 base')
    effects = card.setdefault('effects', {})
    if isinstance(effects, dict):
        if any(isinstance(spec, dict) and spec.get('mode') == 'before' for spec in effects.values()):
            raise ProjectError('自动组装不沿用骨架效果；before 请手选 base')
        effects.setdefault('OnPlayedFromHand', '')
        if kind == 'order' and not has_code(effects['OnPlayedFromHand']):
            raise ProjectError('自动组装的指令须写 OnPlayedFromHand')
        if target != 'none' and not has_code(effects['OnPlayedFromHand']):
            raise ProjectError('指定 target 时须写 OnPlayedFromHand 效果')
    card['base'] = SHELLS[kind][target]
    card.setdefault('keywords', [])
    card.setdefault('heavy_armor', 0)


def has_code(spec):
    code = spec.get('code') if isinstance(spec, dict) else spec
    return isinstance(code, str) and any(line.split('#')[0].strip() for line in code.splitlines())


def register(asset, name, effects, auto, unit):
    raw = bytes(asset.export_blobs[1])
    cursor, props, shift, spans, limit = keywords._walk(asset, raw, name)
    fields = dict(props)
    changes = []

    def change(field, value):
        number = keywords.FIELD_NO[field]
        composer.require(number < limit, f'无法定位 {field}')
        index = number + shift
        offset = spans[max(key for key in spans if key < index)][1]
        begin, end = spans.get(index, (offset, offset))
        if value:
            fields[index] = 0
        else:
            fields.pop(index, None)
        changes.append((begin, end, index, value))

    if auto or effects.keys() & LISTEN.keys():
        registrations = []
        index = keywords.FIELD_NO['usedTriggers'] + shift
        if not auto and index in spans:
            begin, end = spans[index]
            registrations.extend(struct.iter_unpack('<ii', raw[begin+4:end]))
        for event in effects:
            if event in LISTEN:
                key = 'OnStartofTurn' if event == 'OnStartOfTurn' else event
                entry = (asset.add_name('ERegisteredCardFunction::' + key), 0)
                if entry not in registrations:
                    registrations.append(entry)
        value = composer.pack(len(registrations)) + b''.join(composer.pack(*entry) for entry in registrations)
        change('usedTriggers', value if registrations else b'')
    if unit:
        for event, field in [('OnPlayedFromHand', 'hasDeployment'), ('OnDestroyed', 'hasDestruction')]:
            if auto or event in effects:
                change(field, b'\x01' if has_code(effects.get(event)) else b'')
    result = bytearray(ue4_uasset.encode_uv_header(sorted(fields.items())))
    for begin, end, _, value in sorted(changes):
        result += raw[cursor:begin] + value
        cursor = end
    asset.export_blobs[1] = result + raw[cursor:]
    _, _, _, after, _ = keywords._walk(asset, bytes(asset.export_blobs[1]), name)
    for _, _, index, value in changes:
        begin, end = after.get(index, (0, 0))
        composer.require(asset.export_blobs[1][begin:end] == value, '事件登记回读失败')


def compile_effects(asset, card, kind, root):
    effects = card['effects']
    existing = kfx.Fx(asset).events()
    auto = 'type' in card
    missing = [event for event in effects if event not in existing]
    if not auto and not missing:
        kfx.apply(asset, effects)
        return []
    if auto and set(existing) != {'OnPlayedFromHand'}:
        raise kfx.FxError('自动骨架事件发生变化，请重新核对版本')
    donors = {}
    for event in missing:
        if event not in SOURCES or any(asset.get_export_name(index) == event for index in range(len(asset.exports))):
            raise kfx.FxError(f'{event} 无可移植入口；用 capabilities 查目录，或 hooks {event} 查原生底板')
        path = Path(root, 'kards/Content/Blueprints/Cards', SOURCES[event] + '.uasset')
        donors[event] = ue4_uasset.UAsset.from_file(str(path))
    register(asset, card['base'].split('/')[-1], effects if auto else {key: effects[key] for key in missing}, auto, kind != 'order')
    composer.compose(asset, effects, donors)
    return missing
