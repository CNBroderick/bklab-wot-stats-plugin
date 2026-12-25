# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import io
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
sys.path[:0] = [SRC, os.path.join(SRC, 'gui', 'mods')]
import mod_bklab_wot_stats as mod
from bklab_wot_stats.config import PluginConfig
from bklab_wot_stats.exporter import StatsExporter
from bklab_wot_stats.cn_time import cn_time
from bklab_wot_stats.replay_parser import REPLAY_MAGIC


class Stub(object):
    pass


class TestSettlements(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = PluginConfig(os.path.join(self.tmp, 'cfg.json'))
        self.cfg.data['exportRoot'] = self.tmp
        self.cfg.save()
        self.logs, self.requests, self.callbacks = [], [], []
        self.player = Stub()
        self.player.databaseID = 1
        self.player.name = 'demo'
        self.player.battleResultsCache = Stub()
        self.player.battleResultsCache.get = lambda arena, callback: self.requests.append((str(arena), callback))
        game = Stub()
        game.player = lambda: self.player
        game.callback = lambda seconds, fn: self.callbacks.append(fn)
        self.original = vars(mod).copy()
        self.state = dict(BigWorld=game, IN_GAME=True, _config=self.cfg, _exporter=None,
                          _in_hangar=True, _last_identity=('1', 'demo'), _pending_battle_results=[],
                          _battle_generation=0, _cache_cls=None, _orig_cache_get=None,
                          _log=self.logs.append, _game_version=lambda: 'test',
                          _install_live_battle_cache_hook=lambda: None, _hangar_since=0)
        vars(mod).update(self.state)
        self.start()

    def start(self):
        self.worker = StatsExporter(self.cfg, logger=self.logs.append,
                                    http_post=lambda *args: (503, 'offline'))
        mod._exporter = self.worker
        self.worker.start()
        self.queue = self.worker.settlements

    def tearDown(self):
        self.worker.stop()
        for key in self.state:
            if key in self.original:
                setattr(mod, key, self.original[key])
            else:
                delattr(mod, key)
        shutil.rmtree(self.tmp)
        self.assertFalse([x for x in self.logs if 'worker error' in x or 'queue error' in x], self.logs)

    def battle(self, arena):
        self.player.databaseID = None
        self.player.arenaUniqueID = int(arena)
        mod._on_avatar_become_player()
        self.queue.jobs.join()
        self.assertIn(arena, self.queue.pending('1'))

    def hangar(self):
        self.player.databaseID = 1
        mod._on_account_show_gui(None)
        self.queue.jobs.join()

    def result(self, arena):
        return dict(arenaUniqueID=int(arena), battleTime=1700000000,
                    personal={'avatar': dict(accountDBID=1)})

    def test_early_exit_restart_and_retry(self):
        first, second = '9999999999999999999', '101'
        self.battle(first)
        self.hangar()
        mod._poll_results(self.worker)
        self.requests.pop()[1](-1, None)
        self.battle(second)
        self.worker.stop()
        self.start()
        self.hangar()
        self.assertEqual(set(self.queue.pending('1')), set([first, second]))
        self.assertFalse(self.queue.pending('2'))
        for i in range(2):
            mod._poll_results(self.worker)
            arena, callback = self.requests.pop()
            callback(0, self.result(arena))
            callback(0, self.result(arena))
        mod._flush_pending_battles('test')
        self.worker.stop()
        self.assertFalse(self.queue.pending('1'))
        with io.open(os.path.join(self.tmp, '1', 'battles', '2023-11.jsonl'), encoding='utf-8') as f:
            rows = [json.loads(line)['arenaUniqueID'] for line in f]
        self.assertEqual(sorted(rows), sorted([first, second]))
        self.start()
        self.queue.track('1', first)
        self.queue.jobs.join()
        self.assertFalse(self.queue.pending('1'))

    def test_wrong_account_and_late_callback(self):
        self.battle('20')
        self.hangar()
        mod._poll_results(self.worker)
        self.player.databaseID = 2
        self.requests.pop()[1](0, self.result('20'))
        self.assertFalse(mod._pending_battle_results)
        self.assertIn('20', self.queue.pending('1'))
        self.assertFalse(self.queue.pending('2'))

    def test_duplicate_after_interrupted_write(self):
        self.battle('41')
        self.hangar()
        summary = dict(arenaUniqueID='41', battleTime=1700000000)
        self.worker.process_battle('1', 'demo', summary, self.result('41'))
        self.worker.stop()
        self.start()
        self.hangar()
        self.worker.enqueue_battle('1', 'demo', summary, self.result('41'))
        self.worker.stop()
        with io.open(os.path.join(self.tmp, '1', 'battles', '2023-11.jsonl'), encoding='utf-8') as f:
            self.assertEqual(len(f.readlines()), 1)
        self.assertFalse(self.queue.pending('1'))

    def test_notification_during_battle_and_missing_result(self):
        self.battle('21')
        mod._track_notification('22')
        self.queue.jobs.join()
        mod._poll_results(self.worker)
        self.assertFalse(self.requests)
        self.hangar()
        mod._poll_results(self.worker)
        arena, cb = self.requests.pop()
        cb(0, dict(arenaUniqueID=arena))
        self.assertFalse(mod._pending_battle_results)
        self.assertEqual(set(self.queue.pending('1')), set(['21', '22']))

    def test_busy_timeout_and_backoff(self):
        self.queue.track('1', '31')
        self.queue.jobs.join()
        now = time.time()
        first = self.queue.next_request('1', set(), now)
        self.assertIsNone(self.queue.next_request('1', set(), now + 6))
        second = self.queue.next_request('1', set(), now + 16)
        self.queue.release(first)
        self.assertIs(self.queue.busy, second)
        self.queue.release(second)
        self.assertIsNone(self.queue.next_request('1', set(), now + 17))
        self.assertTrue(self.queue.next_request('1', set(), now + 27))

    def test_replay_recovery_and_unmatched_header(self):
        self.cfg.update_account_cfg('1', cloudUpload=True, token='fixture')
        self.battle('101')
        self.hangar()
        for key, owner, full in [('101', 1, True), ('102', 1, False), ('103', 2, True)]:
            blocks = [dict(playerID=owner, dateTime=cn_time().strftime('%d.%m.%Y %H:%M:%S'), mapDisplayName='地图')]
            if full:
                blocks.append([self.result(key)])
            with open(os.path.join(self.tmp, key + '.wotreplay'), 'wb') as f:
                f.write(REPLAY_MAGIC + struct.pack('<I', len(blocks)))
                for block in blocks:
                    data = json.dumps(block).encode('utf8')
                    f.write(struct.pack('<I', len(data)) + data)
        self.worker.import_replays('1', 'demo', self.tmp)
        self.worker.stop()
        status = self.worker.get_sync_status('1')
        self.assertEqual(status['pendingResults'], [])
        self.assertEqual(status['pendingCount'], 1)
        self.assertEqual(len(status['replayAudit']['gaps']), 1)
        self.assertEqual(os.listdir(os.path.join(self.tmp, '1', 'raw')), ['101.json'])
