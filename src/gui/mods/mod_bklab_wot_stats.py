# -*- coding: utf-8 -*-
"""
坦克世界（360 国服 PC 端）插件入口：res/scripts/client/gui/mods/mod_bklab_wot_stats.pyc
严格兼容游戏内嵌 Python 2.7。
"""
from __future__ import unicode_literals

import os
import time
from datetime import datetime
import webbrowser

from bklab_wot_stats import __version__
from bklab_wot_stats.settlements import arena_key
from bklab_wot_stats.updates import UpdateChecker
from bklab_wot_stats.config import PluginConfig, user_config_path
from bklab_wot_stats.exporter import StatsExporter, open_folder_native
from bklab_wot_stats.sanitize import extract_battle_summary, to_unicode, integer_types
from bklab_wot_stats.settings_server import LocalSettingsServer
from bklab_wot_stats.ratings import rating_fields, score

try:
    import BigWorld
    from PlayerEvents import g_playerEvents
    from helpers import dependency
    from skeletons.gui.shared import IItemsCache
    from gui import SystemMessages
    IN_GAME = True
except ImportError:
    IN_GAME = False

_CONFIG_PATH = os.path.join('mods', 'configs', 'bklab_wot_stats', 'config.json')
_config = None
_exporter = None
_settings_server = None
_dashboard_pending = None
_dossier_exported_for = set()
_wtr_waiting = set()
_replay_imported_for = set()
_battle_generation = 0
_hangar_since = 0
_last_identity = (None, None)
_in_hangar = False
_updates = UpdateChecker()
_pending_battle_results = []
_rating_baselines = {}
_rating_retry = set()
_session_start = time.time()


def _log(msg):
    line = '[bklab-wot-stats] {0}'.format(to_unicode(msg))
    if IN_GAME:
        try:
            from debug_utils import LOG_NOTE
            LOG_NOTE(line)
            return
        except Exception:
            pass
    print(line)


def _current_identity():
    global _last_identity
    if not IN_GAME:
        return _last_identity
    player = BigWorld.player()
    if player is None:
        return None, None
    account_id = getattr(player, 'databaseID', None)
    name = getattr(player, 'name', '')
    if not account_id:
        return None, None
    _last_identity = (to_unicode(account_id), to_unicode(name))
    return _last_identity


def _safe_call(obj, method_name):
    fn = getattr(obj, method_name, None)
    if callable(fn):
        try:
            return fn()
        except Exception as exc:
            return {'_error': to_unicode(exc)}
    return None


def _game_version():
    if not IN_GAME:
        return ''
    try:
        from helpers import getFullClientVersion
        return to_unicode(getFullClientVersion())
    except Exception:
        return ''


def _extract_stats_block(stats_obj, include_achievements=False):
    if stats_obj is None:
        return None
    out = {}
    for m in (
        'getBattlesCount', 'getWinsCount', 'getLossesCount', 'getDrawsCount',
        'getDamageDealt', 'getDamageReceived', 'getFragsCount',
        'getSurvivedBattlesCount', 'getWinAndSurvived', 'getXP',
        'getMaxXP', 'getMaxFrags', 'getMaxDamage', 'getSpottedEnemiesCount',
        'getShotsCount', 'getHitsCount', 'getPiercingsCount',
        'getDroppedCapturePoints', 'getCapturePoints',
        'getDamageAssistedEfficiency', 'getDamageAssistedRadio',
        'getDamageAssistedTrack', 'getDamageAssistedStun',
        'getArmorUsingEfficiency', 'getAvgDamage', 'getAvgXP',
        'getBattlesCountWithStun', 'getAvgDamageAssisted',
        'getMarksOfMastery', 'getMarksOnGun',
    ):
        val = _safe_call(stats_obj, m)
        if val is not None:
            out[m] = val
    if include_achievements:
        achvs = _safe_call(stats_obj, 'getAchievements')
        if achvs is not None and not (isinstance(achvs, dict) and '_error' in achvs):
            earned = []
            try:
                for group in achvs:
                    for item in group:
                        val = getattr(item, 'getValue', lambda: 0)()
                        if val or getattr(item, 'isDone', False):
                            earned.append({
                                'name': to_unicode(getattr(item, 'getName', lambda: '')()),
                                'value': val,
                                'isDone': bool(getattr(item, 'isDone', False)),
                            })
            except Exception as exc:
                earned = [{'_error': to_unicode(exc)}]
            out['earnedAchievements'] = earned
    vehicles = _safe_call(stats_obj, 'getVehicles')
    if isinstance(vehicles, dict):
        out['getVehicles'] = vehicles
    return out


def _ts_to_iso(ts):
    try:
        t = int(ts or 0)
        if t <= 0:
            return None
        from datetime import datetime
        return datetime.utcfromtimestamp(t).strftime('%Y-%m-%dT%H:%M:%SZ')
    except Exception:
        return None


def _extract_dossier_times(dossier):
    """从 dossier.getDossierDescr()['total'] 安全提取注册时间、最后战斗时间等账号元信息。"""
    out = {}
    try:
        descr = _safe_call(dossier, 'getDossierDescr')
        if descr is None or (isinstance(descr, dict) and '_error' in descr):
            return out
        total_block = None
        try:
            total_block = descr['total']
        except Exception:
            total_block = None
        if total_block is None:
            return out
        for key in ('creationTime', 'lastBattleTime', 'battleLifeTime', 'treesCut'):
            try:
                val = total_block[key]
                if val is not None:
                    out[key] = int(val)
            except Exception:
                pass
        if out.get('creationTime'):
            out['createdAt'] = _ts_to_iso(out['creationTime'])
        if out.get('lastBattleTime'):
            out['lastBattleAt'] = _ts_to_iso(out['lastBattleTime'])
    except Exception as exc:
        _log('dossier times extract error: {0}'.format(exc))
    return out


def _current_wtr(items):
    """国服 2.4.2.2 本人 WTR。传 None 读取当前会话，传玩家 ID 会走他人档案缓存。"""
    for read in (lambda: items.getWTR(None), lambda: items.sessionStats.getAccountWtr()):
        try:
            value = read()
            if isinstance(value, (float,) + integer_types) and not isinstance(value, bool):
                if value > 0 and int(value) == value:
                    return int(value)
        except Exception:
            pass
    return None


def _extract_dossier_summary():
    """提取汇总战绩与账号关键元信息（用于 dossier_latest.json、上传与快速展示）。"""
    try:
        items_cache = dependency.instance(IItemsCache)
        dossier = items_cache.items.getAccountDossier()
        total = dossier.getTotalStats()
        radio = int(_safe_call(total, 'getDamageAssistedRadio') or 0)
        track = int(_safe_call(total, 'getDamageAssistedTrack') or 0)
        stun = int(_safe_call(total, 'getDamageAssistedStun') or 0)
        acct_stats = _extract_account_stats()
        times = _extract_dossier_times(dossier)
        clan_info = acct_stats.get('clanInfo') or []
        clan_name = to_unicode(clan_info[0]) if isinstance(clan_info, (list, tuple)) and clan_info else ''
        summary = {
            'totalBattles': int(total.getBattlesCount() or 0),
            'wins': int(total.getWinsCount() or 0),
            'losses': int(total.getLossesCount() or 0),
            'draws': int(total.getDrawsCount() or 0),
            'damageDealt': int(total.getDamageDealt() or 0),
            'damageAssisted': radio + track + stun,
            'damageAssistedRadio': radio,
            'damageAssistedTrack': track,
            'damageAssistedStun': stun,
            'frags': int(total.getFragsCount() or 0),
            'survivedBattles': int(total.getSurvivedBattlesCount() or 0),
            'xp': int(total.getXP() or 0),
            'globalRating': score(_safe_call(dossier, 'getGlobalRating')),
            'creationTime': times.get('creationTime'),
            'createdAt': times.get('createdAt'),
            'lastBattleTime': times.get('lastBattleTime'),
            'lastBattleAt': times.get('lastBattleAt'),
            'battleLifeTime': times.get('battleLifeTime'),
            'treesCut': times.get('treesCut'),
            'clanDBID': acct_stats.get('clanDBID'),
            'clanName': clan_name,
            'credits': acct_stats.get('credits'),
            'gold': acct_stats.get('gold'),
            'crystal': acct_stats.get('crystal'),
            'freeXP': acct_stats.get('freeXP'),
        }
        wtr = _current_wtr(items_cache.items)
        if wtr is not None:
            summary['wtr'] = wtr
        return summary
    except Exception as exc:
        _log('dossier extract error: {0}'.format(exc))
        return {}


def _extract_clan_info():
    """提取当前账号军团信息（若在军团内）。"""
    info = {}
    try:
        from skeletons.gui.web import IWebController
        clan_ctrl = dependency.instance(IWebController)
        if clan_ctrl is not None:
            clan_profile = _safe_call(clan_ctrl, 'getAccountProfile')
            if clan_profile is not None and not (isinstance(clan_profile, dict) and '_error' in clan_profile):
                for attr in ('getClanDbID', 'getClanAbbrev', 'getClanName', 'getRole', 'getClanFullName', 'isInClan'):
                    v = _safe_call(clan_profile, attr)
                    if v is not None:
                        info[attr] = v
                info['personalRating'] = _safe_call(clan_profile, 'getPersonalRating')
    except Exception as exc:
        info['_webCtrlError'] = to_unicode(exc)
    return info


def _extract_account_stats():
    """提取玩家资产与扩展统计（银币/金币/全局经验/债券/军团 ID 等，不含凭据）。"""
    out = {}
    try:
        items_cache = dependency.instance(IItemsCache)
        stats = items_cache.items.stats
        for attr in (
            'credits', 'gold', 'crystal', 'freeXP', 'actualCredits', 'actualGold',
            'actualCrystal', 'actualFreeXP', 'clanDBID', 'clanInfo',
            'globalRating', 'isPremiumPlus', 'premiumExpiryTime',
            'attrs', 'battlesCount', 'winBattlesCount',
        ):
            try:
                if hasattr(stats, attr):
                    val = getattr(stats, attr)
                    if not callable(val):
                        out[attr] = val
            except Exception:
                pass
    except Exception as exc:
        out['_error'] = to_unicode(exc)
    return out


def _extract_wtr_info():
    """探测游戏内新账号评级 WTR（World of Tanks Rating / 成就2.0）相关字段。"""
    wtr = {}
    # 1. 尝试从 IAchievements20Controller / IAchievementsController 获取 WTR
    for mod_path, cls_name in (
        ('skeletons.gui.game_control', 'IAchievements20Controller'),
        ('skeletons.gui.game_control', 'IAchievementsController'),
        ('skeletons.gui.shared', 'IAchievementsController'),
    ):
        try:
            mod = __import__(str(mod_path), fromlist=[str(cls_name)])
            iface = getattr(mod, cls_name, None)
            if iface is None:
                continue
            ctrl = dependency.instance(iface)
            if ctrl is None:
                continue
            methods = sorted([m for m in dir(ctrl) if any(k in m.lower() for k in ('wtr', 'rating', 'score', 'rank'))])
            entry = {'methods': methods}
            for m in methods:
                if m.startswith('get'):
                    val = _safe_call(ctrl, m)
                    if val is not None and not isinstance(val, (dict,)) or (isinstance(val, dict) and '_error' not in val):
                        entry[m] = val
            wtr[cls_name] = entry
        except Exception as exc:
            wtr[cls_name + '_error'] = to_unicode(exc)

    # 2. 尝试从 itemsCache.items.stats / dossier 上探测 wtr / rating 字段
    try:
        items_cache = dependency.instance(IItemsCache)
        stats = items_cache.items.stats
        stats_wtr = {}
        for attr in dir(stats):
            if any(k in attr.lower() for k in ('wtr', 'rating', 'personalscore')):
                if attr.startswith('_'):
                    continue
                try:
                    val = getattr(stats, attr)
                    if not callable(val):
                        stats_wtr[attr] = val
                except Exception:
                    pass
        if stats_wtr:
            wtr['statsAttrs'] = stats_wtr

        dossier = items_cache.items.getAccountDossier()
        total = dossier.getTotalStats()
        wtr['totalStatsRatingMethods'] = sorted([m for m in dir(total) if any(k in m.lower() for k in ('wtr', 'rating', 'score'))])
        rnd = dossier.getRandomStats()
        wtr['randomStatsRatingMethods'] = sorted([m for m in dir(rnd) if any(k in m.lower() for k in ('wtr', 'rating', 'score'))])
        # 尝试 dossier.getRecordValue('wtr') 或相关记录
        for rec_block, rec_name in (
            ('achievements20', 'wtr'),
            ('total', 'wtr'),
            ('a15x15', 'wtr'),
        ):
            fn = getattr(dossier, 'getRecordValue', None)
            if callable(fn):
                try:
                    wtr['record_{0}_{1}'.format(rec_block, rec_name)] = fn(rec_block, rec_name)
                except Exception:
                    pass
    except Exception as exc:
        wtr['_dossierError'] = to_unicode(exc)
    return wtr


def _extract_dossier_full():
    """
    尽可能完整地导出当前账号在客户端缓存中的全部战绩数据，
    用于实机验证 WoT 360 国服到底暴露了哪些字段与明细。
    """
    full = {}
    try:
        items_cache = dependency.instance(IItemsCache)
        dossier = items_cache.items.getAccountDossier()
        full['availableMethods'] = sorted([m for m in dir(dossier) if m.startswith('get')])

        for getter in (
            'getTotalStats',
            'getRandomStats',
            'getClanStats',
            'getCompanyStats',
            'getTeam7x7Stats',
            'getRated7x7Stats',
            'getHistoricalStats',
            'getFortBattlesStats',
            'getFortBattlesInClanStats',
            'getFortSortiesStats',
            'getFortSortiesInClanStats',
            'getGlobalMapStats',
            'getGlobalMapAbsoluteStats',
            'getGlobalMapChampionStats',
            'getGlobalMapMiddleStats',
            'getRankedStats',
            'getRanked10x10Stats',
            'getEpicBattleStats',
            'getEpicRandomStats',
            'getFalloutStats',
            'getBattleRoyaleSoloStats',
            'getBattleRoyaleSquadStats',
            'getComp7Stats',
            'getPrestigeStats',
            'getGlobalStats',
            'getGlobalRating',
            'getDossierType',
        ):
            obj = _safe_call(dossier, getter)
            if obj is not None:
                if isinstance(obj, dict) and '_error' in obj:
                    full[getter] = obj
                elif getter in ('getGlobalRating', 'getDossierType'):
                    full[getter] = obj
                else:
                    full[getter] = _extract_stats_block(obj, include_achievements=(getter == 'getTotalStats'))

        # 玩家基础信息、资产与军团
        player = BigWorld.player()
        if player is not None:
            full['playerMeta'] = {
                'databaseID': getattr(player, 'databaseID', None),
                'name': getattr(player, 'name', ''),
                'accountAttrs': getattr(player, 'accountAttrs', None),
            }
        full['accountStats'] = _extract_account_stats()
        full['clanInfo'] = _extract_clan_info()
        full['wtrInfo'] = _extract_wtr_info()

        # 采集所有已游玩车辆 + 车库车辆的元数据（不再只限于车库现有车辆）
        try:
            played_cds = set()
            ts_vehs = (full.get('getTotalStats') or {}).get('getVehicles') or {}
            if isinstance(ts_vehs, dict):
                played_cds.update(ts_vehs.keys())
            all_vehs = items_cache.items.getVehicles()
            veh_meta = {}
            for int_cd, veh in all_vehs.items():
                is_inv = bool(getattr(veh, 'isInInventory', False))
                if not is_inv and int_cd not in played_cds:
                    continue
                try:
                    role_label = ''
                    try:
                        role_label = to_unicode(getattr(veh, 'roleLabel', '') or '')
                    except Exception:
                        pass
                    role_id = None
                    try:
                        role_id = getattr(veh, 'role', None)
                    except Exception:
                        pass
                    veh_meta[int_cd] = {
                        'name': getattr(veh, 'name', ''),
                        'userName': getattr(veh, 'userName', ''),
                        'shortUserName': getattr(veh, 'shortUserName', ''),
                        'level': getattr(veh, 'level', None),
                        'type': getattr(veh, 'type', ''),
                        'nationName': getattr(veh, 'nationName', ''),
                        'role': role_id,
                        'roleLabel': role_label,
                        'isPremium': bool(getattr(veh, 'isPremium', False)),
                        'isInInventory': is_inv,
                    }
                except Exception:
                    pass
            full['vehiclesMeta'] = veh_meta
        except Exception as exc:
            full['vehiclesMetaError'] = to_unicode(exc)

    except Exception as exc:
        full['_error'] = to_unicode(exc)
        _log('dossier full extract error: {0}'.format(exc))
    return full


_orig_notify_action = None
_notify_handler_cls = None
_orig_dialog_btn_click = None
_dialog_cls = None


def _notify(msg):
    if IN_GAME:
        try:
            SystemMessages.pushMessage(to_unicode(msg), type=SystemMessages.SM_TYPE.Information)
        except Exception as exc:
            _log('notify error: {0}'.format(exc))


def _show_battle_notice(worker):
    # 仅在车库主线程调用游戏 UI，切换账号后不显示其他账号的战斗。
    if worker is not _exporter or worker._stop.is_set():
        return
    BigWorld.callback(1.0, lambda: _show_battle_notice(worker))
    if _in_hangar and time.time() - _hangar_since >= 5:
        try:
            _poll_results(worker)
        except Exception as exc:
            _log('settlement poll error: {0}'.format(type(exc).__name__))
    if not _in_hangar or not worker.battle_notices:
        return
    active = _current_identity()[0]
    if not active:
        return
    aid, result = worker.battle_notices.popleft()
    if aid == active:
        title = '战斗上报成功' if result['ok'] else '战斗上报失败'
        hint = '\n云端每 5 分钟归档，归档后可刷新网站。' if result['ok'] else ''
        _notify('履迹 · {0}\n{1}{2}'.format(title, result['message'], hint))


def _check_update():
    if not _in_hangar or not IN_GAME:
        return
    try:
        _updates.check(_game_version())
        _show_update()
    except Exception:
        _log('update check unavailable')


def _show_update():
    if not _in_hangar or not IN_GAME:
        return
    if _updates.worker and _updates.worker.is_alive():
        BigWorld.callback(0.5, _show_update)
        return
    release = _updates.take_notice()
    if not release:
        return
    lines = ['履迹 · 战绩助手有新版本', '当前 v{0} → 最新 v{1}'.format(__version__, release['version']),
             '退出游戏后安装，以下方式任选一种。']
    if 'wbp' in release:
        lines.append('<a href="event:bklab:update_wbp"><b>[偶游盒子下载 WBP]</b></a>')
    lines.append('<a href="event:bklab:update_mod"><b>[手动下载 WOTMOD]</b></a>')
    _notify('\n\n'.join(lines))


def _notify_ready(acct_dir):
    msg = (
        '履迹 · 战绩助手已就绪（v{0}）\n'
        '数据目录：{1}\n\n'
        '<a href="event:bklab:open_dir"><b>[打开目录]</b></a>\n\n'
        '<a href="event:bklab:open_settings"><b>[插件设置]</b></a>\n\n'
        '<a href="event:bklab:open_web"><b>[履迹网站 · 一键登录]</b></a>\n\n'
        '<a href="event:bklab:copy_login"><b>[复制登录链接 · 60秒]</b></a>\n\n'
        '<a href="event:bklab:offline"><b>[下载离线版]</b></a>\n\n'
        '<a href="event:bklab:feedback"><b>[意见反馈]</b></a>'
    ).format(__version__, acct_dir)
    _notify(msg)


def _open_url_in_browser(url):
    try:
        if IN_GAME and hasattr(BigWorld, 'wg_openWebBrowser'):
            if BigWorld.wg_openWebBrowser(str(url)) is not False:
                return True
    except Exception:
        _log('wg_openWebBrowser failed')
    try:
        if callable(getattr(webbrowser, 'open', None)) and webbrowser.open(url):
            return True
    except Exception:
        _log('browser fallback failed')
    _notify('无法启动浏览器，请检查系统默认浏览器设置。')
    return False


def _settings_get_status():
    aid, name = _current_identity()
    if not aid:
        aid, name = _last_identity
    if not aid:
        return {'accountId': '', 'playerName': '', 'accountDir': _config.get_export_root(), 'lastSyncAt': '未进入车库', 'pendingCount': 0}
    st = _exporter.get_sync_status(aid)
    st['accountId'] = aid
    st['playerName'] = name
    st['accountDir'] = _config.get_account_dir(aid)
    return st


def _settings_update(body):
    aid, name = _current_identity()
    if not aid:
        aid, name = _last_identity
    if not aid:
        return {'ok': False, 'message': '尚未获取当前账号'}
    allowed = ('localExport', 'cloudUpload', 'mapContribution', 'tacticalReplay', 'shareDiagnostics', 'expireReplay', 'vehicleDiagnostics', 'anonymizeMarkdown', 'visibility')
    updates = {}
    for k in allowed:
        if k in body:
            if k == 'visibility':
                if body[k] in ('private', 'summary', 'public'):
                    updates[k] = to_unicode(body[k])
            else:
                updates[k] = bool(body[k])
    if updates:
        cfg = dict(_config.get_account_cfg(aid), **updates)
        if not (cfg.get('tacticalReplay') and cfg.get('localExport', True) and cfg.get('cloudUpload')):
            updates['shareDiagnostics'] = False
        _config.update_account_cfg(aid, **updates)
        if 'cloudUpload' in updates and getattr(_exporter,'sessions',None):
            if not updates['cloudUpload']:
                _exporter.sessions.leave(aid,keep_snapshot=True)
            elif _in_hangar:
                _exporter.sessions.enter(aid,activate=True)
        if _in_hangar and _exporter and (updates.get('mapContribution') or updates.get('cloudUpload')):
            _exporter.check_maps(aid)
        if 'anonymizeMarkdown' in updates:
            _exporter.enqueue_regenerate_md(aid, name)
        if 'visibility' in updates:
            _exporter.enqueue_sync_privacy(aid, updates['visibility'])
    st = _settings_get_status()
    st['ok'] = True
    st['version'] = __version__
    st['message'] = '设置已保存'
    return st


def _settings_action(body):
    aid, name = _current_identity()
    if not aid:
        aid, name = _last_identity
    act = body.get('action', '')
    if act in ('pair_device','forget_device') and aid:
        if not _in_hangar or body.get('accountId')!=aid or not _config.get_account_cfg(aid).get('cloudUpload'):
            return {'ok':False,'message':'请在车库开启云端上报并刷新设置'}
        sessions=_exporter.sessions
        if act=='forget_device':
            sessions.leave(aid,keep_snapshot=True)
            _config.update_account_cfg(aid,deviceCredential='',cloudUpload=False,shareDiagnostics=False)
            return {'ok':True,'message':'本次会话已结束，本机云端上报已关闭。'}
        code=to_unicode(body.get('code') or '').strip()
        if not code or not sessions.open(aid,code=code):
            return {'ok':False,'message':sessions.message or '未能授权，请检查账号与授权码'}
        _exporter._queue.put(('session',(aid,sessions.serial)))
        return {'ok':True,'message':'设备授权成功，正在补传本账号的待传战绩。'}
    if act == 'upload_history' and aid:
        cfg = _config.get_account_cfg(aid)
        if (body.get('accountId') != aid or body.get('visibility') != cfg.get('visibility') or
                not cfg.get('cloudUpload') or not cfg.get('token')):
            return {'ok': False, 'message': '账号或设置已变化，请刷新并确认云端上报成功。'}
        queued = _exporter.enqueue_history(aid, body.get('full') is True, cfg.get('visibility'))
        return {'ok': queued, 'message': '已开始补传' if queued else '正在补传，请勿重复操作'}
    if act == 'open_dir':
        open_current_account_folder()
        return {'ok': True, 'message': '已请求打开战绩目录'}
    if act == 'regen_md' and aid:
        _exporter.enqueue_regenerate_md(aid, name)
        return {'ok': True, 'message': '已重新生成 AGENTS.md'}
    if act == 'check_sync' and aid:
        res_holder = {'ok': False, 'msg': '检查完成'}
        _exporter.manual_sync_check(aid, name, onDone=lambda ok, m: res_holder.update({'ok': ok, 'msg': m}))
        return {'ok': res_holder['ok'], 'message': res_holder['msg']}
    if act in ('open_web', 'copy_login'):
        if aid and getattr(_exporter,'sessions',None) and _exporter.sessions.current(aid).get('grantId'):
            if act=='copy_login':
                return {'ok':False,'message':'配对设备仅允许战绩上报，请使用官网登录。'}
            return {'ok':True,'url':'https://wot.ly.run/login'}
        if aid and _config.get_account_cfg(aid).get('cloudUpload'):
            url = _exporter.request_jump_ticket_url(aid)
            if _current_identity()[0] != aid or not _config.get_account_cfg(aid).get('cloudUpload'):
                return {'ok': False, 'message': '账号或同步设置已变化，请重试'}
            if not url:
                return {'ok': False, 'message': '一键登录失败，请检查云端同步后重试'}
            return {'ok': True, 'url': url}
        if act == 'copy_login':
            return {'ok': False, 'message': '请先登录游戏并开启云端上报'}
        return {'ok': True, 'url': _config.data.get('webUrl', 'https://wot.ly.run'),
                'message': '已打开网站。仅本地模式不会申请登录票据。'}
    if act == 'unbind' and aid:
        ok, msg = _exporter.unbind_email_cloud(aid)
        return {'ok': ok, 'message': msg}
    return {'ok': False, 'message': '未知操作或尚未登录账号'}


def _show_settings_panel():
    """方案 A：启动仅绑定 127.0.0.1 的本地现代设置网页并在浏览器打开（大字、完整开关、永不随游戏改版失效）。"""
    global _settings_server
    if _settings_server is None:
        _settings_server = LocalSettingsServer(_settings_get_status, _settings_update, _settings_action, logger=_log)
    url = _settings_server.start()
    if url:
        if _open_url_in_browser(url):
            _notify('已在浏览器打开「履迹 · 战绩助手」设置页。')
    else:
        _notify('启动本地设置页失败，请查看 game.log。')


def _handle_bklab_action(action_name):
    aid, name = _current_identity()
    if not aid:
        aid, name = _last_identity
    if action_name in ('bklab:update_mod', 'bklab:update_wbp'):
        url = (_updates.result or {}).get(action_name.split('_')[-1])
        if url:
            _open_url_in_browser(url)
    elif action_name == 'bklab:open_dir':
        open_current_account_folder()
    elif action_name == 'bklab:open_settings':
        _show_settings_panel()
    elif action_name == 'bklab:copy_login':
        open_web_dashboard(copy_only=True)
    elif action_name == 'bklab:open_web':
        open_web_dashboard()
    elif action_name == 'bklab:offline':
        _open_url_in_browser('https://wot.ly.run/offline.html')
    elif action_name == 'bklab:feedback':
        _open_url_in_browser('https://wot.ly.run/feedback')
    elif action_name == 'bklab:check_sync' and aid:
        _notify('正在检查数据上报状态...')
        _exporter.enqueue_manual_sync(aid, name, on_done=lambda _ok, m: _notify(m))
    elif action_name == 'bklab:regen_md' and aid:
        _exporter.enqueue_regenerate_md(aid, name)
        _notify('已加入后台任务：重新生成 AGENTS.md')
    elif action_name == 'bklab:toggle_local' and aid:
        cur = bool(_config.get_account_cfg(aid).get('localExport', True))
        _config.update_account_cfg(aid, localExport=not cur)
        _show_settings_panel()
    elif action_name == 'bklab:toggle_upload' and aid:
        cur = bool(_config.get_account_cfg(aid).get('cloudUpload', False))
        _config.update_account_cfg(aid, cloudUpload=not cur, shareDiagnostics=False)
        if getattr(_exporter,'sessions',None):
            if cur:
                _exporter.sessions.leave(aid,keep_snapshot=True)
            else:
                _exporter.sessions.enter(aid,activate=True)
        _show_settings_panel()
    elif action_name == 'bklab:toggle_anon' and aid:
        cur = bool(_config.get_account_cfg(aid).get('anonymizeMarkdown', True))
        _config.update_account_cfg(aid, anonymizeMarkdown=not cur)
        _exporter.enqueue_regenerate_md(aid, name)
        _show_settings_panel()
    elif action_name == 'bklab:cycle_visibility' and aid:
        order = ['private', 'summary', 'public']
        cur = to_unicode(_config.get_account_cfg(aid).get('visibility', 'private'))
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else 'private'
        _config.update_account_cfg(aid, visibility=nxt)
        _exporter.enqueue_sync_privacy(aid, nxt, on_done=lambda _ok, m: _notify(m))
        _show_settings_panel()


def _install_notification_action_hook():
    global _orig_notify_action, _notify_handler_cls
    if _orig_notify_action is not None or not IN_GAME:
        return
    try:
        from notification.actions_handlers import NotificationsActionsHandlers
        _notify_handler_cls = NotificationsActionsHandlers
        _orig_notify_action = NotificationsActionsHandlers.handleAction

        def _hooked_handle(self, model, typeID, entityID, actionName):
            try:
                if isinstance(actionName, (str, unicode)) and actionName.startswith('bklab:'):  # noqa: F821
                    _handle_bklab_action(to_unicode(actionName))
                    return
            except Exception as exc:
                _log('notification action error ({0}): {1}'.format(actionName, exc))
            return _orig_notify_action(self, model, typeID, entityID, actionName)

        NotificationsActionsHandlers.handleAction = _hooked_handle
        _log('hooked NotificationsActionsHandlers.handleAction')
    except Exception as exc:
        _log('hook NotificationsActionsHandlers failed: {0}'.format(exc))


def _uninstall_notification_action_hook():
    global _orig_notify_action, _notify_handler_cls, _orig_dialog_btn_click, _dialog_cls
    if _notify_handler_cls is not None and _orig_notify_action is not None:
        try:
            _notify_handler_cls.handleAction = _orig_notify_action
        except Exception:
            pass
    if _dialog_cls is not None and _orig_dialog_btn_click is not None:
        try:
            _dialog_cls.onButtonClick = _orig_dialog_btn_click
        except Exception:
            pass
    _orig_notify_action = None
    _notify_handler_cls = None
    _orig_dialog_btn_click = None
    _dialog_cls = None


def _poll_results(worker):
    tracker = worker.settlements
    aid, _ = _current_identity()
    if not _in_hangar or not aid or not tracker.pending(aid):
        return
    cfg = _config.get_account_cfg(aid)
    if not (cfg.get('localExport', True) or cfg.get('cloudUpload')):
        return
    cache = getattr(BigWorld.player(), 'battleResultsCache', None)
    if cache is None:
        return
    skip = set(to_unicode(r.get('arenaUniqueID')) for r, _, a, _ in _pending_battle_results if a == aid)
    skip.update(k for k in tracker.pending(aid) if (aid, k) in worker._seen_arenas)
    request = tracker.next_request(aid, skip, time.time())
    if not request:
        return
    arena = request[1]

    def received(code, results=None, *args, **kwargs):
        tracker.release(request)
        if worker is not _exporter or not _in_hangar or _current_identity()[0] != aid:
            return
        if isinstance(results, dict) and arena_key(results.get('arenaUniqueID')) == arena:
            _handle_raw_battle_results(results, source='service_fetch')
        else:
            _log('settlement pending arena={0} code={1}'.format(arena, code))

    # 避免自己的 get 钩子先于账号与 ID 校验消费回调。
    if _orig_cache_get is not None and _cache_cls is cache.__class__:
        _orig_cache_get(cache, int(arena), received)
    else:
        cache.get(int(arena), received)


def _retry_dossier_wtr(aid):
    _wtr_waiting.discard(aid)
    if _in_hangar and _exporter is not None and _current_identity()[0] == aid:
        _on_dossier_ready('wtr_retry')


def _on_dossier_ready(reason='event'):
    # 推迟到真正进入车库后才导出 dossier 和生成 AGENTS.md
    if not _in_hangar:
        return
    aid, name = _current_identity()
    if not aid:
        _log('dossier check ({0}): no player identity yet'.format(reason))
        return
    if aid in _dossier_exported_for:
        return
    summary = _extract_dossier_summary()
    if not summary:
        _log('dossier check ({0}): summary empty for {1}'.format(reason, aid))
        return
    # 关键：登录进车库瞬间 dossier 可能尚未从服务器同步完成，此时 totalBattles==0，继续等待后续事件
    if not summary.get('totalBattles'):
        _log('dossier check ({0}): totalBattles=0 for {1}, waiting for sync...'.format(reason, aid))
        return
    # 会话评级偶尔晚于档案同步。只等待一次，超时仍导出，避免重复写盘和上报。
    if IN_GAME and 'wtr' not in summary and reason != 'wtr_retry':
        if aid in _wtr_waiting:
            return
        _wtr_waiting.add(aid)
        try:
            BigWorld.callback(4.0, lambda: _retry_dossier_wtr(aid))
            return
        except Exception:
            _wtr_waiting.discard(aid)
    full_dossier = _extract_dossier_full()
    if 'wtr' in summary and isinstance(full_dossier, dict):
        full_dossier['wtr'] = summary['wtr']
    if hasattr(_exporter, 'settlements'):
        if getattr(_exporter,'sessions',None):
            _exporter.sessions.enter(aid)
        _exporter.settlements.track(aid)
    _dossier_exported_for.add(aid)
    _rating_baselines[aid] = summary
    acct_dir = _config.get_account_dir(aid)
    gv = _game_version()
    _log('exporting dossier ({0}) for {1} ({2}, battles={3}) -> {4}'.format(reason, aid, name, summary['totalBattles'], acct_dir))
    _exporter.enqueue_dossier(aid, name, summary, game_version=gv, full_payload=full_dossier)
    _notify_ready(acct_dir)
    if aid not in _replay_imported_for:
        _replay_imported_for.add(aid)
        _exporter.enqueue_cache_scan(aid, name)
        _exporter.enqueue_replay_import(aid, name, os.path.join(os.getcwd(), 'replays'), game_version=gv)


def _current_credits_balance():
    """读取当前账号车库银币余额（仅用于实时/最新场次记录）。"""
    if not IN_GAME:
        return None
    try:
        items_cache = dependency.instance(IItemsCache)
        val = getattr(items_cache.items.stats, 'credits', None)
        if val is not None:
            return int(val)
    except Exception:
        pass
    return None


def _retry_battle_snapshot(aid):
    _rating_retry.discard(aid)
    if _in_hangar and _exporter is not None and (aid is None or _current_identity()[0] == aid):
        _flush_pending_battles('rating_retry')


def _flush_pending_battles(reason='hangar_delay'):
    """游戏线程只读客户端缓存，按账号、场次去重，后台队列负责落盘。"""
    if not _pending_battle_results or _exporter is None:
        return
    if reason != 'fini' and not _in_hangar:
        return
    active, active_name = _current_identity()
    if active in _rating_retry and reason != 'fini':
        return
    if not active and IN_GAME and reason not in ('rating_retry', 'fini'):
        # 车库事件可能早于 Account 对象就绪，不能凭缓存身份读取另一账号的评级。
        _rating_retry.add(None)
        try:
            BigWorld.callback(4.0, lambda: _retry_battle_snapshot(None))
            return
        except Exception:
            _rating_retry.discard(None)
    gv = _game_version()
    unique = {}
    for results, source, aid, name in _pending_battle_results:
        arena = to_unicode(results.get('arenaUniqueID', ''))
        key = (aid, arena)
        if not arena or key in _exporter._seen_arenas:
            continue
        if key not in unique or source == 'live_result' or unique[key][1] == 'battle_results_disk':
            unique[key] = (results, source, aid, name)
    records = []
    live = []
    for results, source, aid, name in unique.values():
        try:
            summary = extract_battle_summary(
                results, aid, region=_config.data.get('region', 'CN'), game_version=gv, source=source,
            )
            if not summary:
                continue
            stamp = summary.get('battleTime') or 0
            if isinstance(stamp, integer_types + (float,)) and stamp > 1e12:
                stamp /= 1000.0
            historical = source in ('battle_results_disk', 'replay') or (
                source != 'live_result' and isinstance(stamp, integer_types + (float,)) and stamp < _session_start)
            if historical:
                summary['ratingScope'] = 'historical'
            elif active == aid and _in_hangar:
                live.append(summary)
            records.append((aid, name, summary, results))
        except Exception as exc:
            _log('flush battle error ({0}): {1}'.format(source, exc))

    if live:
        previous = _rating_baselines.get(active, {})
        current = _extract_dossier_summary() or {}
        count = current.get('totalBattles') or 0
        if IN_GAME and reason not in ('rating_retry', 'fini') and (
                count <= previous.get('totalBattles', 0) or
                not score(current.get('globalRating')) or not score(current.get('wtr'))):
            _rating_retry.add(active)
            try:
                BigWorld.callback(4.0, lambda: _retry_battle_snapshot(active))
                return
            except Exception:
                _rating_retry.discard(active)
        captured = datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        fields = rating_fields(previous, current, len(live), captured)
        for summary in live:
            summary.update(fields)
        credits = _current_credits_balance()
        if credits is not None and len(live) == 1:
            live[0]['creditsBalance'] = credits
        if count:
            try:
                full = _extract_dossier_full()
                if not full or '_error' in full:
                    full = None  # 不用错误对象覆盖上次有效的完整档案
                    _log('post-battle full dossier unavailable')
                else:
                    full['getGlobalRating'] = fields['globalRating']
                    if fields['wtr'] is not None:
                        full['wtr'] = fields['wtr']
                _exporter.enqueue_dossier(active, active_name, current, game_version=gv,
                                          full_payload=full, local_refresh=True, captured_at=captured)
            except Exception as exc:
                _log('post-battle dossier refresh failed: {0}'.format(exc))
        # 缺失快照也切断基线，不能将两场累积的变化归给下一场。
        _rating_baselines[active] = current if count and count != previous.get('totalBattles') else {}
    del _pending_battle_results[:]
    for aid, name, summary, results in records:
        try:
            _exporter.enqueue_battle(aid, name, summary, raw=results, game_version=gv)
        except Exception as exc:
            _log('enqueue battle error: {0}'.format(exc))


def _install_live_battle_cache_hook():
    """直接从在线 BigWorld.player().battleResultsCache 拿真实类进行 hook，不依赖模块路径名。"""
    global _orig_cache_get, _cache_cls
    if _orig_cache_get is not None or not IN_GAME:
        return
    try:
        player = BigWorld.player()
        cache = getattr(player, 'battleResultsCache', None)
        if cache is None:
            return
        cls = cache.__class__
        if not hasattr(cls, 'get'):
            return
        _cache_cls = cls
        _orig_cache_get = cls.get

        def _hooked_get(self, arenaUniqueID, callback):
            def _wrapped_cb(responseCode, results=None, *args, **kwargs):
                try:
                    if results and isinstance(results, dict):
                        _handle_raw_battle_results(results, source='battle_results_cache')
                except Exception as exc:
                    _log('live BattleResultsCache hook error: {0}'.format(exc))
                if callback is not None:
                    return callback(responseCode, results, *args, **kwargs)
            return _orig_cache_get(self, arenaUniqueID, _wrapped_cb)

        cls.get = _hooked_get
        _log('hooked live battleResultsCache class: {0}.{1}'.format(cls.__module__, cls.__name__))
    except Exception as exc:
        _log('hook live battleResultsCache error: {0}'.format(exc))


def _register_avatar(generation, attempt=0):
    if generation != _battle_generation or _in_hangar or not _exporter:
        return
    try:
        import BattleReplay
        playing = getattr(getattr(BattleReplay, 'g_replayCtrl', None), 'isPlaying', False)
        if (playing() if callable(playing) else playing):
            if os.environ.get('LUJI_R7_PROFILE'):
                try:
                    from bklab_wot_stats import replay_benchmark
                    avatar=BigWorld.player()
                    roster=getattr(getattr(avatar,'arena',None),'vehicles',{}) or {}
                    own=roster.get(getattr(avatar,'playerVehicleID',None),{}) or {}
                    owner=to_unicode(getattr(avatar,'databaseID',None) or own.get('accountDBID') or '')
                    if owner.isdigit() and int(owner)>0 and _exporter.config.get_account_cfg(owner).get('localExport',True):
                        replay_benchmark.begin(BigWorld,_exporter,owner)
                    elif not owner and attempt<30:
                        BigWorld.callback(1.,lambda:_register_avatar(generation,attempt+1))
                except Exception as exc:
                    _log('replay diagnostics unavailable '+type(exc).__name__)
            return
    except ImportError:
        pass
    player = BigWorld.player()
    arena = arena_key(getattr(player, 'arenaUniqueID', None) or
                      getattr(getattr(player, 'arena', None), 'arenaUniqueID', None))
    aid = to_unicode(getattr(player, 'databaseID', None) or _last_identity[0] or '')
    if arena and aid:
        _exporter.settlements.track(aid, arena)
        from bklab_wot_stats import preview
        cfg = _exporter.config.get_account_cfg(aid)
        if preview.enabled(cfg):
            try:
                from bklab_wot_stats import aim_probe
                trace = {'diagnosticRound': 8, 'arenaUniqueID': arena, 'pluginVersion': __version__,
                         'previewSchema': 1, 'shareAtStart': preview.consent(cfg)}
                if _aim_session:
                    _aim_session[1].close()
                recorder = aim_probe.start(BigWorld, lambda: generation == _battle_generation and not _in_hangar
                                and bool(_aim_session) and _aim_session[-1] is trace, trace)
                _aim_session[:] = [aid, recorder, trace]
            except Exception as exc:
                _log('aim diagnostic unavailable ' + type(exc).__name__)
        _log('tracking battle arena={0}'.format(arena))
    elif attempt < 6:
        BigWorld.callback(1.0, lambda: _register_avatar(generation, attempt + 1))
    else:
        _log('battle identity not available')


def _on_avatar_become_player():
    global _in_hangar, _battle_generation, _dashboard_pending
    _dashboard_pending = None
    _in_hangar = False
    _battle_generation += 1
    if _exporter is not None:
        _exporter.pause()
        _log('entered battle: background worker paused')
        if IN_GAME:
            _register_avatar(_battle_generation)


_diagnostic_results = {}
_aim_session = []
_diagnostic_ticket = 0


def _schedule_vehicle_diagnostic():
    # 每次启动每个账号只完成一次。中途进战斗则丢弃未完成的扫描，下次回车库重试。
    global _diagnostic_ticket
    _diagnostic_ticket += 1
    ticket, generation, worker = _diagnostic_ticket, _battle_generation, _exporter

    def active():
        return (_in_hangar and _diagnostic_ticket == ticket and generation == _battle_generation
                and worker is not None and worker is _exporter and not worker.is_paused())

    def start(retries=3):
        if not active():
            return
        try:
            aid = _current_identity()[0]
            if not aid:
                raise ValueError('account not ready')
            if aid in _diagnostic_results:
                notify_result(aid)
                return
            cfg = worker.config.get_account_cfg(aid)
            if not cfg.get('localExport', True) or not cfg.get('vehicleDiagnostics'):
                return
            from items import vehicles
            from bklab_wot_stats.vehicle_diagnostic import capture
            from bklab_wot_stats.vehicle_probe import Context
            items = dependency.instance(IItemsCache).items
            context = Context(items, vehicles)
            catalog = items.getVehicles()
            if not catalog:
                raise ValueError('empty vehicle list')
            played = None
            try:
                history = items.getAccountDossier().getTotalStats().getVehicles()
                if isinstance(history, dict) and history:
                    played = set(int(cd) for cd in history)
            except Exception:
                pass
            pending = list(catalog.items())
            rows = []

            def step():
                try:
                    if not active() or _current_identity()[0] != aid:
                        return
                    deadline = time.time() + 0.002
                    for _ in range(6):
                        cd, vehicle = pending.pop()
                        rows.append(capture(cd, vehicle, vehicles.getVehicleType, played, context))
                        if not pending or time.time() >= deadline:
                            break
                    if pending:
                        BigWorld.callback(0.03, step)
                        return
                    result = {}
                    worker.enqueue_vehicle_diagnostic(aid, _game_version(), rows, result, context.meta)
                    _diagnostic_results[aid] = result
                    notify_result(aid)
                except Exception as exc:
                    _notify('履迹车辆诊断中断：' + type(exc).__name__)

            _notify('履迹第四轮诊断：正在车库复查 {0} 辆车的装填、热量与装甲位置，仅在本地保存。'.format(len(pending)))
            step()
        except Exception as exc:
            if retries:
                BigWorld.callback(5.0, lambda: start(retries - 1))
            else:
                _notify('履迹车辆诊断启动失败：' + type(exc).__name__)

    def notify_result(aid):
        if not active() or _current_identity()[0] != aid:
            return
        result = _diagnostic_results[aid]
        if result.get('notified'):
            return
        if 'message' not in result:
            BigWorld.callback(1.0, lambda: notify_result(aid))
            return
        _notify(result['message'])
        result['notified'] = True

    BigWorld.callback(12.5, start)


def _on_account_show_gui(_ctx):
    global _in_hangar, _hangar_since
    _in_hangar = True
    _hangar_since = time.time()
    aid, _ = _current_identity()
    if aid and _exporter:
        if getattr(_exporter,'sessions',None):
            _exporter.sessions.enter(aid)
        _exporter.settlements.track(aid)
    if _exporter is not None and _exporter.is_paused():
        _exporter.resume()
        _log('returned to hangar: background worker resumed')
    if _aim_session:
        owner, recorder, trace = _aim_session
        recorder.close()
        del _aim_session[:]
        if owner == aid and _exporter and trace.get('vehicle'):
            trace['gameVersion'] = _game_version()
            _exporter.enqueue_aim_probe(owner, trace)
    if _exporter:
        _exporter.check_maps(aid)
    _log('event: onAccountShowGUI')
    _install_live_battle_cache_hook()
    if IN_GAME:
        try:
            # 延后执行，避免和车库首帧加载争抢主线程
            BigWorld.callback(2.0, lambda: _on_dossier_ready('callback_2s'))
            BigWorld.callback(5.0, lambda: _on_dossier_ready('callback_5s'))
            BigWorld.callback(10.0, lambda: _on_dossier_ready('callback_10s'))
            BigWorld.callback(4.0, lambda: _flush_pending_battles('hangar_4s'))
            BigWorld.callback(12.0, _check_update)
            _schedule_vehicle_diagnostic()
        except Exception:
            _on_dossier_ready('onAccountShowGUI')
            _flush_pending_battles('onAccountShowGUI')
    else:
        _on_dossier_ready('onAccountShowGUI')
        _flush_pending_battles('onAccountShowGUI')


def _on_items_sync_completed(update_reason, _diff):
    _on_dossier_ready('itemsSync:{0}'.format(update_reason))


_orig_cache_get = None
_cache_cls = None


def _handle_raw_battle_results(results, source='unknown'):
    if not isinstance(results, dict):
        return
    arena_id = results.get('arenaUniqueID')
    common = results.get('common') or {}
    if not arena_key(arena_id) or not isinstance(common, dict):
        return
    if not (results.get('battleTime') or common.get('arenaCreateTime')) or not results.get('personal'):
        return
    aid, name = _current_identity()
    # 战斗结束切回大厅的几秒内 BigWorld.player() 仍是 Avatar（无 databaseID），回退到缓存或结算字典自身字段
    if not aid:
        aid, name = _last_identity
    if not aid:
        try:
            avatar_info = (results.get('personal') or {}).get('avatar') or {}
            dbid = avatar_info.get('accountDBID')
            if dbid:
                aid = to_unicode(dbid)
                player_entry = (results.get('players') or {}).get(dbid) or {}
                name = to_unicode(player_entry.get('name', ''))
        except Exception:
            pass
    if not aid:
        _log('battle results ({0}) arena={1}: no player identity'.format(source, arena_id))
        return
    personal = results.get('personal')
    avatar = personal.get('avatar') if isinstance(personal, dict) else None
    owner = avatar.get('accountDBID') if isinstance(avatar, dict) else None
    if owner and to_unicode(owner) != aid:
        return
    if not _exporter or _exporter.settlements.completed(aid, to_unicode(arena_id)):
        return
    # 先轻量缓存，不阻塞战斗结算切回大厅的加载帧；由车库延迟回调统一交给后台线程处理
    _pending_battle_results.append((results, source, aid, name))
    _log('queued battle ({0}) arena={1} for {2} (deferred until hangar)'.format(source, arena_id, aid))
    if _in_hangar and IN_GAME:
        try:
            BigWorld.callback(4.0, lambda: _flush_pending_battles('post_battle_4s'))
        except Exception:
            _flush_pending_battles('immediate')


def _on_battle_results(is_player_vehicle, results):
    if not is_player_vehicle or not isinstance(results, dict):
        return
    _handle_raw_battle_results(results, source='live_result')


def _install_battle_results_cache_hook():
    """Hook BattleResultsCache.get（兼容 PascalCase 模块名），拦截完整 30 人结算字典。"""
    global _orig_cache_get, _cache_cls
    BattleResultsCache = None
    for mod_name in ('account_helpers.BattleResultsCache', 'account_helpers.battle_results_cache'):
        try:
            mod = __import__(str(mod_name), fromlist=[str('BattleResultsCache')])
            cls = getattr(mod, 'BattleResultsCache', None)
            if cls is not None:
                BattleResultsCache = cls
                _log('found BattleResultsCache in {0}'.format(mod_name))
                break
        except Exception as exc:
            _log('import {0} failed: {1}'.format(mod_name, exc))
    if BattleResultsCache is None:
        return
    if _orig_cache_get is not None:
        return
    _cache_cls = BattleResultsCache
    _orig_cache_get = BattleResultsCache.get

    def _hooked_get(self, arenaUniqueID, callback):
        def _wrapped_cb(responseCode, results=None, *args, **kwargs):
            try:
                if results and isinstance(results, dict):
                    _handle_raw_battle_results(results, source='BattleResultsCache.get')
            except Exception as exc:
                _log('BattleResultsCache hook error: {0}'.format(exc))
            if callback is not None:
                return callback(responseCode, results, *args, **kwargs)
        return _orig_cache_get(self, arenaUniqueID, _wrapped_cb)

    BattleResultsCache.get = _hooked_get
    _log('hooked BattleResultsCache.get')


def _uninstall_battle_results_cache_hook():
    global _orig_cache_get, _cache_cls
    if _cache_cls is not None and _orig_cache_get is not None:
        try:
            _cache_cls.get = _orig_cache_get
        except Exception:
            pass
    _orig_cache_get = None
    _cache_cls = None


def _on_service_result_posted(arenaUniqueID, isNormalCompletion=False, *args, **kwargs):
    _track_notification(arenaUniqueID)


def _track_notification(arena):
    aid = _current_identity()[0] or _last_identity[0]
    if aid and _exporter and arena_key(arena) and (aid, to_unicode(arena)) not in _exporter._seen_arenas:
        _exporter.settlements.track(aid, arena)


def _on_result_received_service():
    """订阅 IBattleResultsService.onResultPosted（若存在）以捕获提前退场的结算。"""
    try:
        from skeletons.gui.battle_results import IBattleResultsService
        svc = dependency.instance(IBattleResultsService)
        if hasattr(svc, 'onResultPosted'):
            svc.onResultPosted += _on_service_result_posted
            _log('subscribed IBattleResultsService.onResultPosted')
        else:
            _log('IBattleResultsService has no onResultPosted; attrs={0}'.format(
                [a for a in dir(svc) if 'result' in a.lower() or 'post' in a.lower()][:20]
            ))
    except Exception as exc:
        _log('subscribe IBattleResultsService failed: {0}'.format(exc))


def open_current_account_folder():
    """供外部快捷调用：打开当前登录账号的本地战绩目录（支持中文路径）。"""
    aid, _ = _current_identity()
    if not aid:
        aid, _ = _last_identity
    target = _config.get_account_dir(aid) if aid else _config.get_export_root()
    open_folder_native(target, logger=_log)


def open_web_dashboard(copy_only=False):
    """通过一次性短时票据打开查询网站（未开启云端上报则直接打开首页）。"""
    global _dashboard_pending
    aid, _ = _current_identity()
    home = _config.data.get('webUrl') or 'https://wot.ly.run'
    if aid and getattr(_exporter,'sessions',None) and _exporter.sessions.current(aid).get('grantId'):
        _notify('配对设备仅允许战绩上报，请使用官网登录。')
        if not copy_only:
            _open_url_in_browser('https://wot.ly.run/login')
        return
    if not aid or not _config.get_account_cfg(aid).get('cloudUpload'):
        if copy_only:
            _notify('请先登录游戏并在插件设置中开启云端上报。')
            return
        _open_url_in_browser(home)
        return
    if not _in_hangar:
        return
    if _dashboard_pending and _dashboard_pending[0] == aid:
        return
    result = _exporter.enqueue_dashboard(aid)
    _dashboard_pending = (aid, result)
    deadline = time.time() + max(15, int(_config.data.get('timeoutSeconds', 10)) + 5)

    def _open_when_ready():
        global _dashboard_pending
        if _dashboard_pending != (aid, result):
            return
        if _current_identity()[0] != aid or not _in_hangar:
            _dashboard_pending = None
            return
        # 单消费者队列。只在游戏线程调度回调、调用客户端浏览器，不等待网络。
        if result.empty() and time.time() < deadline:
            BigWorld.callback(0.15, _open_when_ready)
            return
        _dashboard_pending = None
        expired = result.empty()
        if expired:
            _log('ticket deadline exceeded')
        url = None if expired else result.get_nowait()
        if not url or not _config.get_account_cfg(aid).get('cloudUpload'):
            reason = '登录请求超时' if expired else '未能获取登录票据'
            if not _config.get_account_cfg(aid).get('cloudUpload'):
                reason = '云端上报已关闭'
            if copy_only:
                _notify(reason + '，未复制登录链接。')
                return
            _notify('未能一键登录，已改为打开首页。' + reason + '，请稍后重试。')
            url = home
        if copy_only:
            try:
                if BigWorld.wg_copyToClipboard(str(url)) is not False:
                    _notify('登录链接已复制，60 秒内仅可使用一次。仅供本人使用，请勿转发他人。')
                    return
            except Exception:
                pass
            _notify('剪贴板不可用，请到插件设置中复制登录链接。')
            return
        _open_url_in_browser(url)

    BigWorld.callback(0.15, _open_when_ready)


def _on_service_channel_message(_clientID, message):
    """监听大厅系统通知消息：提前退场的战斗在后台结束时，会自动收到带 arenaUniqueID 的结算通知。"""
    try:
        data = getattr(message, 'data', None)
        if not isinstance(data, dict):
            return
        _track_notification(data.get('arenaUniqueID'))
    except Exception as exc:
        _log('service channel handler error: {0}'.format(exc))


def _subscribe_service_channel():
    try:
        from messenger.proto.events import g_messengerEvents
        g_messengerEvents.serviceChannel.onChatMessageReceived += _on_service_channel_message
        _log('subscribed g_messengerEvents.serviceChannel.onChatMessageReceived')
    except Exception as exc:
        _log('subscribe serviceChannel failed: {0}'.format(exc))


def _unsubscribe_service_channel():
    try:
        from messenger.proto.events import g_messengerEvents
        g_messengerEvents.serviceChannel.onChatMessageReceived -= _on_service_channel_message
    except Exception:
        pass


def _plugin_disconnect(*args, **kwargs):
    global _last_identity, _in_hangar
    if _exporter and getattr(_exporter,'sessions',None):
        _exporter.sessions.leave()
    _dossier_exported_for.clear()
    _last_identity = (None,None)
    _in_hangar = False


def init():
    global _config, _exporter
    _config = PluginConfig(user_config_path(), legacy_path=_CONFIG_PATH)
    _exporter = StatsExporter(_config, logger=_log)
    from bklab_wot_stats.plugin_sessions import PluginSessions
    _exporter.sessions = PluginSessions(_exporter)
    _exporter.start()
    if IN_GAME:
        _show_battle_notice(_exporter)
        if hasattr(g_playerEvents,'onDisconnected'):
            g_playerEvents.onDisconnected += _plugin_disconnect
        g_playerEvents.onDossiersResync += _on_dossier_ready
        g_playerEvents.onAccountShowGUI += _on_account_show_gui
        g_playerEvents.onAvatarBecomePlayer += _on_avatar_become_player
        g_playerEvents.onBattleResultsReceived += _on_battle_results
        _install_battle_results_cache_hook()
        _on_result_received_service()
        _subscribe_service_channel()
        _install_notification_action_hook()
        try:
            items_cache = dependency.instance(IItemsCache)
            items_cache.onSyncCompleted += _on_items_sync_completed
        except Exception as exc:
            _log('subscribe IItemsCache.onSyncCompleted failed: {0}'.format(exc))
    _log('initialized v{0}'.format(__version__))


def fini():
    global _dashboard_pending, _in_hangar
    _in_hangar = False
    _dashboard_pending = None
    if _aim_session:
        _aim_session[1].close()
        del _aim_session[:]
    if os.environ.get('LUJI_R7_PROFILE'):
        try:
            from bklab_wot_stats import replay_benchmark
            replay_benchmark.finish()
        except Exception as exc:
            _log('replay performance shutdown '+type(exc).__name__)
    if IN_GAME:
        try:
            _flush_pending_battles('fini')
        except Exception:
            pass
        _unsubscribe_service_channel()
        _uninstall_notification_action_hook()
        _uninstall_battle_results_cache_hook()
        try:
            if hasattr(g_playerEvents,'onDisconnected'):
                g_playerEvents.onDisconnected -= _plugin_disconnect
            g_playerEvents.onDossiersResync -= _on_dossier_ready
            g_playerEvents.onAccountShowGUI -= _on_account_show_gui
            g_playerEvents.onAvatarBecomePlayer -= _on_avatar_become_player
            g_playerEvents.onBattleResultsReceived -= _on_battle_results
        except Exception:
            pass
        try:
            from skeletons.gui.battle_results import IBattleResultsService
            svc = dependency.instance(IBattleResultsService)
            if hasattr(svc, 'onResultPosted'):
                svc.onResultPosted -= _on_service_result_posted
        except Exception:
            pass
        try:
            items_cache = dependency.instance(IItemsCache)
            items_cache.onSyncCompleted -= _on_items_sync_completed
        except Exception:
            pass
    _plugin_disconnect()
    if _settings_server is not None:
        _settings_server.stop()
    if _exporter is not None:
        _exporter.stop()
    _log('stopped')
