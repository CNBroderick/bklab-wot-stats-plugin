# -*- coding: utf-8 -*-
"""
本地导出、AGENTS.md 自动刷新、异步队列、云端 HMAC 签名上报与失败重试（按 accountId 隔离）。
严格兼容 Python 2.7 与 Python 3.x。
"""
from __future__ import unicode_literals

from collections import deque
import io
import json
import os
import re
import sys
import threading
import time
from datetime import datetime

from . import __version__
from .cn_time import cn_time, sync_label
from .config import atomic_write_text, ensure_dir
from .history import history_batches, import_body, check_import
from .markdown_gen import render_agents_md
from .replay_parser import parse_wotreplay_results
from .settlements import Settlements, arena_key
from .sanitize import extract_battle_summary, sanitize_value, to_unicode
from .settings_server import LocalSettingsServer
from .signer import sign_plugin_headers

PY2 = sys.version_info[0] == 2
if PY2:
    import Queue as queue_mod  # noqa: F401
    import urllib2 as url_req
    HTTPError = url_req.HTTPError
else:
    import queue as queue_mod
    import urllib.request as url_req
    from urllib.error import HTTPError


def open_folder_native(path, logger=None):
    """
    在 Windows 上打开目录（绝不在 WoT 主线程直接调用 os.startfile，避免 0xC0000005 闪退）。
    依次尝试：独立线程 subprocess explorer.exe -> os.system('explorer "..."')。
    """
    def _log(msg):
        if logger:
            logger(to_unicode(msg))

    target = ensure_dir(path)
    _log('open_folder_native: {0}'.format(target))
    if os.name == 'nt':
        def _launch():
            arg = target
            if PY2 and isinstance(arg, unicode):  # noqa: F821
                try:
                    arg = arg.encode('mbcs')
                except Exception:
                    arg = arg.encode('utf-8', 'replace')
            # 方式 1：subprocess.Popen explorer.exe（全部传 bytes，避免 unicode_literals 混用触发 utf8 解码报错）
            try:
                import subprocess
                subprocess.Popen([b'explorer.exe', arg])
                _log('open_folder_native: launched via subprocess explorer.exe')
                return
            except Exception as exc:
                _log('open_folder_native subprocess failed: {0}'.format(exc))
            # 方式 2：os.system start explorer（全 bytes）
            try:
                cmd = b'start "" explorer.exe "' + arg.replace(b'"', b'') + b'"'
                rc = os.system(cmd)
                _log('open_folder_native: os.system rc={0}'.format(rc))
                return
            except Exception as exc:
                _log('open_folder_native os.system failed: {0}'.format(exc))
        t = threading.Thread(target=_launch)
        t.daemon = True
        t.start()
    return target


def _month_from_battle_time(battle_time):
    try:
        return cn_time(battle_time).strftime('%Y-%m')
    except (ValueError, TypeError, OverflowError, OSError):
        return cn_time().strftime('%Y-%m')


class StatsExporter(object):
    def __init__(self, config, logger=None, http_post=None):
        self.config = config
        self.sessions = None
        self.logger = logger
        self.http_post = http_post or self._default_http_post
        self._queue = queue_mod.Queue()
        self._stop = threading.Event()
        self._allow_work = threading.Event()
        self._allow_work.set()
        self._worker = None
        self._login_worker = None
        self.map_owner = None
        self._map_checks = set()
        self._seen_arenas = set()
        self.settlements = Settlements(config, self._log)
        self.replay_audits = {}
        self.battle_notices = deque(maxlen=32)
        self._pending_lock = threading.RLock()
        self._history_state = {}
        self._history_lock = threading.Lock()
        self._last_dossier = {}
        self._last_dossier_full = {}
        self._recent_battles = {}

    def _log(self, msg):
        if self.logger:
            self.logger(to_unicode(msg))

    def start(self):
        if self._worker is None or not self._worker.is_alive():
            self.settlements.start()
            self._worker = threading.Thread(target=self._run)
            self._worker.daemon = True
            self._worker.start()

    def pause(self):
        """进入战斗时暂停后台写盘/上报/录像导入，避免和战斗加载抢占资源。"""
        self._allow_work.clear()

    def resume(self):
        """返回车库后恢复后台任务。"""
        self._allow_work.set()

    def is_paused(self):
        return not self._allow_work.is_set()

    def _wait_if_paused(self):
        while not self._stop.is_set() and not self._allow_work.is_set():
            self._allow_work.wait(0.5)

    def stop(self, timeout=2.0):
        self._stop.set()
        self._allow_work.set()
        self._queue.put(None)
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout)
        self.settlements.stop(timeout)

    def enqueue_dossier(self, account_id, player_name, payload, game_version='', full_payload=None,
                        local_refresh=False, captured_at=None):
        self._queue.put(('dossier', {
            'accountId': to_unicode(account_id),
            'playerName': to_unicode(player_name),
            'login_serial': self.sessions.serial if self.sessions else None,
            'payload': sanitize_value(payload),
            'fullPayload': sanitize_value(full_payload) if full_payload is not None else None,
            'local_refresh': local_refresh,
            'captured_at': captured_at,
            'gameVersion': to_unicode(game_version),
        }))

    def enqueue_battle(self, account_id, player_name, summary, raw=None, game_version=''):
        aid = to_unicode(account_id)
        arena = to_unicode(summary.get('arenaUniqueID', ''))
        if not arena or (aid, arena) in self._seen_arenas or self.settlements.completed(aid, arena):
            return False
        self._seen_arenas.add((aid, arena))
        self._queue.put(('battle', {
            'accountId': aid,
            'playerName': to_unicode(player_name),
            'summary': sanitize_value(summary),
            'raw': sanitize_value(raw) if raw is not None else None,
            'gameVersion': to_unicode(game_version),
        }))
        return True

    def enqueue_regenerate_md(self, account_id, player_name):
        self._queue.put(('regen_md', {
            'account_id': to_unicode(account_id),
            'player_name': to_unicode(player_name),
        }))

    def enqueue_replay_import(self, account_id, player_name, replays_dir, game_version='', on_done=None):
        self._queue.put(('import_replays', {
            'accountId': to_unicode(account_id),
            'playerName': to_unicode(player_name),
            'replaysDir': to_unicode(replays_dir),
            'gameVersion': to_unicode(game_version),
            'onDone': on_done,
        }))

    def enqueue_manual_sync(self, account_id, player_name, on_done=None):
        self._queue.put(('manual_sync', {
            'accountId': to_unicode(account_id),
            'playerName': to_unicode(player_name),
            'onDone': on_done,
        }))

    def enqueue_sync_privacy(self, account_id, visibility, on_done=None):
        self._queue.put(('sync_privacy', {
            'accountId': to_unicode(account_id),
            'visibility': to_unicode(visibility),
            'onDone': on_done,
        }))

    def enqueue_aim_probe(self, aid, trace):
        self._queue.put(('aim_probe', (aid, trace)))

    def _save_aim_probe(self, aid, trace):
        if not self.config.get_account_cfg(aid).get('localExport', True):
            return
        from .aim_probe import analyze
        from . import preview
        folder = self.config.get_account_dir(aid)
        cfg = self.config.get_account_cfg(aid)
        if trace.get('previewSchema'):
            if not preview.enabled(cfg):
                return
            base = os.path.join(preview.directory(folder,trace['arenaUniqueID']), 'battle')
            if os.path.isfile(base+'.json'):
                return
            preview.classify(trace)
        else:
            base = os.path.join(self.config.get_account_dir(aid), 'diagnostics',
                            (('ares-r' if trace.get('isAres', True) else 'battle-r') + ('%d-' % (8 if trace.get('diagnosticRound')==8 else 7 if trace.get('diagnosticRound')==7 else 6))) + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        self._wait_if_paused()
        try:
            if trace.get('isAres', True):
                analyze(trace)
        except Exception as exc:
            trace['analysisIssue'] = type(exc).__name__
        self._wait_if_paused()
        ensure_dir(os.path.dirname(base))
        if trace.get('diagnosticRound') in (5,6,7,8):
            try:
                from . import battle_review
                battle_review.summarize(trace,self._wait_if_paused)
                preview.ammunition(trace)
                if trace.get('diagnosticRound') in (6,7,8):
                    from . import shot_review
                    shot_review.analyze(trace,self._wait_if_paused)
                    if trace.get('diagnosticRound') in (7,8):
                        from . import round7
                        round7.analyze(trace,self._wait_if_paused)
            except Exception as exc:
                trace['reviewIssue']=type(exc).__name__
        if trace.get('diagnosticRound') == 8:
            try:
                from . import round8
                round8.analyze(trace, self._wait_if_paused)
            except Exception as exc:
                trace['round8Issue'] = type(exc).__name__
        streams = tuple(k for k in ('mechanics','samples','pose','events','scene','sceneEvents','frameIntervalsMs','costTimeline') if k in trace)
        header = {k:v for k,v in trace.items() if k not in streams}
        with io.open(base + '.json.tmp', 'w', encoding='utf-8') as out:
            if header.pop('previewSchema',None):
                out.write('{"previewSchema": 1, ')
                out.write(to_unicode(json.dumps(header,ensure_ascii=False,allow_nan=False))[1:-1])
            else:
                out.write(to_unicode(json.dumps(header, ensure_ascii=False, allow_nan=False))[:-1])
            for key in streams:
                out.write(',"' + key + '":[')
                rows = trace.get(key, [])
                for start in range(0, len(rows), 128):
                    self._wait_if_paused()
                    if start:
                        out.write(',')
                    out.write(to_unicode(json.dumps(rows[start:start+128], allow_nan=False))[1:-1])
                out.write(']')
            out.write('}')
        os.rename(base + '.json.tmp',base + '.json')
        if trace.get('diagnosticRound') in (7,8):
            try:
                from . import battle_settlement
                battle_settlement.update(self.config.get_account_dir(aid),trace.get('arenaUniqueID'),trace)
            except Exception as exc:
                self._log('local reconciliation failed '+type(exc).__name__)
        if trace.get('diagnosticRound') in (5,6,7,8) and 'review' in trace:
            try:
                self._wait_if_paused()
                view = battle_review.dataset(trace,'res/packages',self._wait_if_paused)
                self._wait_if_paused()
                result=None
                result_path=os.path.join(os.path.dirname(base),'settlement.json')
                if trace.get('previewSchema') and os.path.isfile(result_path):
                    result=battle_settlement.load(result_path)
                atomic_write_text(os.path.join(os.path.dirname(base),'replay.html') if trace.get('previewSchema') else base+'.html',battle_review.html([view],result))
            except Exception as exc:
                self._log('local battle review failed '+type(exc).__name__)
        if trace.get('previewSchema'):
            try:
                preview.prune(folder,30 if cfg.get('expireReplay') else 0,self._wait_if_paused)
                preview.upload(self,aid,trace,base+'.json')
            except Exception as exc:
                self._log('preview local only: '+type(exc).__name__)
        if not trace.get('isAres', True):
            return
        lines = ['距离米,目标半径米,实测连发数,停火秒,循环秒,基础弹假设全穿DPM']
        for entry in trace.get('distance10m', []):
            idx = entry['cycleIndex']
            cycle = trace['cycles'][idx] if idx is not None else {}
            lines.append(','.join(to_unicode(x) if x is not None else '' for x in (
                entry['meters'], entry['radius'], cycle.get('rounds'), cycle.get('rest'),
                cycle.get('cycle'), entry.get('nominalDpm'))))
        self._wait_if_paused()
        atomic_write_text(os.path.join(os.path.dirname(base),'distances.csv') if trace.get('previewSchema') else base+'.csv', '\ufeff' + '\n'.join(lines))

    def check_maps(self, aid):
        self.map_owner = aid
        if aid:
            self._queue.put(('maps', (aid, None)))

    def enqueue_vehicle_diagnostic(self, aid, version, rows, result, meta=None):
        self._queue.put(('vehicle_diagnostic', (aid, version, rows, result, meta)))

    def _save_vehicle_diagnostic(self, aid, version, rows, result, meta=None):
        try:
            from .vehicle_diagnostic import save
            if not self.config.get_account_cfg(aid).get('localExport', True):
                result['message'] = '履迹车辆诊断已跳过，本地导出已关闭。'
                return
            result['message'] = save(self.config.get_account_dir(aid), version, rows,
                                     self._wait_if_paused, meta)
        except Exception as exc:
            result['message'] = '履迹车辆诊断写入失败：' + type(exc).__name__
            raise

    def _run(self):
        try:
            if hasattr(self.config, 'initialize'):
                self.config.initialize()
        except Exception as exc:
            self._log('config initialization failed: {0}'.format(type(exc).__name__))
        while True:
            self._wait_if_paused()
            try:
                item = self._queue.get(timeout=1.0)
            except queue_mod.Empty:
                continue
            if item is None:
                break
            self._wait_if_paused()
            kind, data = item
            try:
                if kind == 'activate_upload':
                    aid,seq=data
                    source=self.sessions.snapshot
                    if source and source[0]==aid and self.sessions.active==aid and seq==self.sessions.serial:
                        self._ensure_token_and_upload_dossier(aid,source[1].get('playerName',''),source[1],source[2])
                        self.flush_pending(aid)
                elif kind == 'session':
                    aid, seq = data
                    if self.sessions.open(aid,serial=seq):
                        self.flush_pending(aid)
                elif kind == 'maps':
                    aid, steps = data
                    cfg = self.config.get_account_cfg(aid)
                    if (self.map_owner == aid and cfg.get('cloudUpload') and
                            cfg.get('mapContribution') and cfg.get('token') and not self._stop.is_set()):
                        if steps is None and aid not in self._map_checks:
                            from .map_contribution import contribute
                            self._map_checks.add(aid)
                            steps = contribute(self, aid, os.getcwd(), {})
                        if steps is not None:
                            try:
                                next(steps)
                                self._queue.put(('maps', (aid, steps)))
                            except StopIteration:
                                pass
                elif kind == 'vehicle_diagnostic':
                    self._save_vehicle_diagnostic(*data)
                elif kind == 'aim_probe':
                    self._save_aim_probe(*data)
                elif kind == 'history':
                    self._history_step(**data)
                elif kind == 'dossier':
                    self.process_dossier(**data)
                elif kind == 'disk':
                    self._scan_cache(**data)
                elif kind == 'battle':
                    aid = data['accountId']
                    arena = to_unicode(data['summary']['arenaUniqueID'])
                    try:
                        self.process_battle(**data)
                    except Exception:
                        self._seen_arenas.discard((aid, arena))
                        raise
                    self.settlements.finish(aid, arena)
                elif kind == 'regen_md':
                    self.regenerate_agents_md(**data)
                elif kind == 'import_replays':
                    # 每批让出导出队列，避免大量历史录像阻塞实时战绩。
                    audit = data.get('audit') or self._replay_batches(**data)
                    if not self._stop.is_set() and next(audit, False):
                        self._queue.put(('import_replays', {'audit': audit}))
                elif kind == 'manual_sync':
                    self.manual_sync_check(**data)
                elif kind == 'sync_privacy':
                    self.sync_privacy(**data)
            except Exception as exc:
                self._log('worker error ({0}): {1}'.format(kind, exc))

    # ---------------------------------------------------------------- 本地导出

    def _append_jsonl(self, path, obj):
        p = to_unicode(path)
        ensure_dir(os.path.dirname(p))
        line = json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + '\n'
        with io.open(p, 'a', encoding='utf-8') as f:
            f.write(line)

    def _read_recent_jsonl(self, account_id, limit=20):
        acct_dir = self.config.get_account_dir(account_id)
        if not os.path.isdir(acct_dir):
            return []
        candidates = []
        battles_dir = os.path.join(acct_dir, 'battles')
        if os.path.isdir(battles_dir):
            for f in os.listdir(battles_dir):
                if f.endswith('.jsonl'):
                    candidates.append((f, os.path.join(battles_dir, f)))
        # 兼容旧版根目录下的 battles_YYYY-MM.jsonl
        for f in os.listdir(acct_dir):
            if f.startswith('battles_') and f.endswith('.jsonl'):
                candidates.append((f[len('battles_'):], os.path.join(acct_dir, f)))
        candidates.sort(key=lambda x: x[0], reverse=True)
        out = []
        for _name, fpath in candidates:
            try:
                with io.open(fpath, 'r', encoding='utf-8') as f:
                    lines = [ln.strip() for ln in f if ln.strip()]
                for ln in reversed(lines):
                    out.append(json.loads(ln))
                    if len(out) >= limit:
                        return out
            except Exception:
                continue
        return out

    def enqueue_cache_scan(self, aid, name):
        self._queue.put(('disk', dict(aid=aid, name=name)))

    def _scan_cache(self, aid, name):
        import base64
        if self.config.get_account_cfg(aid).get('localExport',True):
            from . import battle_settlement, preview
            folder=self.config.get_account_dir(aid)
            battle_settlement.retry(folder,self._wait_if_paused)
            if self.config.get_account_cfg(aid).get('expireReplay'):
                preview.prune(folder,30,self._wait_if_paused)
        appdata = os.environ.get('APPDATA')
        if not appdata or not name:
            return
        root = os.path.join(to_unicode(appdata), 'Wargaming.net', 'WorldOfTanks', 'battle_results')
        existing = self._existing_arenas(aid)
        # 若客户端在写完完整结算后退出，可从本账号的本机副本续传。
        for arena in self.settlements.pending(aid):
            if not arena_key(arena) or arena not in existing:
                continue
            try:
                path = os.path.join(self.config.get_account_dir(aid), 'raw', arena + '.json')
                with io.open(path, encoding='utf-8') as f:
                    raw = json.load(f)
                owner = (raw.get('personal') or {}).get('avatar', {}).get('accountDBID')
                if to_unicode(owner) != aid or arena_key(raw.get('arenaUniqueID')) != arena:
                    continue
                summary = extract_battle_summary(raw, aid, source='battle_results_disk')
                if summary and summary.get('battleTime'):
                    self.enqueue_battle(aid, name, summary, raw)
            except (IOError, ValueError, AttributeError):
                continue
        for folder, _, files in os.walk(root):
            for filename in files:
                if not filename.endswith('.dat'):
                    continue
                arena = arena_key(filename[:-4])
                if not arena or arena in existing or (aid, arena) in self._seen_arenas:
                    continue
                day = (int(arena) & 0xffffffff) // 86400
                key = base64.b32encode(('{0};{1}'.format(name, day)).encode('utf-8')).decode('ascii')
                if os.path.basename(folder).rstrip('=') == key.rstrip('='):
                    self.settlements.track(aid, arena)

    def _existing_arenas(self, account_id, times=None):
        existing = set()
        acct_dir = self.config.get_account_dir(account_id)
        if not os.path.isdir(acct_dir):
            return existing
        raw_dir = os.path.join(acct_dir, 'raw')
        if os.path.isdir(raw_dir):
            for fname in os.listdir(raw_dir):
                if fname.endswith('.json'):
                    existing.add(to_unicode(fname[:-5]))
        jsonl_paths = []
        battles_dir = os.path.join(acct_dir, 'battles')
        if os.path.isdir(battles_dir):
            for fname in os.listdir(battles_dir):
                if fname.endswith('.jsonl'):
                    jsonl_paths.append(os.path.join(battles_dir, fname))
        for fname in os.listdir(acct_dir):
            if fname.startswith('battles_') and fname.endswith('.jsonl'):
                jsonl_paths.append(os.path.join(acct_dir, fname))
        for jpath in jsonl_paths:
            try:
                with io.open(jpath, 'r', encoding='utf-8') as f:
                    for ln in f:
                        ln = ln.strip()
                        if not ln:
                            continue
                        rec = json.loads(ln)
                        if times is not None and rec.get('battleTime'):
                            times.add(int(rec['battleTime']))
                        aid = rec.get('arenaUniqueID')
                        if aid is not None:
                            existing.add(to_unicode(aid))
            except Exception:
                continue
        return existing

    def import_replays(self, accountId, playerName, replaysDir, gameVersion='', onDone=None):
        for _ in self._replay_batches(accountId, playerName, replaysDir, gameVersion, onDone):
            pass
        return self.replay_audits.get(accountId, {}).get('imported', 0)

    def _replay_batches(self, accountId, playerName, replaysDir, gameVersion='', onDone=None):
        if not os.path.isdir(replaysDir):
            return
        times, incomplete = set(), {}
        existing = self._existing_arenas(accountId, times)
        self.replay_audits[accountId] = {'running': True}
        local = self.config.get_account_cfg(accountId).get('localExport', True)
        acct_dir = self.config.get_account_dir(accountId)
        imported = 0
        files = sorted([f for f in os.listdir(replaysDir) if f.endswith('.wotreplay') and f != 'temp.wotreplay'])
        for index, fname in enumerate(reversed(files)):
            if index and index % 32 == 0:
                yield True
            self._wait_if_paused()
            if self._stop.is_set():
                break
            full_path = os.path.join(replaysDir, fname)
            try:
                meta, results = parse_wotreplay_results(full_path)
                owner = to_unicode((meta or {}).get('playerID') or '')
                if owner and owner != accountId:
                    continue
                if not results:
                    if owner == accountId and meta.get('dateTime'):
                        # 录像时间为国服本地时间，只用于对账，绝不生成伪造的战绩。
                        date, clock = meta['dateTime'].split()
                        day, month, year = map(int, date.split('.'))
                        dt = datetime(year, month, day, *map(int, clock.split(':')))
                        stamp = int((dt - datetime(1970, 1, 1, 8)).total_seconds())
                        if stamp >= time.time() - 30 * 86400:
                            incomplete[stamp] = to_unicode(meta.get('mapDisplayName') or '')
                    continue
                arena_id = arena_key(results.get('arenaUniqueID'))
                if not arena_id or (accountId, arena_id) in self._seen_arenas:
                    continue
                if arena_id in existing and arena_id not in self.settlements.pending(accountId):
                    continue
                # 校验录像是否属于当前账号，防止同机多账号串号
                avatar_info = (results.get('personal') or {}).get('avatar') or {}
                dbid = avatar_info.get('accountDBID')
                if to_unicode(dbid or owner) != accountId:
                    continue
                summary = extract_battle_summary(
                    results, accountId,
                    region=self.config.data.get('region', 'CN'),
                    game_version=gameVersion,
                    source='replay',
                )
                if not summary:
                    continue
                if arena_id in self.settlements.pending(accountId):
                    # 已登记的实战走正常导出、上报及失败重试流程。历史录像仍仅本地导入。
                    if self.enqueue_battle(accountId, playerName, summary, results, gameVersion):
                        existing.add(arena_id)
                        imported += 1
                    continue
                if not local:
                    continue
                month = _month_from_battle_time(summary.get('battleTime'))
                self._append_jsonl(os.path.join(acct_dir, 'battles', '{0}.jsonl'.format(month)), summary)
                atomic_write_text(
                    os.path.join(acct_dir, 'raw', '{0}.json'.format(arena_id)),
                    json.dumps(sanitize_value(results), ensure_ascii=False, indent=2),
                )
                from . import battle_settlement
                battle_settlement.update(acct_dir,arena_id)
                existing.add(arena_id)
                self._seen_arenas.add((to_unicode(accountId), arena_id))
                imported += 1
            except Exception as exc:
                self._log('replay import skip {0}: {1}'.format(fname, exc))

        # 扫描过程中实时结算也可能已经落盘。
        self._existing_arenas(accountId, times)
        recorded = sorted(times, reverse=True)
        pos = 0
        gaps = []
        for stamp in sorted(incomplete, reverse=True):
            while pos < len(recorded) and recorded[pos] > stamp + 90:
                pos += 1
            if pos >= len(recorded) or recorded[pos] < stamp - 90:
                gaps.append(cn_time(stamp).strftime('%m-%d %H:%M') + ' ' + incomplete[stamp])
        self.replay_audits[accountId] = dict(imported=imported, gaps=gaps)
        if imported > 0:
            self._recent_battles.pop(accountId, None)
            self.regenerate_agents_md(accountId, playerName)
        self._log('replay import finished for {0}: imported={1}, total_known={2}'.format(accountId, imported, len(existing)))
        if onDone:
            try:
                onDone(imported)
            except Exception:
                pass
        return

    def regenerate_agents_md(self, account_id, player_name):
        cfg = self.config.get_account_cfg(account_id)
        acct_dir = ensure_dir(self.config.get_account_dir(account_id))
        dossier = self._last_dossier.get(account_id) or {}
        dossier_full = self._last_dossier_full.get(account_id) or {}
        if not dossier_full:
            full_path = os.path.join(acct_dir, 'dossier_full.json')
            if os.path.isfile(full_path):
                try:
                    with io.open(full_path, 'r', encoding='utf-8') as f:
                        dossier_full = (json.load(f) or {}).get('payload') or {}
                except Exception:
                    pass
        recent = self._recent_battles.get(account_id) or self._read_recent_jsonl(account_id, 20)
        md = render_agents_md(
            account_id=account_id,
            player_name=player_name,
            dossier_payload=dossier,
            dossier_full=dossier_full,
            recent_battles=recent,
            anonymize=bool(cfg.get('anonymizeMarkdown', True)),
            region=self.config.data.get('region', 'CN'),
        )
        atomic_write_text(os.path.join(acct_dir, 'AGENTS.md'), md)

    def process_dossier(self, accountId, playerName, payload, gameVersion='', fullPayload=None,
                        local_refresh=False, captured_at=None, login_serial=None):
        if self.sessions and login_serial is not None and login_serial!=self.sessions.serial:
            local_refresh=True
        cfg = self.config.get_account_cfg(accountId)
        envelope = {
            'schemaVersion': '1.0',
            'eventType': 'dossier_snapshot',
            'capturedAt': captured_at or datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
            'region': self.config.data.get('region', 'CN'),
            'gameVersion': gameVersion,
            'pluginVersion': __version__,
            'accountId': accountId,
            'playerName': playerName,
            'uniqueId': str(int(time.time())),
            'payload': payload,
        }
        self._last_dossier[accountId] = payload
        if fullPayload is not None:
            self._last_dossier_full[accountId] = fullPayload

        if self.sessions and not local_refresh and fullPayload is not None:
            self.sessions.capture(accountId,envelope,dict(envelope,eventType='dossier_full',payload=fullPayload))

        if cfg.get('localExport', True):
            acct_dir = ensure_dir(self.config.get_account_dir(accountId))
            atomic_write_text(
                os.path.join(acct_dir, 'dossier_latest.json'),
                json.dumps(envelope, ensure_ascii=False, indent=2),
            )
            if fullPayload is not None:
                full_env = dict(envelope)
                full_env['eventType'] = 'dossier_full'
                full_env['payload'] = fullPayload
                atomic_write_text(
                    os.path.join(acct_dir, 'dossier_full.json'),
                    json.dumps(full_env, ensure_ascii=False, indent=2),
                )
            if not local_refresh:
                self.regenerate_agents_md(accountId, playerName)

        if not local_refresh and cfg.get('cloudUpload', False):
            full_env = None
            if fullPayload is not None:
                full_env = dict(envelope)
                full_env['eventType'] = 'dossier_full'
                full_env['payload'] = fullPayload
            self._ensure_token_and_upload_dossier(accountId, playerName, envelope, full_env=full_env)
            self.flush_pending(accountId)

    def process_battle(self, accountId, playerName, summary, raw=None, gameVersion=''):
        cfg = self.config.get_account_cfg(accountId)
        month = _month_from_battle_time(summary.get('battleTime'))
        arena = to_unicode(summary.get('arenaUniqueID'))

        buf = self._recent_battles.setdefault(accountId, [])
        buf.insert(0, summary)
        del buf[20:]

        if cfg.get('localExport', True):
            acct_dir = ensure_dir(self.config.get_account_dir(accountId))
            monthly = os.path.join(acct_dir, 'battles', '{0}.jsonl'.format(month))
            # 重启或断电可能发生在写流水和收到服务器回执之间。
            recorded = False
            if os.path.isfile(monthly):
                with io.open(monthly, encoding='utf-8') as rows:
                    for line in rows:
                        if arena in line:
                            try:
                                if to_unicode(json.loads(line).get('arenaUniqueID')) == arena:
                                    recorded = True
                                    break
                            except ValueError:
                                continue
            if not recorded:
                self._append_jsonl(monthly, summary)
            if raw is not None:
                raw_path = os.path.join(acct_dir, 'raw', '{0}.json'.format(arena))
                atomic_write_text(raw_path, json.dumps(raw, ensure_ascii=False, indent=2))
                try:
                    from . import battle_settlement
                    battle_settlement.update(acct_dir,arena)
                except Exception as exc:
                    self._log('late reconciliation failed '+type(exc).__name__)
            self.regenerate_agents_md(accountId, playerName)

        if cfg.get('cloudUpload', False):
            payload = {'summary': summary}
            if raw is not None:
                payload['raw'] = raw
            receipt = {}
            with self._pending_lock:
                ok = self._upload_signed(accountId, '/v1/battle', payload, receipt)
                if not ok and self.config.get_account_cfg(accountId).get('cloudUpload'):
                    try:
                        self._enqueue_pending(accountId, payload)
                        receipt['message'] += '，已加入待补传队列'
                    except Exception:
                        receipt['message'] += '，写入待补传队列失败'
                        self._record_battle(accountId, arena, False, receipt['message'])
                        raise
                self._record_battle(accountId, arena, ok, receipt['message'])
            if ok:
                self.flush_pending(accountId)

    def _record_battle(self, account_id, arena, ok, message):
        result = dict(arena=arena, ok=ok, message=message, at=sync_label(time.time()))
        self.battle_notices.append((account_id, result))
        self._log('battle arena={0} {1}'.format(arena, message))
        self.config.update_account_cfg(account_id, lastBattleUpload=result)

    # ---------------------------------------------------------------- 云端上报与重试

    def get_pending_count(self, account_id):
        path = self._pending_path(account_id)
        if not os.path.isfile(path):
            return 0
        try:
            with io.open(path, 'r', encoding='utf-8') as f:
                return sum(1 for ln in f if ln.strip())
        except Exception:
            return 0

    def get_sync_status(self, account_id):
        cfg = self.config.get_account_cfg(account_id)
        return {
            'localExport': bool(cfg.get('localExport', True)),
            'tacticalReplay': bool(cfg.get('tacticalReplay', False)),
            'shareDiagnostics': bool(cfg.get('shareDiagnostics', False)),
            'expireReplay': bool(cfg.get('expireReplay', False)),
            'vehicleDiagnostics': bool(cfg.get('vehicleDiagnostics', False)),
            'mapContribution': bool(cfg.get('mapContribution', False)),
            'cloudUpload': bool(cfg.get('cloudUpload', False)),
            'anonymizeMarkdown': bool(cfg.get('anonymizeMarkdown', True)),
            'visibility': to_unicode(cfg.get('visibility', 'private')),
            'hasToken': bool(cfg.get('token')),
            'sessionMode': self.sessions.current(account_id).get('mode') if self.sessions else None,
            'sessionUntil': self.sessions.current(account_id).get('expiresAt') if self.sessions else None,
            'grantId': self.sessions.current(account_id).get('grantId') if self.sessions else None,
            'sessionMessage': self.sessions.message if self.sessions else '',
            'boundToEmail': bool(cfg.get('boundToEmail', False)),
            'boundEmail': to_unicode(cfg.get('boundEmail') or ''),
            'lastSyncAt': sync_label(cfg.get('lastSyncAt')),
            'lastBattleUpload': cfg.get('lastBattleUpload') or {},
            'pendingCount': self.get_pending_count(account_id),
            'pendingResults': sorted(self.settlements.pending(account_id)),
            'resultQueueError': account_id in self.settlements.errors,
            'replayAudit': self.replay_audits.get(account_id),
            'history': self._history_state.get(account_id, {}),
        }

    def _mark_synced(self, account_id):
        ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')
        self.config.update_account_cfg(account_id, lastSyncAt=ts)
        return sync_label(ts)

    def sync_privacy(self, accountId, visibility, onDone=None):
        ok = False
        msg = '已保存本地隐私设置：{0}'.format(visibility)
        cfg = self.config.get_account_cfg(accountId)
        if cfg.get('cloudUpload', False) and cfg.get('token'):
            ok = self._upload_signed(accountId, '/v1/privacy', {'visibility': visibility})
            msg = '云端隐私已更新为：{0}'.format(visibility) if ok else '本地已改为 {0}，但云端同步失败（请稍后检查上报）'.format(visibility)
        if onDone:
            try:
                onDone(ok, msg)
            except Exception:
                pass
        return ok

    def enqueue_history(self, aid, full, visibility):
        with self._history_lock:
            if self._history_state.get(aid, {}).get('running'):
                return False
            self._history_state[aid] = {'running': True, 'message': '正在核对本地历史战绩'}
            self._queue.put(('history', dict(aid=aid, full=full, visibility=visibility)))
        return True

    def _history_step(self, aid, full, visibility, batches=None, count=0):
        # 每次处理一批再回到队尾，避免阻塞后续登录、实时结算。
        try:
            cfg = self.config.get_account_cfg(aid)
            if (not cfg.get('cloudUpload') or not cfg.get('token') or
                    cfg.get('visibility') != visibility or self._stop.is_set()):
                raise ValueError('账号设置已变更')
            root = self.config.get_account_dir(aid)
            path = os.path.join(root, 'history-full-v1.log' if full else 'history-summary-v1.log')
            if batches is None:
                confirmed = set()
                logs = [path] if full else [path, os.path.join(root, 'history-full-v1.log')]
                for log in logs:
                    if os.path.isfile(log):
                        with io.open(log, encoding='ascii') as f:
                            confirmed.update(f.read().splitlines())
                batches = history_batches(root, aid, full, confirmed)
            batch = next(batches, None)
            if not batch:
                self._history_state[aid] = {'running': False, 'message':
                    '补传完成，本次确认 {0} 场。归档后请在网站选择「全部历史」。'.format(count)}
                return
            raw = import_body(batch)
            endpoint = '/v1/import'
            headers = sign_plugin_headers(aid, cfg['token'], 'POST', endpoint, raw)
            headers['Content-Type'] = 'application/json'
            status, text = self.http_post(self.config.data['ingestUrl'].rstrip('/') + endpoint,
                                          raw, headers, max(60, self.config.data.get('timeoutSeconds', 10)))
            if status == 401 and 'TOKEN_REVOKED' in text:
                self.config.update_account_cfg(aid, cloudUpload=False, token='')
            if status != 200:
                raise ValueError('HTTP {0}'.format(status))
            check_import(batch, json.loads(text))
            with io.open(path, 'a', encoding='ascii') as f:
                for arena, _ in batch:
                    f.write(arena + '\n')
            count += len(batch)
            self._history_state[aid] = {'running': True, 'message': '已确认 {0} 场，正在补传…'.format(count)}
            self._queue.put(('history', dict(aid=aid, full=full, visibility=visibility, batches=batches, count=count)))
        except Exception as exc:
            self._log('history import stopped: {0}'.format(type(exc).__name__))
            self._history_state[aid] = {'running': False, 'message':
                '补传中断，已确认 {0} 场。请检查上报设置、网络和对应结算文件后重试。'.format(count)}

    def manual_sync_check(self, accountId, playerName, onDone=None):
        """手动检查云端上报状态：补传 pending 队列 + 同步 dossier。"""
        cfg = self.config.get_account_cfg(accountId)
        if not cfg.get('cloudUpload', False):
            msg = '当前「云端上报」已关闭（仅本地模式）。如需上传，请在插件设置中开启。'
            if onDone:
                onDone(False, msg)
            return False

        dossier_latest = None
        dossier_full = None
        source = self.sessions.snapshot if self.sessions else None
        if source and source[0] == accountId == self.sessions.active:
            # 与本次自动核对共用同一对车库档案，避免读取旧导出或混用两次快照。
            _, dossier_latest, dossier_full = source
        else:
            acct_dir = self.config.get_account_dir(accountId)
            latest_path = os.path.join(acct_dir, 'dossier_latest.json')
            full_path = os.path.join(acct_dir, 'dossier_full.json')
            if os.path.isfile(latest_path):
                try:
                    with io.open(latest_path, 'r', encoding='utf-8') as f:
                        dossier_latest = json.load(f)
                except Exception:
                    pass
            if os.path.isfile(full_path):
                try:
                    with io.open(full_path, 'r', encoding='utf-8') as f:
                        dossier_full = json.load(f)
                except Exception:
                    pass

        flushed = 0
        dossier_ok = False
        issues = []
        if dossier_latest:
            if not cfg.get('token'):
                dossier_ok = self._ensure_token_and_upload_dossier(accountId, playerName, dossier_latest, full_env=dossier_full, issues=issues)
            else:
                payload = {'dossier': dossier_latest}
                if dossier_full:
                    payload['full'] = dossier_full
                dossier_ok = self._upload_signed(accountId, '/v1/dossier', payload)
        flushed = self.flush_pending(accountId)
        pending_left = self.get_pending_count(accountId)
        ok = dossier_ok and pending_left == 0
        if dossier_ok or flushed > 0:
            ts = self._mark_synced(accountId)
            msg = '检查完成：dossier={0}，补传={1} 场，待传={2} 场（最近同步：{3}）'.format(
                '成功' if dossier_ok else '跳过/失败', flushed, pending_left, ts,
            )
        else:
            if not dossier_latest:
                msg = '未找到可用的本机档案，请开启本地导出并回到车库后重试。'
            elif issues:
                msg = issues[0]
            else:
                msg = '档案上报失败，请检查网络和云端凭证（待传：{0} 场）'.format(pending_left)
        self._log(msg)
        if onDone:
            try:
                onDone(ok, msg)
            except Exception:
                pass
        return ok

    def _default_http_post(self, url, body_bytes, headers, timeout):
        # 优先使用 curl.exe（Windows 10/11 原生内置），彻底规避 WoT 内嵌 urllib2 在线程中的 weakref/TLS 兼容问题
        if os.name == 'nt':
            try:
                import subprocess
                import tempfile
                fd, tmp_path = tempfile.mkstemp(prefix='bkws_req_', suffix='.json')
                try:
                    os.write(fd, body_bytes if body_bytes is not None else b'')
                finally:
                    os.close(fd)
                try:
                    cmd = [
                        os.path.join(os.environ.get('SystemRoot', 'C:/Windows'), 'System32', 'curl.exe').encode('mbcs'), b'-q', b'-sS', b'-m', str(int(timeout)).encode('ascii'),
                        b'-X', b'POST',
                        b'-w', b'\n__BKWS_STATUS__:%{http_code}',
                        b'--data-binary', (b'@' + tmp_path.encode('mbcs') if PY2 and isinstance(tmp_path, unicode) else (b'@' + tmp_path.encode('utf-8'))),  # noqa: F821
                    ]
                    # 通过匿名管道传递授权头，避免凭证出现在进程参数中。
                    cmd.extend([b'-H',b'@-'])
                    lines=[]
                    for k, v in (headers or {}).items():
                        hdr_line = '{0}: {1}'.format(to_unicode(k), to_unicode(v)).encode('utf-8')
                        if b'\r' in hdr_line or b'\n' in hdr_line:
                            raise ValueError('invalid header')
                        lines.append(hdr_line)
                    cmd.append(to_unicode(url).encode('utf-8'))
                    # 隐藏 curl.exe 控制台 / Windows Terminal 弹窗
                    creationflags = 0x08000000  # CREATE_NO_WINDOW
                    startupinfo = None
                    try:
                        startupinfo = subprocess.STARTUPINFO()
                        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                        startupinfo.wShowWindow = 0  # SW_HIDE
                    except Exception:
                        pass
                    proc = subprocess.Popen(
                        cmd,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        creationflags=creationflags,
                        startupinfo=startupinfo,
                    )
                    out, err = proc.communicate(b'\n'.join(lines)+b'\n')
                    if proc.returncode == 0 and b'__BKWS_STATUS__:' in out:
                        body_part, status_part = out.rsplit(b'__BKWS_STATUS__:', 1)
                        code = int(status_part.strip())
                        return code, body_part.decode('utf-8', 'replace')
                    self._log('curl.exe failed rc={0}: {1}'.format(proc.returncode, err.decode('utf-8', 'replace')[:200]))
                finally:
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass
            except Exception as exc:
                self._log('curl.exe fallback to urllib2: {0}'.format(exc))
        req = url_req.Request(url, data=body_bytes, headers=headers)
        req.get_method = lambda: 'POST'
        try:
            resp = url_req.urlopen(req, timeout=timeout)
            return resp.getcode(), resp.read().decode('utf-8', 'replace')
        except HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    def _ensure_token_and_upload_dossier(self, account_id, player_name, envelope, full_env=None, issues=None):
        cfg = self.config.get_account_cfg(account_id)
        if self.sessions and not cfg.get('token'):
            saved=self.config.saved_account_cfg(account_id)
            if self.sessions.active!=account_id or not saved.get('cloudUpload'):
                return False
            if self.sessions.open(account_id):
                cfg=self.config.get_account_cfg(account_id)
                if not cfg.get('token'):
                    return False
            elif not self.sessions.new_account or saved.get('pairedOnly') or saved.get('token') or saved.get('deviceCredential'):
                if issues is not None:
                    issues.append(self.sessions.message or '等待本次登录的车库档案，战绩已保留在本机。')
                return False
        if not cfg.get('token'):
            init_body = json.dumps({
                'accountId': account_id,
                'region': self.config.data.get('region', 'CN'),
                'playerName': player_name,
                'pluginVersion': __version__,
                'dossier': envelope,
            }, ensure_ascii=False).encode('utf-8')
            url = self.config.data.get('ingestUrl', '').rstrip('/') + '/v1/auth/init'
            try:
                status, text = self.http_post(url, init_body, {'Content-Type': 'application/json'}, self.config.data.get('timeoutSeconds', 10))
                if status == 409:
                    msg = '该账号已在其他设备或旧配置中开通同步，本机缺少原凭证。战绩会保存在本机待补传。请勿将原设备的配置复制到网吧电脑。'
                    if self.sessions:
                        self.config.update_account_cfg(account_id,pairedOnly=True)
                        msg = self.sessions.message = '该账号已开通上报。请回到车库，点击「立即检查上报」重新核对，无需复制原电脑配置。'
                    self._log('auth/init HTTP 409: missing local credential')
                    if issues is not None:
                        issues.append(msg)
                    return False
                if status == 200:
                    data = json.loads(text)
                    token = data.get('token')
                    if token:
                        self.config.update_account_cfg(account_id, token=token)
                        if self.sessions and not self.sessions.open(account_id):
                            return False
                        self._mark_synced(account_id)
                        if full_env is not None:
                            return self._upload_signed(account_id, '/v1/dossier', {'dossier': envelope, 'full': full_env})
                        return True
                self._log('auth/init failed HTTP {0}'.format(status))
                if issues is not None:
                    issues.append('云端凭证初始化失败（HTTP {0}）。'.format(status))
            except Exception as exc:
                self._log('auth/init failed: {0}'.format(type(exc).__name__))
            return False
        payload = {'dossier': envelope}
        if full_env is not None:
            payload['full'] = full_env
        return self._upload_signed(account_id, '/v1/dossier', payload)

    def _upload_signed(self, account_id, path, payload, receipt=None):
        if receipt is not None:
            receipt['message'] = '云端凭证未初始化'
        cfg = self.config.get_account_cfg(account_id)
        if self.sessions and not cfg.get('token') and cfg.get('cloudUpload'):
            self.sessions.open(account_id)
            cfg=self.config.get_account_cfg(account_id)
        token = cfg.get('token')
        if self.sessions and path in ('/v1/privacy','/v1/auth/unbind'):
            token=self.config.saved_account_cfg(account_id).get('token') if token else None
        if not token:
            return False
        raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = sign_plugin_headers(account_id, token, 'POST', path, raw)
        headers['Content-Type'] = 'application/json'
        url = self.config.data.get('ingestUrl', '').rstrip('/') + path
        try:
            status, text = self.http_post(url, raw, headers, self.config.data.get('timeoutSeconds', 10))
            if status == 200:
                if path == '/v1/battle':
                    response = json.loads(text)
                    if (response.get('ok') is not True or
                            to_unicode(response.get('arenaUniqueID')) != to_unicode(payload['summary']['arenaUniqueID'])):
                        raise ValueError('invalid battle receipt')
                    if receipt is not None:
                        receipt['message'] = '服务器已接收（重复战斗）' if response.get('duplicated') else '服务器已接收'
                        if response.get('rawStored'):
                            receipt['message'] += '，完整结算已保存'
                elif path == '/v1/import':
                    check_import(payload['items'], json.loads(text))
                self._mark_synced(account_id)
                return True
            if self.sessions and status==401 and 'SESSION_INVALID' in text:
                with self.sessions.lock:
                    if self.sessions.current(account_id).get('token')==token:
                        self.sessions.session=None
                        self.sessions.retry_at=float('inf')
                        self.sessions.message='会话已撤销，请重新登录游戏或使用备用授权。'
            if receipt is not None:
                receipt['message'] = '服务器返回 HTTP {0}'.format(status)
            if status == 401 and 'TOKEN_REVOKED' in text:
                # 玩家在网页端撤回同意并删除了云端数据 -> 本机自动切回仅本地模式
                self.config.update_account_cfg(account_id, cloudUpload=False, token='')
                self._log('token revoked for {0}, switched to local-only mode'.format(account_id))
                if receipt is not None:
                    receipt['message'] = '凭证已撤销，已切换为仅本地模式'
                return False
            self._log('upload {0} failed HTTP {1}'.format(path, status))
            return False
        except Exception as exc:
            if receipt is not None:
                receipt['message'] = '未收到有效的服务器回执'
            self._log('upload {0} error: {1}'.format(path, type(exc).__name__))
            return False

    def _pending_path(self, account_id):
        return os.path.join(self.config.get_account_dir(account_id), 'pending_upload.jsonl')

    def _enqueue_pending(self, account_id, payload):
        self._append_jsonl(self._pending_path(account_id), payload)

    def flush_pending(self, account_id, max_items=50):
        with self._pending_lock:
            if not self.config.get_account_cfg(account_id).get('cloudUpload'):
                return 0
            return self._flush_pending_locked(account_id, max_items)

    def _flush_pending_locked(self, account_id, max_items):
        path = self._pending_path(account_id)
        if not os.path.isfile(path):
            return 0
        try:
            with io.open(path, 'r', encoding='utf-8') as f:
                lines = [ln.strip() for ln in f if ln.strip()]
        except Exception:
            return 0
        if not lines:
            return 0

        if self.sessions and self.sessions.current(account_id).get('mode')=='upload':
            # 新电脑逐条核对回执。缺结算的项目留在原队列，不阻塞后续有效对局。
            rest=[]
            sent=0
            for i,line in enumerate(lines):
                if sent>=max_items or self.is_paused() or self._stop.is_set() or not self.sessions.current(account_id):
                    rest.extend(lines[i:])
                    break
                try:
                    item=json.loads(line)
                    if not item.get('raw') or not item.get('summary'):
                        rest.append(line)
                        continue
                    receipt={}
                    if self._upload_signed(account_id,'/v1/battle',item,receipt):
                        sent+=1
                        self._record_battle(account_id,to_unicode(item['summary']['arenaUniqueID']),True,receipt['message'])
                    else:
                        rest.append(line)
                        if 'HTTP 400' not in receipt.get('message',''):
                            rest.extend(lines[i+1:])
                            break
                except (KeyError,ValueError,TypeError,AttributeError):
                    rest.append(line)
            if sent:
                atomic_write_text(path,'\n'.join(rest)+('\n' if rest else ''))
            return sent
        batch = lines[:max_items]
        rest = lines[max_items:]
        items = [json.loads(ln) for ln in batch]
        if self._upload_signed(account_id, '/v1/import', {'items': items}):
            if rest:
                atomic_write_text(path, '\n'.join(rest) + '\n')
            else:
                try:
                    os.remove(path)
                except Exception:
                    pass
            last = self.config.get_account_cfg(account_id).get('lastBattleUpload') or {}
            if not last.get('ok') and any(to_unicode(row['summary']['arenaUniqueID']) == last.get('arena') for row in items):
                self._record_battle(account_id, last['arena'], True, '补传成功，服务器已接收')
            return len(items)
        return 0

    def unbind_email_cloud(self, account_id):
        cfg = self.config.get_account_cfg(account_id)
        if not cfg.get('cloudUpload', False) or not cfg.get('token'):
            return False, '当前未开启云端上报或尚未初始化凭证'
        ok = self._upload_signed(account_id, '/v1/auth/unbind', {})
        if ok:
            self.config.update_account_cfg(account_id, boundToEmail=False, boundEmail='')
        return ok, ('已成功解绑云端邮箱账号' if ok else '解绑失败，请稍后重试')

    def enqueue_dashboard(self, account_id):
        result = queue_mod.Queue(1)
        # The hangar deduplicates clicks. Never wait behind replay imports or bulk uploads.
        def fetch():
            url = None
            try:
                if not self._stop.is_set() and not self.is_paused():
                    url = self.request_jump_ticket_url(account_id)
            except Exception as exc:
                self._log('ticket worker error: {0}'.format(type(exc).__name__))
            finally:
                result.put(url)

        worker = threading.Thread(target=fetch, name='bkws-login')
        worker.daemon = True
        try:
            worker.start()
            self._login_worker = worker
        except RuntimeError:
            self._log('ticket worker unavailable')
            result.put(None)
        return result

    def request_jump_ticket_url(self, account_id):
        """换取一次性短时跳转票据 URL（wot.ly.run/#ticket=...），绝不暴露永久 Token。"""
        cfg = self.config.get_account_cfg(account_id)
        if self.sessions and cfg.get('cloudUpload') and not cfg.get('token'):
            self.sessions.open(account_id)
            cfg=self.config.get_account_cfg(account_id)
        token = cfg.get('token')
        if self.sessions:
            # 用户主动一键登录须另用原设备凭证，上传令牌不能签发网页票据。
            token=self.config.saved_account_cfg(account_id).get('token') if token else None
        if not token or not cfg.get('cloudUpload'):
            self._log('ticket unavailable: missing credentials or upload disabled')
            return None
        path = '/v1/auth/ticket'
        raw = b''
        headers = sign_plugin_headers(account_id, token, 'POST', path, raw)
        url = self.config.data.get('ingestUrl', '').rstrip('/') + path
        started = time.time()
        try:
            timeout = max(1, int(self.config.data.get('timeoutSeconds', 10)))
            status, text = self.http_post(url, raw, headers, timeout)
            self._log('ticket HTTP {0} in {1} ms'.format(status, int((time.time() - started) * 1000)))
            if status == 200:
                ticket = json.loads(text).get('ticket')
                if ticket and re.match(r'^wtk_[A-Za-z0-9_-]{32}\Z', ticket):
                    return 'https://wot.ly.run/#ticket=' + ticket
            elif status == 401 and 'TOKEN_REVOKED' in text:
                self.config.update_account_cfg(account_id, cloudUpload=False, token='')
        except Exception as exc:
            self._log('ticket error: {0}'.format(type(exc).__name__))
        return None
