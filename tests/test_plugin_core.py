# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from bklab_wot_stats.config import PluginConfig
from bklab_wot_stats.exporter import StatsExporter, _month_from_battle_time
from bklab_wot_stats.cn_time import sync_label
from bklab_wot_stats.sanitize import extract_battle_summary, sanitize_value
from bklab_wot_stats.signer import build_canonical_string, sign_plugin_headers


class TestPluginCore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='bkws_test_')
        self.cfg_path = os.path.join(self.tmp, 'config.json')
        self.cfg = PluginConfig(self.cfg_path)
        self.cfg.data['exportRoot'] = os.path.join(self.tmp, '坦克世界战绩')
        self.cfg.save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_china_timezone(self):
        expected = '2027-01-01 00:00:00 UTC+08:00'
        for value in ['2026-12-31 16:00:00 UTC', '2026-12-31T16:00:00.000Z',
                      '2027-01-01T00:00:00+08:00', '2026-12-31T11:00:00-0500',
                      1798732800, 1798732800000, expected]:
            self.assertEqual(sync_label(value), expected)
            self.assertEqual(_month_from_battle_time(value), '2027-01')
        self.assertEqual(_month_from_battle_time('2026-12-31T15:59:59Z'), '2026-12')
        self.assertEqual(sync_label(None), '从未同步')
        self.cfg.update_account_cfg('1', lastSyncAt='2026-12-31 16:00:00 UTC')
        self.assertEqual(StatsExporter(self.cfg).get_sync_status('1')['lastSyncAt'], expected)

    def test_config_survives_box_switch(self):
        self.cfg.update_account_cfg('1', token='fixture', cloudUpload=True, visibility='public')
        self.cfg.update_account_cfg('2', cloudUpload=False, visibility='private')
        stable = os.path.join(self.tmp, '用户目录', 'config.json')
        cfg = PluginConfig(stable, self.cfg_path)
        worker = StatsExporter(cfg)
        worker.start()
        worker.stop()
        self.assertEqual(cfg.get_account_cfg('1')['token'], 'fixture')
        self.assertFalse(cfg.get_account_cfg('2').get('token'))
        self.assertEqual(cfg.get_export_root(), self.cfg.get_export_root())
        cfg.update_account_cfg('1', token='', cloudUpload=False, visibility='private')
        for i in range(2):
            reloaded = PluginConfig(stable, self.cfg_path)
            reloaded.initialize()
            account = reloaded.get_account_cfg('1')
            self.assertFalse(account['cloudUpload'])
            self.assertFalse(account['token'])
            self.assertEqual(account['visibility'], 'private')
            if i == 0:
                os.rename(self.cfg_path, self.cfg_path + '.bak')

    def test_corrupt_config_does_not_restore_legacy(self):
        self.cfg.update_account_cfg('1', token='fixture', cloudUpload=True)
        stable = os.path.join(self.tmp, 'invalid.json')
        with io.open(stable, 'w', encoding='utf8') as f:
            f.write('{')
        cfg = PluginConfig(stable, self.cfg_path)
        self.assertRaises(ValueError, cfg.initialize)
        self.assertFalse(cfg.get_account_cfg('1')['cloudUpload'])
        self.assertRaises(ValueError, cfg.save)

    def test_sync_reports_existing_account(self):
        exporter = StatsExporter(self.cfg, http_post=lambda *args: (409, 'ACCOUNT_ALREADY_BOUND'))
        exporter.process_dossier('1', 'demo', {'totalBattles': 10})
        self.cfg.update_account_cfg('1', cloudUpload=True)
        messages = []
        self.assertFalse(exporter.manual_sync_check('1', 'demo', lambda ok, msg: messages.append(msg)))
        self.assertIn('缺少原凭证', messages[0])
        self.assertNotIn('网络', messages[0])
        self.assertFalse(self.cfg.get_account_cfg('1').get('token'))

    def test_post_battle_files(self):
        sys.path.insert(0, os.path.join(ROOT, 'src', 'gui', 'mods'))
        import mod_bklab_wot_stats as plugin
        logs, callbacks = [], []
        exporter = StatsExporter(self.cfg, logger=logs.append)
        current = dict(totalBattles=100, globalRating=6000, wtr=6900)
        game = type(str('Game'), (object,), {})()
        game.callback = lambda seconds, cb: callbacks.append(cb)
        state = dict(IN_GAME=True, BigWorld=game, _current_identity=lambda: ('1', 'demo'),
                     _in_hangar=True, _pending_battle_results=[], _rating_retry=set(),
                     _rating_baselines={'1': dict(current)}, _config=self.cfg, _exporter=exporter,
                     _game_version=lambda: 'test', _current_credits_balance=lambda: None,
                     _extract_dossier_summary=lambda: dict(current),
                     _extract_dossier_full=lambda: {'count': current['totalBattles']},
                     _log=lambda message: None)
        original = vars(plugin).copy()
        def queue(arena, source='live_result', owner=1):
            plugin._handle_raw_battle_results(dict(arenaUniqueID=arena, battleTime=1766220000,
                personal={'avatar': {'accountDBID': owner}}), source)
        exporter.start()
        try:
            vars(plugin).update(state)
            queue(11)
            queue(11)
            queue(99, owner=2)
            callbacks.pop(0)()
            self.assertIn('1', plugin._rating_retry)
            current.update(totalBattles=101, globalRating=6002, wtr=6900)
            while callbacks:
                callbacks.pop(0)()
            queue(11)
            queue(12)
            current.update(totalBattles=102, globalRating=6001, wtr=6904)
            plugin._current_identity = lambda: (None, None)
            plugin._flush_pending_battles()
            self.assertIn(None, plugin._rating_retry)
            plugin._current_identity = state['_current_identity']
            while callbacks:
                callbacks.pop(0)()
            queue(13, 'battle_results_disk')
            plugin._flush_pending_battles()
        finally:
            exporter.stop(5)
            for key in state:
                if key in original:
                    setattr(plugin, key, original[key])
                else:
                    delattr(plugin, key)
        self.assertFalse([m for m in logs if 'worker error' in m], logs)
        def read(path):
            with io.open(os.path.join(self.cfg.get_account_dir('1'), path), encoding='utf-8') as f:
                return f.read()
        rows = [json.loads(line) for line in read('battles/2025-12.jsonl').splitlines()]
        self.assertEqual([r['arenaUniqueID'] for r in rows], ['11', '12', '13'])
        self.assertEqual([(r['globalRatingDelta'], r['wtrDelta']) for r in rows],
                         [(2, 0), (-1, 4), (None, None)])
        self.assertEqual(rows[2]['ratingScope'], 'historical')
        for path, key in [('dossier_latest.json', 'globalRating'), ('dossier_full.json', 'getGlobalRating')]:
            dossier = json.loads(read(path))
            self.assertEqual(dossier['capturedAt'], rows[1]['ratingCapturedAt'])
            self.assertEqual((dossier['payload'][key], dossier['payload']['wtr']), (6001, 6904))

    def test_ticket_only_for_opted_in_account(self):
        calls = []
        ticket = 'wtk_' + 'a' * 32
        def post(url, body, headers, timeout):
            calls.append((url, body, headers['X-Bkws-Account']))
            return 200, json.dumps({'ticket': ticket, 'url': 'https://example.invalid/'})
        exporter = StatsExporter(self.cfg, http_post=post)
        self.cfg.update_account_cfg('1', token='fixture', cloudUpload=False)
        self.assertIsNone(exporter.request_jump_ticket_url('1'))
        self.assertFalse(calls)
        self.cfg.update_account_cfg('1', cloudUpload=True)
        self.assertEqual(exporter.request_jump_ticket_url('1'), 'https://wot.ly.run/#ticket=' + ticket)
        self.assertEqual(calls, [('https://wot-ingest.ly.run/v1/auth/ticket', b'', '1')])

    def test_history_opt_in_resume_and_isolation(self):
        root = self.cfg.get_account_dir('1')
        os.makedirs(os.path.join(root, 'battles'))
        os.makedirs(os.path.join(root, 'raw'))
        self.cfg.update_account_cfg('1', cloudUpload=True, token='fixture')
        calls = []
        def post(url, body, headers, timeout):
            self.assertTrue(url.endswith('/v1/import'))
            rows = json.loads(body)['items']
            calls.append(rows)
            return 200, json.dumps(dict(ok=True, total=len(rows), stored=len(rows), duplicated=0, errors=[]))
        exporter = StatsExporter(self.cfg, http_post=post)
        def run(full):
            self.assertTrue(exporter.enqueue_history('1', full, 'private'))
            self.assertFalse(exporter.enqueue_history('1', full, 'private'))
            while not exporter._queue.empty():
                kind, args = exporter._queue.get_nowait()
                self.assertEqual(kind, 'history')
                exporter._history_step(**args)
            return exporter._history_state['1']['message']
        path = os.path.join(root,'battles','2026-11.jsonl')
        with io.open(path, 'w', encoding='utf-8') as f:
            for n in range(26):
                row = dict(accountId='1', arenaUniqueID=str(n))
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                with io.open(os.path.join(root,'raw',str(n)+'.json'), 'w', encoding='utf-8') as raw:
                    raw.write(json.dumps(dict(row, players={'1': {}}), ensure_ascii=False) + '')
        self.assertIn('26 场',run(False))
        self.assertEqual([len(x) for x in calls],[25,1])
        self.assertNotIn('raw',calls[0][0])
        self.assertIn('26 场',run(True))
        self.assertIn('raw',calls[-1][0])
        self.assertIn('0 场',run(True))
        with io.open(path, 'a', encoding='utf-8') as f:
            f.write('{"accountId":"2","arenaUniqueID":"77"}\n')
        self.assertIn('中断',run(False))
        self.assertEqual(len(calls),4)

    def test_rating_gaps(self):
        from bklab_wot_stats.ratings import rating_fields
        previous = dict(totalBattles=5, globalRating=6000)
        current = dict(totalBattles=6, globalRating=6001, wtr=6900)
        for old, size, scope in [(previous, 2, 'batch'), (dict(totalBattles=3, globalRating=5900), 1, 'batch'),
                                 (None, 1, 'snapshot'), (current, 1, 'snapshot')]:
            result = rating_fields(old, current, size, 'now')
            self.assertEqual(result['ratingScope'], scope)
            self.assertIsNone(result['globalRatingDelta'])
        self.assertIsNone(rating_fields(previous, current, 1, 'now')['wtrDelta'])

    def test_sanitize_non_json_types(self):
        raw = {
            (1, 2): set([3, 4]),
            'big': 900719925474099999,
            'name': '中文测试',
            'nested': {'tuple': (1, 'a')},
        }
        cleaned = sanitize_value(raw)
        encoded = json.dumps(cleaned, ensure_ascii=False)
        self.assertIn('1_2', encoded)
        self.assertIn('中文测试', encoded)
        self.assertEqual(cleaned['big'], '900719925474099999')

        class DummyStats(object):
            def __init__(self):
                self.battles = 12
                self._hidden = 'skip'

        class EmptyObj(object):
            pass

        self.assertEqual(sanitize_value(DummyStats()), {'battles': 12})
        self.assertIsNone(sanitize_value(EmptyObj()))

    def test_extract_battle_summary(self):
        results = {
            'arenaUniqueID': 1234567890,
            'common': {'arenaCreateTime': 1766220000, 'winnerTeam': 1, 'arenaTypeID': 101, 'bonusType': 1, 'duration': 420},
            'personal': {
                'avatar': {},
                1001: {
                    'team': 1,
                    'damageDealt': 3200,
                    'damageAssistedRadio': 500,
                    'damageAssistedTrack': 300,
                    'damageBlockedByArmor': 1100,
                    'kills': 3,
                    'xp': 1200,
                    'credits': 84599,
                    'autoRepairCost': 28428,
                    'autoLoadCost': [36746, 0],
                    'autoEquipCost': [30000, 0, 0],
                    'autoEquipBoostersCost': [10000, 0, 0],
                    'piggyBank': 8460,
                    'crystal': 5,
                    'health': 400,
                },
            },
        }
        s = extract_battle_summary(results, '10001', region='CN', game_version='1.28')
        self.assertEqual(s['result'], 'win')
        self.assertTrue(s['win'])
        self.assertEqual(s['damageAssisted'], 800)
        self.assertEqual(s['creditsExpense'], 105174)
        self.assertEqual(s['netCredits'], -20575)
        self.assertEqual(s['crystal'], 5)
        self.assertTrue(s['survived'])

    def test_signer_matches_backend_canonical(self):
        body = b'{"hello":"world"}'
        canon = build_canonical_string('post', '/v1/battle', 1700000000000, 'nonce_1234567890', body)
        self.assertTrue(canon.startswith('POST\n/v1/battle\n1700000000000\nnonce_1234567890\n'))
        hdrs = sign_plugin_headers('10001', 'wotp_test', 'POST', '/v1/battle', body, 1700000000000, 'nonce_1234567890')
        self.assertEqual(hdrs['X-Bkws-Account'], '10001')
        self.assertEqual(len(hdrs['X-Bkws-Signature']), 64)

    def test_multi_account_chinese_dir_and_agents_md(self):
        exporter = StatsExporter(self.cfg)
        exporter.process_dossier('10001', '玩家甲', {'totalBattles': 500, 'wins': 260})
        exporter.process_battle('10001', '玩家甲', {
            'arenaUniqueID': '9001', 'accountId': '10001', 'battleTime': 1766220000,
            'result': 'win', 'win': True, 'damageDealt': 2100, 'damageAssisted': 400,
            'damageBlockedByArmor': 300, 'kills': 2, 'xp': 980, 'credits': 25000, 'survived': True,
        }, raw={'arenaUniqueID': '9001', 'players': {'a': 1}})
        exporter.process_dossier('20002', '玩家乙', {'totalBattles': 120, 'wins': 60})

        d1 = self.cfg.get_account_dir('10001')
        d2 = self.cfg.get_account_dir('20002')
        self.assertTrue(os.path.isfile(os.path.join(d1, 'AGENTS.md')))
        self.assertTrue(os.path.isfile(os.path.join(d1, 'dossier_latest.json')))
        self.assertTrue(os.path.isfile(os.path.join(d1, 'raw', '9001.json')))
        self.assertTrue(os.path.isfile(os.path.join(d2, 'AGENTS.md')))

        with io.open(os.path.join(d1, 'AGENTS.md'), 'r', encoding='utf-8') as f:
            md = f.read()
        self.assertIn('Player_Self', md)
        self.assertNotIn('玩家甲', md)
        self.assertIn('2100', md)

    def test_battle_receipt_and_retry(self):
        self.cfg.update_account_cfg('1', cloudUpload=True, token='fixture', localExport=False)
        arena = '9876543210123456789'
        answers = [(200, dict(ok=True, arenaUniqueID='2')),
                   (200, dict(ok=True, total=1, stored=0, errors=[{}])),
                   (200, dict(ok=True, total=1, stored=1, errors=[])),
                   (200, dict(ok=True, arenaUniqueID=arena, rawStored=True))]
        def post(*args):
            status, body = answers.pop(0)
            return status, json.dumps(body)
        worker = StatsExporter(self.cfg, http_post=post)
        def last():
            return worker.get_sync_status('1')['lastBattleUpload']
        row = dict(arenaUniqueID=arena, battleTime=1766220100)
        worker.process_battle('1', 'demo', row)
        self.assertFalse(last()['ok'])
        self.assertEqual(worker.flush_pending('1'), 0)
        self.assertEqual(worker.get_pending_count('1'), 1)
        self.assertEqual(worker.flush_pending('1'), 1)
        self.assertTrue(last()['ok'])
        self.assertIn('补传成功', last()['message'])
        worker.process_battle('1', 'demo', row, raw={'test': 1})
        self.assertEqual(last()['arena'], arena)
        self.assertIn('UTC+08:00', last()['at'])
        self.assertIn('完整结算已保存', last()['message'])
        self.assertFalse(worker.get_sync_status('2')['lastBattleUpload'])
        self.assertEqual(worker.get_pending_count('1'), 0)
        self.assertEqual(len(worker.battle_notices), 3)

    def test_cloud_upload_and_revoked_fallback(self):
        calls = []

        def fake_post(url, body_bytes, headers, timeout):
            calls.append((url, headers))
            if url.endswith('/v1/auth/init'):
                return 200, json.dumps({'token': 'wotp_' + 'a' * 43})
            if url.endswith('/v1/battle'):
                return 401, json.dumps({'error': {'code': 'TOKEN_REVOKED'}})
            return 200, '{}'

        self.cfg.update_account_cfg('10001', cloudUpload=True)
        exporter = StatsExporter(self.cfg, http_post=fake_post)
        exporter.process_dossier('10001', '甲', {'totalBattles': 10})
        self.assertTrue(self.cfg.get_account_cfg('10001').get('token', '').startswith('wotp_'))

        exporter.process_battle('10001', '甲', {
            'arenaUniqueID': '9002', 'accountId': '10001', 'battleTime': 1766220100,
            'result': 'loss', 'win': False, 'damageDealt': 500,
        })
        # 收到 TOKEN_REVOKED 后应自动关闭云端上报并清空 Token
        acct_cfg = self.cfg.get_account_cfg('10001')
        self.assertFalse(acct_cfg.get('cloudUpload'))
        self.assertEqual(acct_cfg.get('token'), '')
        self.assertFalse(acct_cfg['lastBattleUpload']['ok'])
        self.assertEqual(exporter.get_pending_count('10001'), 0)


if __name__ == '__main__':
    unittest.main()
