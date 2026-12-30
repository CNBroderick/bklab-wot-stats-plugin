# -*- coding: utf-8 -*-
"""车库第三轮，采样已驻留的正常模型。仅保留部件局部坐标，不加载或修改模型。"""
from __future__ import unicode_literals

from collections import Counter
import math

from .vehicle_probe import get, extend, pack, key_name
from .sanitize import to_unicode

# 2.4.2.2 #1019 第二轮报告中的异常车辆，按 ID 跟踪，不依赖本地化名称。
RECHECK = frozenset((8049, 9569, 9825, 22049, 22305, 23073, 23329, 32017, 32273,
                     32529, 33089, 33345, 36129, 38417, 41745, 67361, 67601,
                     69185, 69921, 72737, 112401, 1581329))
REFERENCE = frozenset((9489, 7169, 4353, 13857)) | RECHECK


def vector(v):
    vals = [round(float(v[i]), 5) for i in range(3)]
    if any(math.isnan(x) or math.isinf(x) for x in vals):
        raise ValueError('invalid vector')
    return vals


def sample(part, record, dense=False):
    manager = get(part, 'hitTesterManager')
    tester = get(manager, 'modelHitTester')
    data = record['positionProbe'] = {'status': 'noTester'}
    if tester is None:
        return
    try:
        loaded = tester.isBspModelLoaded
        if not (loaded() if callable(loaded) else loaded):
            data['status'] = 'notLoaded'
            return
        low, high = [vector(v) for v in tester.bbox]
        data['bounds'] = [low, high]
        if any(not 0 < b - a < 100 for a, b in zip(low, high)):
            data['status'] = 'invalidBounds'
            return
        hits = data['hits'] = []
        grid = (0.18, 0.5, 0.82) if dense else (0.5,)
        data['grid'] = len(grid)
        for axis in range(3):
            for u in grid:
                for v in grid:
                    start = list(low)
                    end = list(high)
                    for i, frac in [((axis + 1) % 3, u), ((axis + 2) % 3, v)]:
                        start[i] = end[i] = low[i] + frac * (high[i] - low[i])
                    start[axis] -= 0.05
                    end[axis] += 0.05
                    # 每次只发一条线段；记录交点顺序，不推测前后朝向或装甲部位。
                    for sign in (1, -1):
                        a, b = (start, end) if sign == 1 else (end, start)
                        result = tester.localHitTest(tuple(a), tuple(b), 0.0)
                        for dist, normal, cosine, kind in (result or ())[:4]:
                            point = list(a)
                            point[axis] += sign * float(dist)
                            code = key_name(kind)
                            hits.append(dict(axis='xyz'[axis], sign=sign, point=vector(point),
                                             normal=vector(normal), cosine=pack(cosine), material=code,
                                             armor=record.get('materials', {}).get(code, {}).get('armor')))
        data['status'] = 'sampled' if hits else 'noHits'
    except Exception as exc:
        data.update(status='error', error=type(exc).__name__)


def gun_heat(gun, record):
    if 'temperatureGun' not in (record.get('mechanicsParams') or {}):
        return
    out = record['thermalProbe'] = {}
    # 对照客户端面板计算函数，保留静态配置、面板估计与实战状态的区别。
    try:
        from items import params_utils
        out['panelRatePerMinute'] = pack(params_utils.getTemperatureRateOfFire(gun, False))
    except Exception as exc:
        out['rateError'] = type(exc).__name__
    try:
        from items import params_utils
        out['heatedDispersion100m'] = pack(params_utils.getHeatedShotDispersion(
            math.tan(gun.shotDispersionAngle) * 100, gun))
    except Exception as exc:
        out['dispersionError'] = type(exc).__name__


def descriptor_probe(row, descr):
    info = row['descriptor']
    if descr is None:
        info['mechanismStatus'] = 'missingDescriptor'
        return
    gun = get(descr, 'gun')
    info['mountedGunId'] = pack(get(gun, 'compactDescr'))
    info['mountedTurretId'] = pack(get(get(descr, 'turret'), 'compactDescr'))
    source = get(descr, 'mechanicsParams')
    info['mechanismContainer'] = type(source).__name__
    combined = info.get('mechanicsParams')
    if 'mechanicsParams' in info.get('probeErrors', {}):
        info['mechanismStatus'] = 'error'
    elif not combined:
        info['mechanismStatus'] = 'empty'
    elif not isinstance(combined, dict) or '_type' in combined:
        info['mechanismStatus'] = 'unknownContainer'
    else:
        info['mechanismStatus'] = 'read'
    if not any(g.get('thermalProbe') for t in row['turrets'] for g in t['guns']):
        return
    modifiers = get(descr, 'miscAttrs') or {}
    fields = info['aimModifiers'] = {}
    for key in ('gunAimingTimeFactor', 'additiveShotDispersionFactor', 'multShotDispersionFactor',
                'chassis/shotDispersionFactors/movement', 'chassis/shotDispersionFactors/rotation',
                'gun/shotDispersionFactors/afterShot', 'gun/shotDispersionFactors/turretRotation',
                'gun/shotDispersionFactors/whileGunDamaged', 'autoShootAttrs/shotIntervalMultFactor'):
        try:
            value = modifiers.get(key)
            if value is not None:
                fields[key] = pack(value)
        except Exception as exc:
            fields.setdefault('probeErrors', {})[key] = type(exc).__name__
    info['mountedGun'] = {}
    extend(info['mountedGun'], gun, 'autoShoot clip shotDispersionFactors aimingTime shotDispersionAngle')


def errors(obj, path=''):
    if isinstance(obj, list):
        for i, val in enumerate(obj):
            for error in errors(val, path + '[%d]' % i):
                yield error
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if key in ('materials', 'hits'):
                continue
            if key == 'probeErrors':
                for field, kind in value.items():
                    yield path + '.' + field + '=' + to_unicode(kind)
            elif key in ('_truncated', 'materialsTruncated', 'error', 'lookup_error', 'rateError', 'dispersionError'):
                yield path + '.' + key + '=' + to_unicode(value)
            elif isinstance(value, (dict, list)):
                for error in errors(value, path + '.' + key):
                    yield error


def summarize(row, totals, rechecks):
    ts = row.get('turrets', [])
    gs = [g for t in ts for g in t['guns'] + t.get('secondaryGuns', [])]
    for p in row.get('hulls', []) + row.get('chassis', []) + ts + gs:
        data = p.get('positionProbe', {})
        totals[data.get('status', 'missing')] += 1
        for hit in data.get('hits', []):
            totals['matched' if hit['armor'] is not None else 'unmatched'] += 1
    totals['heat'] += sum('thermalProbe' in g for g in gs)
    problems = list(errors(row))
    totals['errors'] += bool(problems)
    totals['soft'] += any('SoftException' in msg for msg in problems)
    if row['vehicle_id'] in RECHECK:
        status = row.get('descriptor', {}).get('mechanismStatus', 'missing')
        if any(msg.startswith('.descriptor.mechanicsParams') for msg in problems):
            status = 'partial'
        totals['read'] += status == 'read'
        rechecks.append('{0} {1}　{2}　{3}'.format(row['vehicle_id'],
            row.get('info', {}).get('userName', '-'), status, ' '.join(problems)))
    return problems
