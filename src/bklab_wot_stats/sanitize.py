# -*- coding: utf-8 -*-
"""
数据清洗模块（严格兼容 Python 2.7 与 Python 3.x）。
将游戏内含 set / tuple / long / 字节串 / 元组键 的嵌套对象递归转为 JSON 安全结构。
"""
from __future__ import unicode_literals

import sys

PY2 = sys.version_info[0] == 2

if PY2:
    text_type = unicode  # noqa: F821
    binary_type = str
    integer_types = (int, long)  # noqa: F821
else:
    text_type = str
    binary_type = bytes
    integer_types = (int,)


def to_unicode(value):
    if isinstance(value, text_type):
        return value
    if isinstance(value, binary_type):
        try:
            return value.decode('utf-8')
        except Exception:
            try:
                return value.decode('gb18030', 'replace')
            except Exception:
                return value.decode('latin-1', 'replace')
    try:
        return text_type(value)
    except Exception:
        return repr(value)


def sanitize_key(key):
    if isinstance(key, (text_type, binary_type)):
        return to_unicode(key)
    if isinstance(key, (tuple, list)):
        return '_'.join(to_unicode(x) for x in key)
    return to_unicode(key)


def sanitize_value(obj, depth=0, max_depth=12):
    if depth > max_depth:
        return None
    if obj is None or isinstance(obj, bool):
        return obj
    if isinstance(obj, integer_types):
        # 避免超大整型在某些 JS 解析器中失真
        if obj > 9007199254740991 or obj < -9007199254740991:
            return to_unicode(obj)
        return int(obj)
    if isinstance(obj, float):
        if obj != obj or obj == float('inf') or obj == float('-inf'):
            return None
        return obj
    if isinstance(obj, (text_type, binary_type)):
        return to_unicode(obj)
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [sanitize_value(v, depth + 1, max_depth) for v in obj]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            out[sanitize_key(k)] = sanitize_value(v, depth + 1, max_depth)
        return out
    # 尝试将自定义统计对象（如 BattleRoyaleVehicleStats）序列化为字典，而非输出内存地址字符串
    if hasattr(obj, 'asDict') and callable(obj.asDict):
        try:
            return sanitize_value(obj.asDict(), depth + 1, max_depth)
        except Exception:
            pass
    if hasattr(obj, '__dict__') and isinstance(obj.__dict__, dict) and depth < max_depth:
        out = {}
        for k, v in obj.__dict__.items():
            if not to_unicode(k).startswith('_') and not callable(v):
                out[sanitize_key(k)] = sanitize_value(v, depth + 1, max_depth)
        if out:
            return out
    if hasattr(obj, '__slots__') and depth < max_depth:
        out = {}
        for slot in obj.__slots__:
            if to_unicode(slot).startswith('_'):
                continue
            try:
                v = getattr(obj, slot)
                if not callable(v):
                    out[sanitize_key(slot)] = sanitize_value(v, depth + 1, max_depth)
            except Exception:
                pass
        if out:
            return out
    txt = to_unicode(obj)
    if ' object at 0x' in txt:
        return None
    return txt


def extract_battle_summary(results, account_id, region='CN', game_version='', source='live_result'):
    """
    从 WoT 结算字典中提取个人视角的精简战绩（~1–2 KB gzipped）。
    同时兼容原始 results dict 与简化测试 dict。
    """
    if not isinstance(results, dict):
        return None

    arena_id = results.get('arenaUniqueID')
    if arena_id is None:
        return None

    common = results.get('common') or {}
    personal = results.get('personal') or {}
    # WoT 结算中 personal 可能是 {vehTypeCompDescr: {...}, 'avatar': {...}}
    p_stats = {}
    if isinstance(personal, dict):
        if 'damageDealt' in personal:
            p_stats = personal
        else:
            for k, v in personal.items():
                if k != 'avatar' and isinstance(v, dict) and 'damageDealt' in v:
                    p_stats = v
                    break

    battle_time = common.get('arenaCreateTime') or results.get('battleTime') or 0
    winner_team = common.get('winnerTeam', results.get('winnerTeam', -1))
    my_team = p_stats.get('team', results.get('team', 0))
    if winner_team == 0:
        result_str = 'draw'
    elif winner_team and my_team and winner_team == my_team:
        result_str = 'win'
    elif results.get('win') is True:
        result_str = 'win'
    elif results.get('win') is False:
        result_str = 'loss'
    else:
        result_str = 'loss'

    assist = (
        int(p_stats.get('damageAssistedRadio', 0) or 0)
        + int(p_stats.get('damageAssistedTrack', 0) or 0)
        + int(p_stats.get('damageAssistedStun', 0) or 0)
    )
    if not assist and 'damageAssisted' in results:
        assist = int(results.get('damageAssisted', 0) or 0)

    gross_credits = int(p_stats.get('credits', results.get('credits', 0)) or 0)
    contrib_in = int(p_stats.get('creditsContributionIn', 0) or 0)
    contrib_out = int(p_stats.get('creditsContributionOut', 0) or 0)
    penalty = int(p_stats.get('creditsPenalty', 0) or 0)
    to_draw = int(p_stats.get('creditsToDraw', 0) or 0)
    repair_cost = int(p_stats.get('autoRepairCost', p_stats.get('repair', 0)) or 0)

    def _first_cost(val):
        if isinstance(val, (list, tuple)) and val:
            return int(val[0] or 0)
        return 0

    ammo_cost = _first_cost(p_stats.get('autoLoadCost'))
    equip_cost = _first_cost(p_stats.get('autoEquipCost'))
    directive_cost = _first_cost(p_stats.get('autoEquipBoostersCost'))
    expense = repair_cost + ammo_cost + equip_cost + directive_cost + contrib_out + penalty + to_draw
    if 'netCredits' in results:
        net_credits = int(results.get('netCredits') or 0)
    elif p_stats:
        net_credits = gross_credits + contrib_in - expense
    else:
        net_credits = gross_credits

    summary = {
        'schemaVersion': 1,
        'source': to_unicode(source),
        'arenaUniqueID': to_unicode(arena_id),
        'accountId': to_unicode(account_id),
        'region': to_unicode(region),
        'gameVersion': to_unicode(game_version),
        # 历史录像和旧缓存无法还原当时的评级。实时结算由车库快照补齐。
        'globalRating': None, 'globalRatingDelta': None,
        'wtr': None, 'wtrDelta': None, 'ratingCapturedAt': None,
        'ratingScope': 'historical' if source in ('replay', 'battle_results_disk') else 'unavailable',
        'battleTime': int(battle_time) if isinstance(battle_time, integer_types) else battle_time,
        'arenaTypeID': common.get('arenaTypeID', results.get('arenaTypeID')),
        'bonusType': common.get('bonusType', results.get('bonusType')),
        'duration': common.get('duration', results.get('duration')),
        'result': result_str,
        'win': result_str == 'win',
        'team': my_team,
        'typeCompDescr': p_stats.get('typeCompDescr', results.get('typeCompDescr')),
        'damageDealt': int(p_stats.get('damageDealt', results.get('damageDealt', 0)) or 0),
        'damageAssisted': assist,
        'damageBlockedByArmor': int(p_stats.get('damageBlockedByArmor', results.get('damageBlockedByArmor', 0)) or 0),
        'damageReceived': int(p_stats.get('damageReceived', results.get('damageReceived', 0)) or 0),
        'kills': int(p_stats.get('kills', results.get('kills', 0)) or 0),
        'spotted': int(p_stats.get('spotted', results.get('spotted', 0)) or 0),
        'xp': int(p_stats.get('xp', results.get('xp', 0)) or 0),
        'credits': gross_credits,
        'repairCost': repair_cost,
        'ammoCost': ammo_cost,
        'equipCost': equip_cost,
        'directiveCost': directive_cost,
        'creditsExpense': expense,
        'netCredits': net_credits,
        'piggyBank': int(p_stats.get('piggyBank', 0) or 0),
        'crystal': int(p_stats.get('crystal', 0) or 0),
        'survived': bool(p_stats.get('health', results.get('health', 0)) > 0),
        'lifeTime': int(p_stats.get('lifeTime', results.get('lifeTime', 0)) or 0),
    }
    return sanitize_value(summary)
