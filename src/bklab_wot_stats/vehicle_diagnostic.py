# -*- coding: utf-8 -*-
"""仅在车库读取静态配置。交给导出线程的记录中不得保留客户端对象。"""
from __future__ import unicode_literals

import json
import io
from collections import Counter
import math
import os
from datetime import datetime

from . import __version__
from .config import atomic_write_text, ensure_dir
from . import vehicle_probe as probe
from . import vehicle_round3 as r3
from .sanitize import integer_types, text_type, binary_type, to_unicode


def _get(obj, key):
    try:
        return getattr(obj, key, None)
    except Exception:
        return None


def _items(value):
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, (tuple, list)):
        return value
    return () if value is None else (value,)


def _plain(value, depth=0):
    if value is None or depth > 4:
        return None
    if isinstance(value, integer_types):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, (text_type, binary_type)):
        return to_unicode(value)
    if isinstance(value, (tuple, list, set, frozenset)):
        return [_plain(part, depth + 1) for part in value]
    if isinstance(value, dict):
        return {to_unicode(k): _plain(v, depth + 1) for k, v in value.items()
                if isinstance(k, integer_types + (text_type, binary_type))}
    # 保留特殊结构的类型以便适配，不对游戏对象调用 repr 或遍历 __dict__。
    fields = _fields(value, 'size count shotDelay reloadTime time duration minDuration '
                     'maxDuration stunDuration shellReloadTime chargeTime lockTime name', depth + 1)
    fields['_type'] = to_unicode(type(value).__name__)
    return fields


def _fields(obj, names, depth=0):
    result = {}
    for key in names.split():
        raw = _get(obj, key)
        if raw is not None:
            result[key] = _plain(raw, depth)
    return result


def _gun(gun, context, dense):
    result = _fields(gun, 'id compactDescr name userString level reloadTime aimingTime '
                     'shotDispersionAngle maxAmmo burst clip autoreload dualGun twinGun '
                     'autoShoot controllableReload pitchLimits')
    probe.extend(result, gun, 'tags mechanicsParams autoreloadHasBoost dualAccuracy shotDispersionFactors '
                 'turretYawLimits staticTurretYaw staticPitch rotationSpeed secondaryGunID '
                 'multiGunState forcedReloadTime isDamageMutable')
    probe.armor(result, gun)
    r3.sample(gun, result, dense)
    r3.gun_heat(gun, result)
    result['shots'] = []
    for shot in _items(_get(gun, 'shots')):
        data = _fields(shot, 'piercingPower speed gravity nominalMaxDistance maxDistance')
        data['shell'] = _fields(_get(shot, 'shell'), 'id compactDescr name userString kind '
                                'caliber armorDamage deviceDamage isGold stun hasStun')
        probe.extend(data['shell'], _get(shot, 'shell'), 'damageRandomization damageRandomizationType '
                     'piercingPowerRandomization piercingPowerRandomizationType type stun '
                     'isDamageMutable isPiercingDistanceDependent isModernHE price')
        if context:
            context.shot(data)
        result['shots'].append(data)
    return result


def capture(cd, vehicle, lookup, played, context=None):
    row = {'vehicle_id': int(cd), 'inventory': None,
           'in_total_stats': None if played is None else int(cd) in played}
    try:
        inv = _get(vehicle, 'isInInventory')
        if isinstance(inv, integer_types) and inv in (0, 1):
            row['inventory'] = bool(inv)
        row['info'] = _fields(vehicle, 'name userName level type nationName isPremium')
        try:
            vt = lookup(cd)
        except Exception as exc:
            row['lookup_error'] = type(exc).__name__
            vt = None
        row['source'] = 'getVehicleType'
        if vt is None:
            vt = _get(_get(vehicle, 'descriptor'), 'type')
            row['source'] = 'descriptor.type' if vt is not None else 'unavailable'
        row['base'] = _fields(vt, 'id compactDescr name userString level classTag tags '
                              'speedLimits isPremium isDualgunVehicleType hasSiegeMode')
        probe.extend(row['base'], vt, 'mechanicsParams mode role isCollectorVehicle hasAutoSiegeMode '
                     'siegeModeParams nationChangeGroupId hasCharge overmatchMechanicsVer')
        row['classification'] = probe.classification(vehicle, row['base'])
        row['descriptor'] = {}
        descr = _get(vehicle, 'descriptor')
        dense = cd in r3.REFERENCE
        probe.extend(row['descriptor'], descr,
                     'isTurretHasYawLimits isYawHullAimingAvailable mechanicsParams')
        for key in ('hulls', 'chassis'):
            row[key] = []
            for part in _items(_get(vt, key)):
                record = _fields(part, 'name compactDescr variantName maxHealth primaryArmor')
                probe.armor(record, part)
                probe.extend(record, part, 'shotDispersionFactors turretPitches')
                if key == 'chassis' and _get(part, 'hullPosition') is not None:
                    try:
                        record['hullPosition'] = r3.vector(part.hullPosition)
                    except Exception as exc:
                        record.setdefault('probeErrors', {})['hullPosition'] = type(exc).__name__
                if key == 'hulls':
                    try:
                        record['turretPositions'] = [r3.vector(p) for p in _get(part, 'turretPositions') or ()]
                    except Exception as exc:
                        record.setdefault('probeErrors', {})['turretPositions'] = type(exc).__name__
                r3.sample(part, record, dense)
                row[key].append(record)
        row['engines'] = [_fields(e, 'name compactDescr power') for e in _items(_get(vt, 'engines'))]
        row['turrets'] = []
        for slot, group in enumerate(_items(_get(vt, 'turrets'))):
            for turret in _items(group):
                t = _fields(turret, 'id compactDescr name userString maxHealth primaryArmor circularVisionRadius')
                t['slot'] = slot
                probe.armor(t, turret)
                r3.sample(turret, t, dense)
                if _get(turret, 'gunPosition') is not None:
                    try:
                        t['gunPosition'] = r3.vector(turret.gunPosition)
                    except Exception as exc:
                        t.setdefault('probeErrors', {})['gunPosition'] = type(exc).__name__
                probe.extend(t, turret, 'rotationSpeed multiGun ceilless gunJointPitch')
                t['guns'] = [_gun(g, context, dense) for g in _items(_get(turret, 'guns'))]
                t['secondaryGuns'] = [_gun(g, context, dense) for g in _items(_get(turret, 'secondaryGuns'))]
                row['turrets'].append(t)
        r3.descriptor_probe(row, descr)
    except Exception as exc:
        row['error'] = type(exc).__name__
    return row


def _numeric(v):
    if isinstance(v, (list, tuple)):
        return any(_numeric(n) for n in v)
    return isinstance(v, integer_types + (float,)) and not isinstance(v, bool)


def coverage(row):
    turrets = row.get('turrets', [])
    guns = [g for t in turrets for g in t['guns']]
    shots = [s for g in guns for s in g['shots']]
    return [
        bool(row.get('base', {}).get('name')), bool(turrets), bool(guns),
        any(_numeric(g.get('reloadTime')) for g in guns),
        any(s['shell'] for s in shots),
        any(_numeric(s['shell'].get('caliber')) for s in shots),
        any(_numeric(s['shell'].get('armorDamage')) for s in shots),
        any(_numeric(s.get('piercingPower')) for s in shots),
        any(_numeric(h.get('primaryArmor')) for h in row.get('hulls', [])),
        any(_numeric(t.get('primaryArmor')) for t in turrets),
        'error' in row or row.get('source') == 'unavailable'
    ]


def _extra(row):
    ts = row.get('turrets', [])
    gs = [g for t in ts for g in t['guns'] + t.get('secondaryGuns', [])]
    shells = [s['shell'] for g in gs for s in g['shots']]
    for label, parts in [('车体材料', row.get('hulls', [])), ('炮塔材料', ts),
                         ('火炮材料', gs), ('底盘材料', row.get('chassis', []))]:
        if any(_numeric(m.get('armor')) for p in parts for m in p.get('materials', {}).values()):
            yield label
    if row.get('base', {}).get('mechanicsParams'):
        yield '车辆机制'
    if any(t.get('secondaryGuns') for t in ts):
        yield '副炮'
    for label, parts, key in [('火炮机制', gs, 'mechanicsParams'), ('火炮标签', gs, 'tags'),
                              ('弹药价格', shells, 'shopPrice'), ('弹种属性', shells, 'type'),
                              ('弹震配置', shells, 'stun')]:
        if any(p.get(key) for p in parts):
            yield label


def save(folder, version, rows, wait, meta=None):
    stamps = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    base = os.path.join(ensure_dir(os.path.join(folder, 'diagnostics')), 'vehicles-r4-' + stamps)
    groups = [('全部', rows), ('已在车库', []), ('不在车库', []),
              ('其中不在车库且总战绩无记录', []), ('归属未知', [])]
    for row in rows:
        groups[{True: 1, False: 2, None: 4}[row['inventory']]][1].append(row)
        if row['inventory'] is False and row['in_total_stats'] is False:
            groups[3][1].append(row)
    labels = '基础名称 炮塔 火炮 装填 炮弹 口径 伤害 穿深 车体装甲 炮塔装甲 异常或无描述'.split()
    meta = meta or {}
    try:
        from .armor_probe import scan
        counts = Counter(scan(rows, meta.get('materialNames', {}), wait)) if rows else Counter()
    except Exception as exc:
        counts = Counter({'scan.' + type(exc).__name__: 1})
    meta['armorScan'] = dict(counts)
    lines = ['履迹 ' + __version__ + '　第四轮　国服客户端 ' + (version or '未知'), stamps,
             '弹速转换系数 {0}　材料名称 {1} 项'.format(meta.get('projectileSpeedFactor'), len(meta.get('materialNames', {}))),
             '按车辆计数，至少一种配置读到该字段即计入。装甲为客户端原始字段，不代表命中点等效。',
             '车库按 isInInventory 判断，包含租赁等情况。总战绩无记录不等于从未使用。']
    lines.append('碰撞范围和表面点采用部件局部坐标。uniqueHullCandidate 为按车型和完整材料集合匹配的候选。')
    lines.append('碰撞解析 ' + to_unicode(json.dumps(dict(counts), sort_keys=True)))
    if not any(r['in_total_stats'] is not None for r in rows):
        lines.append('未读取到总战绩车辆列表，无法判断是否有战绩。')
    # 逐车编码，进战斗后可在下一条记录前暂停。
    header = dict(meta, gameVersion=version, pluginVersion=__version__, captured=stamps, diagnosticRound=4)
    totals, rechecks = Counter(), []
    categories = Counter()
    with io.open(base + '.json.tmp', 'w', encoding='utf-8') as out:
        out.write(json.dumps(header, ensure_ascii=False, allow_nan=False)[:-1] + ', "vehicles": [\n')
        for index, row in enumerate(rows):
            wait()
            row['diagnosticIssues'] = r3.summarize(row, totals, rechecks)
            categories[row.get('classification', {}).get('group', '未知')] += 1
            row['coverage'] = [label for label, ok in zip(labels, coverage(row)) if ok] + list(_extra(row))
            if index:
                out.write(',\n')
            out.write(to_unicode(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(',', ':'))))
        out.write('\n]}')
    wait()
    os.rename(base + '.json.tmp', base + '.json')
    lines.extend(['复查上轮 22 辆：组合机制非空且读取完整 {0} 辆，找到 {1} 辆。'.format(totals['read'], len(rechecks)),
                  '全表异常或截断 {0} 辆，其中 SoftException {1} 辆。热量炮配置 {2} 条。'.format(
                      totals['errors'], totals['soft'], totals['heat']),
                  '局部采样：有交点 {0} 部件，未加载 {1}，无交点 {2}，异常 {3}。材料匹配 {4}，未匹配 {5}。'.format(
                      totals['sampled'], totals['notLoaded'], totals['noHits'], totals['error'],
                      totals['matched'], totals['unmatched']),
                  '以上射线统计只含已驻留模型，独立资源解析结果见报告开头。', ''] + sorted(rechecks))
    lines.append('车辆初筛（不代表开放状态）　' + '　'.join(
        '{0} {1}'.format(k, v) for k, v in sorted(categories.items())))
    labels += '车体材料 炮塔材料 火炮材料 底盘材料 车辆机制 火炮机制 副炮 火炮标签 弹药价格 弹种属性 弹震配置'.split()
    for title, subset in groups:
        lines.extend(['', '{0}　{1} 辆'.format(title, len(subset)),
                      '　'.join('{0} {1}'.format(label, sum(label in r['coverage'] for r in subset))
                               for label in labels)])
    lines.extend(['', '不在车库的车辆明细（ID / 名称 / 总战绩记录 / 可读字段及异常）'])
    for r in groups[2][1]:
        info = r.get('info', {})
        lines.append('{0}　{1}　{2}　{3}'.format(
            r['vehicle_id'], info.get('userName') or info.get('name') or '-',
            {True: '有', False: '无', None: '未知'}[r['in_total_stats']], ' '.join(r['coverage'])))
    wait()
    atomic_write_text(base + '.txt', '\n'.join(lines))
    return ('履迹第四轮车辆诊断完成：共 {0} 辆，组合机制复查 {1}/22，SoftException {2} 辆，'
            '装甲定位 {3} 辆，其中未拥有 {4} 辆，表面点 {5} 个。详见账号目录 diagnostics。').format(
                len(rows), totals['read'], totals['soft'], counts['vehicles'], counts['unowned'], counts['samples'])
