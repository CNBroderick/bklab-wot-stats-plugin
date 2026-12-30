# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import os
import sys
import threading
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
sys.path[:0] = [SRC, os.path.join(SRC, 'gui', 'mods')]
import mod_bklab_wot_stats as plugin
from bklab_wot_stats.exporter import StatsExporter
from bklab_wot_stats.updates import UpdateChecker, available, client_version


class Stub(object):
    pass


class TestDashboard(unittest.TestCase):
    def setUp(self):
        self.urls, self.messages, self.callbacks = [], [], []
        self.cloud = True
        self.aid = '1'
        self.ticket = 'https://wot.ly.run/#ticket=fixture'
        self.thread = threading.current_thread()
        game, config = Stub(), Stub()
        game.callback = lambda delay, fn: self.callbacks.append(fn)
        game.wg_openWebBrowser = self.open_browser
        config.data = {'webUrl': 'https://wot.ly.run'}
        config.get_account_cfg = lambda aid: {'cloudUpload': self.cloud}
        self.worker = StatsExporter(config)
        self.worker.request_jump_ticket_url = self.fetch
        self.requests = []
        self.state = dict(IN_GAME=True, BigWorld=game, webbrowser=Stub(), _config=config,
                          _exporter=self.worker, _in_hangar=True, _dashboard_pending=None,
                          _current_identity=lambda: (self.aid, 'demo'), _notify=self.messages.append)
        self.original = vars(plugin).copy()
        vars(plugin).update(self.state)

    def tearDown(self):
        for key in self.state:
            if key in self.original:
                setattr(plugin, key, self.original[key])
            else:
                delattr(plugin, key)

    def fetch(self, aid):
        self.requests.append((aid, threading.current_thread() is self.thread))
        return self.ticket

    def open_browser(self, url):
        self.assertIs(threading.current_thread(), self.thread)
        self.urls.append(url)

    def click(self):
        plugin._handle_bklab_action('bklab:open_web')

    def finish(self):
        self.worker._login_worker.join(3)
        self.worker.stop(3)
        self.callbacks.pop()()

    def test_battle_notice_in_hangar_only(self):
        plugin._in_hangar = False
        for aid, ok in [('2', True), ('1', False), ('1', True)]:
            self.worker.battle_notices.append((aid, dict(ok=ok, message='test')))
        plugin._show_battle_notice(self.worker)
        self.assertFalse(self.messages)
        plugin._in_hangar = True
        self.callbacks.pop()()
        self.assertFalse(self.messages)
        self.callbacks.pop()()
        self.assertIn('战斗上报失败', self.messages[-1])
        self.callbacks.pop()()
        self.assertIn('战斗上报成功', self.messages[-1])
        self.assertEqual(len(self.messages), 2)
        self.worker.stop()
        self.callbacks.pop()()
        self.assertFalse(self.callbacks)

    def test_layout_and_local_links(self):
        plugin._notify_ready('test')
        links = [line for line in self.messages[0].splitlines() if '<a ' in line]
        self.assertEqual([line.count('<a ') for line in links], [1] * 6)
        self.assertEqual(links[-1], '<a href="event:bklab:feedback"><b>[意见反馈]</b></a>')
        self.assertIn('履迹 · 战绩助手', self.messages[0])
        self.assertIn('\n\n'.join(links), self.messages[0])
        self.cloud = False
        self.click()
        plugin._handle_bklab_action('bklab:offline')
        plugin._handle_bklab_action('bklab:feedback')
        self.assertEqual(self.urls, ['https://wot.ly.run', 'https://wot.ly.run/offline.html',
                                     'https://wot.ly.run/feedback'])
        self.assertFalse(self.callbacks)

    def test_game_browser_and_repeat_click(self):
        self.click()
        self.click()
        self.assertFalse(self.urls)
        self.assertEqual(len(self.callbacks), 1)
        self.finish()
        self.assertEqual(self.requests, [('1', False)])
        self.assertEqual(self.urls, [self.ticket])
        self.assertFalse(self.messages)

    def test_ticket_during_busy_export(self):
        busy, release = threading.Event(), threading.Event()

        def block(**kwargs):
            busy.set()
            release.wait(5)

        self.worker.process_dossier = block
        self.worker._queue.put(('dossier', {}))
        self.worker.start()
        try:
            self.assertTrue(busy.wait(2))
            self.click()
            self.worker._login_worker.join(2)
            self.callbacks.pop()()
            self.assertEqual(self.urls, [self.ticket])
            self.assertFalse(release.is_set())
        finally:
            release.set()
            self.worker.stop(3)

    def test_disabling_upload_discards_ticket(self):
        self.click()
        self.cloud = False
        self.finish()
        self.assertEqual(self.urls, ['https://wot.ly.run'])

    def test_departure_discards_ticket(self):
        self.click()
        plugin._in_hangar = False
        self.finish()
        self.assertFalse(self.urls)

    def test_copy_login(self):
        copied = []
        plugin.BigWorld.wg_copyToClipboard = copied.append
        plugin._handle_bklab_action('bklab:copy_login')
        self.finish()
        self.assertEqual(copied, [self.ticket])
        self.assertFalse(self.urls)
        self.assertNotIn(self.ticket, ''.join(self.messages))

    def test_copy_local_only(self):
        self.cloud = False
        plugin._handle_bklab_action('bklab:copy_login')
        self.assertFalse(plugin._settings_action({'action': 'copy_login'})['ok'])
        self.assertFalse(self.urls or self.callbacks or self.requests)

    def test_copy_switch(self):
        copied = []
        plugin.BigWorld.wg_copyToClipboard = copied.append
        plugin._handle_bklab_action('bklab:copy_login')
        self.aid = '2'
        self.finish()
        self.assertFalse(copied)

    def test_account_changed(self):
        self.click()
        self.aid = '2'
        self.finish()
        self.assertFalse(self.urls)

    def test_update_notification_and_downloads(self):
        base = 'https://wot-cdn.ly.run/plugin/releases/bklab.wot.stats_99.0.1'
        manifest = {'version': '99.0.1', 'wotVersion': '2.4.2.2', 'downloadUrl': base + '.wotmod',
                    'wbp': {'downloadUrl': base + '_2.4.2.2.wbp'}}
        requests = []

        def fetch():
            requests.append(threading.current_thread() is self.thread)
            return manifest

        checker = UpdateChecker(fetch)
        self.state.update(_updates=checker, _game_version=lambda: 'v.2.4.2.2 #1019')
        vars(plugin).update(self.state)
        plugin._in_hangar = False
        plugin._check_update()
        self.assertFalse(requests)
        checker.check('v.2.4.2.2 #1019')
        checker.worker.join(2)
        plugin._show_update()
        self.assertFalse(self.messages)
        plugin._in_hangar = True
        plugin._check_update()
        plugin._check_update()
        self.assertEqual(requests, [False])
        self.assertEqual(len(self.messages), 1)
        self.assertIn('v99.0.1', self.messages[0])
        for kind in ('wbp', 'mod'):
            self.assertIn('event:bklab:update_' + kind, self.messages[0])
            plugin._handle_bklab_action('bklab:update_' + kind)
        self.assertEqual(self.urls, [manifest['wbp']['downloadUrl'], manifest['downloadUrl']])

    def test_update_manifest(self):
        client = client_version('v.2.4.2.2 #1019')
        manifest = {'version': '0.0.10', 'wotVersion': client,
                    'downloadUrl': 'https://wot-cdn.ly.run/plugin/releases/bklab.wot.stats_0.0.10.wotmod'}
        self.assertIsNone(available(manifest, client, '0.0.11-rc2'))
        self.assertEqual(available(manifest, client, '0.0.10-rc2')['version'], '0.0.10')
        self.assertEqual(available(manifest, client, '0.0.9')['version'], '0.0.10')
        self.assertIsNone(available(manifest, '2.4.2.1', '0.0.9'))
        self.assertIsNone(available(manifest, client, '0.0.10'))
        self.assertIsNone(available(manifest, client, '0.1.0'))
        manifest['downloadUrl'] = 'https://example.invalid/other.wotmod'
        self.assertIsNone(available(manifest, client, '0.0.9'))

    def test_update_offline(self):
        def unavailable():
            raise IOError()
        checker = UpdateChecker(unavailable)
        checker.check('2.4.2.2')
        checker.worker.join(2)
        self.assertIsNone(checker.take_notice())
        self.assertGreater(checker.next_check, 0)

    def test_failed_ticket_opens_home(self):
        self.ticket = None
        self.click()
        self.finish()
        self.assertEqual(self.urls, ['https://wot.ly.run'])
        self.assertIn('未能一键登录', self.messages[-1])
