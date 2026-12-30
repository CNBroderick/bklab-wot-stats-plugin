# -*- coding: utf-8 -*-
"""车库静态配置转换。炮位只保留标识，避免沿火炮反向引用递归。"""
from __future__ import unicode_literals

import math
try:
    from collections.abc import Mapping
except ImportError:
    from collections import Mapping
from .sanitize import binary_type, text_type, integer_types, to_unicode

MODES = {'event_battles': 'isOnlyForEventBattles', 'comp7': 'isOnlyForComp7Battles',
         'epic_battles': 'isOnlyForEpicBattles', 'battle_royale': 'isOnlyForBattleRoyaleBattles',
         'maps_training': 'isOnlyForMapsTrainingBattles', 'clanWarsBattles': 'isOnlyForClanWarsBattles'}
FLAGS = list(MODES.values()) + ('isHidden isUnlocked isDisabledForBuy isPurchased isRented '
    'isRentable isRentAvailable isSeasonRent isExternalRent isPremiumIGR isPremium isSpecial '
    'isCollectible isSecret isObserver isModeHidden isStorageHidden isEvent isEpicActionVehicle '
    'isWotPlus isTelecom isDisabled isTurretHasYawLimits').split()
MATERIAL = ('kind armor extra multipleExtra vehicleDamageFactor useArmorHomogenization useHitAngle '
            'useAntifragmentationLining mayRicochet collideOnceOnly checkCaliberForRicochet '
            'checkCaliberForHitAngleNorm damageKind chanceToHitByProjectile chanceToHitByExplosion '
            'continueTraceIfNoHit tags').split()
HOT = ('maxTemperature heatingPerShot coolingDelay coolingPerSec thermalStates states temperature '
       'thermalStateHysteresis modifiers zones coolingPerSecFactor tempOverheatOnThreshold '
       'tempOverheatOffThreshold tempOverheatWarnThreshold').split()
STR = (binary_type, text_type)


def get(obj, key):
    try:
        return getattr(obj, key, None)
    except Exception:
        return None


def key_name(key):
    if isinstance(key, STR + integer_types):
        return to_unicode(key)
    for attr in ('uniqueName', 'value', 'name'):
        part = get(key, attr)
        if isinstance(part, STR + integer_types):
            return to_unicode(part)
    return to_unicode(type(key).__name__)


def pack(obj, depth=0):
    """只处理配置数据。保留命名元组字段，限制嵌套层数和容器大小。"""
    if obj is None or isinstance(obj, integer_types):
        return obj
    if isinstance(obj, float):
        return None if math.isnan(obj) or math.isinf(obj) else obj
    if isinstance(obj, STR):
        return to_unicode(obj)
    if depth >= 10:
        return {'_truncated': True}
    # BasicItem 也有 items()，在 NoLegacyStuff 下调用会抛出 SoftException。
    if isinstance(obj, Mapping):
        result = {}
        for index, (key, value) in enumerate(obj.items()):
            if index >= 512:
                result['_truncated'] = True
                break
            label = key_name(key)
            if label in result:
                label += '#' + to_unicode(index)
            try:
                result[label] = pack(value, depth + 1)
            except Exception as exc:
                result.setdefault('probeErrors', {})[label] = type(exc).__name__
        return result
    names = get(obj, '_fields')
    if not names and isinstance(obj, (list, tuple, set, frozenset)):
        values = list(obj)
        data = [pack(v, depth + 1) for v in values[:512]]
        if len(values) > 512:
            data.append({'_truncated': True})
        return data
    allowed = set(names or ())
    for cls in type(obj).__mro__:
        slots = getattr(cls, '__slots__', ())
        allowed.update([slots] if isinstance(slots, STR) else slots)
    if depth < 4:
        allowed.update(HOT)
        allowed.update(('MECHANICS_NAME', 'mechanicVariant', 'value', 'name', 'type', 'factor'))
    result = {'_type': to_unicode(type(obj).__name__)}
    for attr in allowed:
        if attr.startswith('_') or attr in ('origin', 'vehicle', 'owner', 'parent', 'descriptor'):
            continue
        try:
            value = getattr(obj, attr, None)
            if value is None or callable(value) or value is obj:
                continue
            if attr == 'gunInstallationSlot':
                gun = get(value, 'gun')
                result[attr] = dict(installationIndex=pack(get(value, 'installationIndex')),
                                    gunId=pack(get(gun, 'compactDescr')), gunName=pack(get(gun, 'name')))
            else:
                result[to_unicode(attr)] = pack(value, depth + 1)
        except Exception as exc:
            result.setdefault('probeErrors', {})[to_unicode(attr)] = type(exc).__name__
    return result


def extend(record, obj, keys):
    for key in keys.split():
        try:
            value = getattr(obj, key, None)
            if value is not None and not callable(value):
                record[key] = pack(value)
        except Exception as exc:
            record.setdefault('probeErrors', {})[key] = type(exc).__name__


def armor(record, part):
    extend(record, part, 'armorHomogenization primaryArmors wheelsArmor')
    manager = get(part, 'hitTesterManager')
    if manager is not None:
        path = get(get(manager, 'modelHitTester'), 'bspModelName')
        if isinstance(path, (binary_type, text_type)) and path:
            record['collisionPath'] = to_unicode(path)
        record['hitTesterManager'] = {'type': type(manager).__name__, 'interfaces': [
            k for k in ('activeHitTester', 'modelHitTester', 'crashedModelHitTester')
            if get(type(manager), k) is not None]}
    materials = get(part, 'materials')
    if materials is None:
        return
    try:
        entries = materials.items() if isinstance(materials, Mapping) else enumerate(materials)
        out = {}
        for index, (key, mat) in enumerate(entries):
            if index >= 512:
                record['materialsTruncated'] = True
                break
            if mat is None:
                continue
            if isinstance(mat, dict):
                fields = {k: pack(mat[k]) for k in MATERIAL if k in mat}
            else:
                fields = {k: pack(v) for k in MATERIAL for v in [get(mat, k)] if v is not None}
            out[key_name(key)] = fields or {'_type': to_unicode(type(mat).__name__)}
        record['materials'] = out
    except Exception as exc:
        record.setdefault('probeErrors', {})['materials'] = type(exc).__name__


def classification(vehicle, base):
    flags = {k: get(vehicle, k) for k in FLAGS}
    flags = {k: bool(v) for k, v in flags.items() if isinstance(v, integer_types) and v in (0, 1)}
    tags = set(base.get('tags') or [])
    modes = sorted(k for k, flag in MODES.items() if k in tags or flags.get(flag))
    signals = sorted(tags.intersection(('observer fallout premiumIGR testTank regular_battles '
        'secret private mode_hidden hideStorage unobservable special collectorVehicle').split()))
    if modes:
        group = '模式专用标签'
    elif tags.intersection(('observer', 'fallout')) or flags.get('isObserver'):
        group = '观察者及 Fallout'
    elif 'premiumIGR' in tags or flags.get('isPremiumIGR'):
        group = 'IGR 变体'
    elif 'testTank' in tags:
        group = '测试标签'
    elif not base.get('name') or 'tags' not in base:
        group = '信息不足'
    elif tags.intersection(('private', 'secret', 'mode_hidden', 'hideStorage', 'unobservable')):
        group = '疑似剧情或环境' if any(token in base['name'] for token in (
            '_StoryMode', '_SM_', '_NewOnBoarding', 'Env_Artillery')) else '其他待核实'
    else:
        group = '常规候选'
    return dict(group=group, modes=modes, signals=signals, flags=flags,
                unavailable=sorted(set(FLAGS) - set(flags)))


class Context(object):
    def __init__(self, items, vehicles):
        self.shop = get(items, 'shop')
        self.prices = {}
        self.meta = {'diagnosticRound': 4}
        try:
            self.meta['projectileSpeedFactor'] = float(
                vehicles.g_cache.commonConfig['miscParams']['projectileSpeedFactor'])
        except Exception:
            self.meta['projectileSpeedFactor'] = None
        try:
            import material_kinds
            self.meta['materialNames'] = {to_unicode(i): to_unicode(n)
                                           for n, i in material_kinds.IDS_BY_NAMES.items()}
        except Exception:
            self.meta['materialNames'] = {}

    def shot(self, data):
        factor = self.meta['projectileSpeedFactor']
        if factor and factor > 0 and data.get('speed') is not None:
            data['panelSpeed'] = data['speed'] / factor
        shell = data['shell']
        cd = shell.get('compactDescr')
        if cd is None:
            return
        if cd not in self.prices:
            try:
                price = self.shop.getItemPrice(cd)
                defined = price.isDefined
                if callable(defined):
                    defined = defined()
                self.prices[cd] = pack(price.toDict()) if defined else None
            except Exception as exc:
                self.prices[cd] = None
                self.meta['priceError'] = type(exc).__name__
        shell['shopPrice'] = self.prices[cd]
