# -*- coding: utf-8 -*-
"""后台读取国服 2.4.2.2 碰撞资源。只导出材料范围和少量表面样本。"""
from __future__ import unicode_literals, division

import math
import os
import struct
from collections import Counter
from .sanitize import to_unicode


def surface(blob, mesh, table, lo, hi):
    # 单分区的共享顶点按 XYZ 各 21/21/22 位量化。跳过局部压缩顶点及多分区。
    section, faces, indices, packed, shared = struct.unpack_from('<5I', blob, mesh + 64)
    if not shared or not indices or table[section][2] != 1:
        return []
    offset, count = table[faces][1:]
    start, size = table[indices][1:]
    base, length = table[shared][1:]
    local = table[packed][2] if packed else 0
    points = []
    for i in range(min(count, 64)):
        ids = struct.unpack_from('<4B', blob, offset + i * 4)
        if min(ids) < local or max(ids) >= local + size:
            continue
        vertices = []
        for idx in ids:
            ref = struct.unpack_from('<H', blob, start + 2 * (idx - local))[0]
            if ref >= length:
                return []
            q = struct.unpack_from('<Q', blob, base + 8 * ref)[0]
            ratios = ((q & 2097151)/2097151, ((q >> 21) & 2097151)/2097151, (q >> 42)/4194303)
            vertices.append([a + f*(b-a) for a, b, f in zip(lo, hi, ratios)])
        a, b, c, d = vertices
        u, v = [[y-x for x, y in zip(a, p)] for p in (b, c)]
        normal = [u[j]*v[k]-u[k]*v[j] for j,k in ((1,2),(2,0),(0,1))]
        scale = math.sqrt(sum(x*x for x in normal))
        if scale < 1e-7:
            continue
        points.append(dict(point=[round((x+y+z)/3, 5) for x,y,z in zip(a,b,c)],
                           normal=[round(x/scale, 5) for x in normal]))
        if len(points) == 3:
            break
    return points


def decode(raw):
    # 只接受验证过的 TAG0 版本、根容器和 Collision Physics Data，排除触发器。
    if raw[4:8] != b'TAG0' or raw[16:24] != b'20200200' or raw[28:32] != b'DATA':
        raise ValueError('format')
    end = 24 + (struct.unpack_from('>I', raw, 24)[0] & 0x3fffffff)
    blob = raw[32:end]
    index = raw.index(b'ITEM', raw.index(b'INDX', end))
    size = struct.unpack_from('>I', raw, index-4)[0] & 0x3fffffff
    if size < 20 or index + size - 4 > len(raw):
        raise ValueError('table')
    table = [struct.unpack_from('<III', raw, k) for k in range(index+4, index+size-4, 12)]

    def ref(at):
        idx = struct.unpack_from('<I', blob, at)[0]
        if not idx or idx >= len(table):
            raise ValueError('reference')
        return table[idx][1:]

    def label(at):
        start, length = ref(at)
        return blob[start:start+length].rstrip(b'\0').decode('ascii')

    root, unused = ref(table[1][1])
    container, unused = ref(root+8)
    handles, count = ref(container+4)
    out = []
    for i in range(min(32, count)):
        handle, unused = ref(handles + 4*i)
        if label(handle+4) != 'Collision Physics Data':
            continue
        system, unused = ref(handle)
        bodies, total = ref(system+8)
        for j in range(min(total, 256)):
            body = bodies + 160*j
            name = label(body+20)
            if not name.startswith('s_'):
                continue
            shape, unused = ref(body)
            mesh, unused = ref(shape+28)
            low = struct.unpack_from('<3f', blob, mesh+16)
            high = struct.unpack_from('<3f', blob, mesh+32)
            if not all(-100 < a <= b < 100 for a,b in zip(low, high)):
                continue
            entry = dict(name=name[2:], bounds=[[round(x,5) for x in p] for p in (low,high)])
            try:
                entry['samples'] = surface(blob, mesh, table, low, high)
            except (IndexError, ValueError, struct.error):
                entry['samples'] = []
            out.append(entry)
    return out

def parts(row):
    for key in ('hulls', 'chassis', 'turrets'):
        for part in row.get(key, []):
            yield key, part
            if key == 'turrets':
                for gun in part.get('guns', []) + part.get('secondaryGuns', []):
                    yield 'guns', gun


def scan(rows, names, wait, folder='res/packages'):
    import zipfile
    paths, fallback, counts = {}, {}, Counter()
    for row in rows:
        code = row.get('base', {}).get('name', '').split(':')[-1].lower()
        for key, part in parts(row):
            if not part.get('materials'):
                continue
            path = part.get('collisionPath', '').lower().replace('\\', '/')
            path = path[path.find('vehicles/'):] if 'vehicles/' in path else ''
            if path:
                path = path.replace('/collision/', '/collision_client/')
                paths.setdefault(path.rsplit('.',1)[0], []).append(part)
            if key == 'hulls' and len(row[key]) == 1 and code:
                fallback.setdefault(code, []).append(part)
    ids = {v:k for k,v in names.items()}
    for file_name in sorted(os.listdir(folder)):
        if not file_name.startswith('vehicles_') or '_hd' in file_name or not file_name.endswith('.pkg'):
            continue
        wait()
        try:
            with zipfile.ZipFile(os.path.join(folder, file_name)) as archive:
                for item in archive.infolist():
                    if not item.filename.endswith('.havok') or item.file_size > 8388608:
                        continue
                    path = to_unicode(item.filename).lower()
                    if '/collision_client/' not in path:
                        continue
                    targets = paths.get(path[:-6], [])
                    candidates = fallback.get(path.split('/')[-3], []) if path.endswith('/hull.havok') else []
                    if not targets and not candidates:
                        continue
                    wait()
                    try:
                        shapes = decode(archive.read(item))
                        counts['decoded' if shapes else 'empty'] += 1
                    except Exception as exc:
                        counts['decode.' + type(exc).__name__] += 1
                        continue
                    for p in targets + candidates:
                        exact = any(p is t for t in targets)
                        if not exact and 'collisionMap' in p:
                            continue
                        matches = []
                        for shape in shapes:
                            key = ids.get(shape['name'])
                            mat = p['materials'].get(key)
                            if mat and mat.get('armor') is not None:
                                matches.append(dict(shape, material=key, armor=mat['armor']))
                        if matches and (exact or set(m['name'] for m in matches) == set(names.get(k) for k in p['materials'])):
                            p['collisionMap'] = dict(source=path, method='descriptor' if exact else 'uniqueHullCandidate',
                                regions=matches, unmatched=len(shapes)-len(matches))
        except Exception as exc:
            counts['archive.' + type(exc).__name__] += 1
    for row in rows:
        maps = [p['collisionMap'] for k,p in parts(row) if 'collisionMap' in p]
        if maps:
            counts['vehicles'] += 1
            counts['unowned'] += row.get('inventory') is False
            counts['exactVehicles'] += any(m['method']=='descriptor' for m in maps)
            regions = [r for m in maps for r in m['regions']]
            counts['regions'] += len(regions)
            counts['samples'] += sum(len(r['samples']) for r in regions)
            counts['sampledUnowned'] += row.get('inventory') is False and any(r['samples'] for r in regions)
    return dict(counts)
