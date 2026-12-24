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
        self.worker.start()
        self.worker.stop(3)
        self.callbacks.pop()()

    def test_layout_and_local_links(self):
        plugin._notify_ready('test')
        links = [line for line in self.messages[0].splitlines() if '<a ' in line]
        self.assertEqual([line.count('<a ') for line in links], [1, 1, 1, 1, 1])
        self.assertIn('履迹 · 战绩助手', self.messages[0])
        self.assertIn('\n\n'.join(links), self.messages[0])
        self.cloud = False
        self.click()
        plugin._handle_bklab_action('bklab:offline')
        self.assertEqual(self.urls, ['https://wot.ly.run', 'https://wot.ly.run/offline.html'])
        self.assertFalse(self.callbacks)

    def test_game_browser_and_repeat_click(self):
        self.click()
        self.click()
        self.assertFalse(self.urls)
        self.assertEqual(len(self.callbacks), 1)
        self.finish()
        self.assertEqual(self.requests, [('1', False)])
        self.assertEqual(self.urls, [self.ticket])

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

    def test_failed_ticket_opens_home(self):
        self.ticket = None
        self.click()
        self.finish()
        self.assertEqual(self.urls, ['https://wot.ly.run'])
        self.assertIn('未能一键登录', self.messages[-1])
