"""KAFAKA 1.62：移植标准事件入口，效果正文交给 kfx 生成。"""
import struct

from . import kfx
from .proptable import parse_function, parse_prop
from .ue4_uasset import UAsset


def pack(*values):
    return struct.pack(f'<{len(values)}i', *values)


def read(data, offset):
    return struct.unpack_from('<i', data, offset)[0]


def require(condition, reason):
    if not condition:
        raise kfx.FxError('事件组装：' + reason)


def dependencies(asset):
    tail = asset.summary_tail
    count = len(asset.exports)
    start = (count + 1) * 4
    require(asset.exp_stride == 96 and len(tail) == 132 and read(tail, 32) == 1
            and read(tail, 88) == asset.dep_off + start - 4
            and read(tail, 112) == asset.dep_off + start
            and asset.trailing_uasset[:start] == bytes(start)
            and len(asset.trailing_uasset) == start + 4 * read(tail, 108), '不支持此依赖表布局')
    groups = []
    for row in asset.exports:
        index, *sizes = struct.unpack_from('<5i', row, 76)
        require(index >= 0 and min(sizes) >= 0 and index + sum(sizes) <= read(tail, 108), '预加载索引越界')
        parts = []
        for size in sizes:
            parts.append(list(struct.unpack_from(f'<{size}i', asset.trailing_uasset, start + index * 4)))
            index += size
        groups.append(parts)
    return groups


def write_dependencies(asset, groups):
    items = []
    for row, parts in zip(asset.exports, groups, strict=True):
        struct.pack_into('<5i', row, 76, len(items), *map(len, parts))
        for part in parts:
            items.extend(part)
    count = len(groups)
    tail = bytearray(asset.summary_tail)
    struct.pack_into('<ii', tail, 36, count, len(asset.names))
    struct.pack_into('<i', tail, 88, asset.dep_off + 4 * count)
    struct.pack_into('<ii', tail, 108, len(items), asset.dep_off + 4 * (count + 1))
    asset.summary_tail = bytes(tail)
    asset.trailing_uasset = bytearray(4 * (count + 1)) + pack(*items)


def class_tables(asset):
    data = asset.export_blobs[0]
    count = len(asset.exports) - 2
    require(data[:2] == b'\x0a\x03' and read(data, 14) == count, '蓝图子函数表无法识别')
    children = struct.unpack_from(f'<{count}i', data, 18)
    require(sorted(children) == list(range(3, count + 3)), '子函数索引不完整')
    cursor = 18 + 4 * count
    fields = read(data, cursor)
    cursor += 4
    for _ in range(fields):
        cursor = parse_prop(asset, data, cursor)[3]
    require(data[cursor:cursor+12] == pack(0, 0, count), '类函数映射布局不支持')
    cursor += 12
    entries = [data[cursor+12*i:cursor+12*i+12] for i in range(count)]
    require(sorted(bytes(item) for item in entries) == sorted(bytes(row[16:24]) + pack(index)
            for index, row in enumerate(asset.exports[2:], 3)), '函数映射与导出表不符')
    return cursor


def attach(asset, groups, donor, event, graph, marker):
    source = next(i for i in range(2, len(donor.exports)) if donor.get_export_name(i) == event)
    source_graph = kfx.Fx(donor).c.ei
    info = parse_function(donor, source)
    blob = bytearray(donor.export_blobs[source])
    row = bytearray(donor.exports[source])
    new_id = len(asset.exports) + 1
    references = {0: 0, 1: 1, source_graph + 1: graph + 1, source + 1: new_id}

    def remap(index):
        if index not in references:
            require(-len(donor.imports) <= index < 0, f'{event} 引用了来源卡私有对象 {index}')
            record = donor.imports[-index - 1].copy()
            record[4] = remap(record[4])
            for pos in (0, 2, 5):
                record[pos] = asset.add_name(donor.names[record[pos]])
            if record not in asset.imports:
                asset.imports.append(record)
            references[index] = -1 - asset.imports.index(record)
        return references[index]

    def translate(data, offset):
        data[offset:offset+4] = pack(remap(read(data, offset)))

    require(info['pre'] == 6 and blob[:6] == b'\x00\x01' + pack(0) and read(blob, 10) == 0
            and read(row, 12) == 1 and read(row, 4) == read(blob, 6), f'{event} 函数头不兼容')
    for offset in (0, 4, 8):
        translate(row, offset)
    translate(blob, 6)
    row[16:24] = pack(asset.add_name(event), 0)
    params = info['props']
    start = info['hdr'] + 8
    require(read(blob, start - 4) == 34 * len(params) + 14 and
            blob[start+34*len(params):][:6] == b'\x46' + pack(source_graph+1) + b'\x1d'
            and blob[start+34*len(params)+10:] == bytes.fromhex('16040b530008020c0000000000000000'),
            f'{event} 不是标准回调')
    frame = parse_function(asset, graph)
    locals_data = bytearray()
    for index, (kind, name, begin, end, _) in enumerate(params):
        require(kind in ('IntProperty', 'ObjectProperty', 'BoolProperty', 'FloatProperty', 'NameProperty')
                and read(blob, begin+28) == 0x94 and read(blob, begin+12) == 0, f'{event}.{name} 参数类型不支持')
        pos = start + index * 34
        require(blob[pos:pos+5] == b'\x64' + pack(1) and blob[pos+13:pos+22] == pack(source_graph+1) + b'\x00' + pack(1)
                and blob[pos+22:pos+30] == blob[begin+8:begin+16] and read(blob, pos+30) == source+1,
                f'{event}.{name} 参数传递不兼容')
        for offset in (begin, begin+8, begin+38):
            blob[offset:offset+4] = pack(asset.add_name(donor.names[read(blob, offset)]))
        if kind == 'ObjectProperty':
            translate(blob, begin+47)
        local = blob[begin:end]
        local[28:36] = pack(0, 0)
        frame_name = 'K2Node_Event_' + name
        used = {item[1] for item in frame['props']}
        suffix = 0
        while (frame_name if not suffix else f'{frame_name}_{suffix-1}') in used:
            suffix += 1
        require(suffix < 64, '同名事件参数过多')
        local[8:16] = pack(asset.add_name(frame_name), suffix)
        locals_data += local
        blob[pos+5:pos+17] = local[8:16] + pack(graph+1)
        blob[pos+22:pos+34] = blob[begin+8:begin+16] + pack(new_id)
    pos = start + 34 * len(params)
    blob[pos+1:pos+5] = pack(graph+1)
    blob[pos+6:pos+10] = pack(marker)
    graph_blob = asset.export_blobs[graph]
    graph_blob[frame['hdr']:frame['hdr']] = locals_data
    struct.pack_into('<i', graph_blob, frame['count_at'], frame['n'] + len(params))
    cursor = class_tables(asset)
    data = asset.export_blobs[0]
    count = new_id - 2
    data[cursor-4:cursor] = pack(count) + row[16:24] + pack(new_id)
    data[14:18] = pack(count, new_id)
    groups[0][1].append(new_id)
    groups.append([[remap(item) for item in part] for part in dependencies(donor)[source]])
    asset.exports.append(row)
    asset.export_blobs.append(blob)


def compose(asset, effects, donors):
    groups = dependencies(asset)
    graph = kfx.Fx(asset).c.ei
    for number, (event, donor) in enumerate(donors.items(), 1):
        attach(asset, groups, donor, event, graph, -number)
    kfx.apply(asset, effects, added=set(donors))
    write_dependencies(asset, groups)
    result = UAsset(*asset.build())
    class_tables(result)
    dependencies(result)
    compiled = kfx.Fx(result)
    entries = compiled.events()
    require(all(entries.get(event) in compiled.p.by_old for event in effects)
            and len({entries[event] for event in effects}) == len(effects), '事件入口回读失败或重叠')
    for event in donors:
        parse_function(result, next(i for i in range(result.exp_count) if result.get_export_name(i) == event))
