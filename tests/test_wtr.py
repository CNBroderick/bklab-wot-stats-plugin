# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import os
import sys
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
sys.path[:0] = [SRC, os.path.join(SRC, 'gui', 'mods')]
import mod_bklab_wot_stats as plugin


class Stub(object):
    pass


class TestWtr(unittest.TestCase):
    def test_current_account_only(self):
        items = Stub()
        items.getWTR = lambda uid: 6543 if uid is None else 9999
        self.assertEqual(plugin._current_wtr(items), 6543)
        items.sessionStats = Stub()
        items.sessionStats.getAccountWtr = lambda: 6555.0
        items.getWTR = lambda uid: 0
        self.assertEqual(plugin._current_wtr(items), 6555)
        del items.getWTR
        self.assertEqual(plugin._current_wtr(items), 6555)

    def test_invalid_and_missing(self):
        items = Stub()
        for value in (None, 0, -1, False, True, 45.5, '6543', {}):
            items.getWTR = lambda uid: value
            self.assertIsNone(plugin._current_wtr(items))

    def simulate(self, second, switched=False):
        pending, exports = [], []
        game = Stub()
        game.callback = lambda seconds, cb: pending.append(cb)
        config = Stub()
        config.get_account_dir = lambda aid: 'fixture'
        exporter = Stub()
        exporter.enqueue_dossier = lambda aid, name, summary, **args: exports.append((summary, args['full_payload']))
        summary = {'totalBattles': 100, 'globalRating': 8001}
        state = dict(IN_GAME=True, BigWorld=game, _in_hangar=True, _rating_baselines={},
                     _current_identity=lambda: ('1', 'demo'),
                     _dossier_exported_for=set(), _wtr_waiting=set(), _replay_imported_for=set(['1']),
                     _extract_dossier_summary=lambda: dict(summary), _extract_dossier_full=lambda: {},
                     _config=config, _exporter=exporter, _notify_ready=lambda path: None,
                     _game_version=lambda: 'test', _log=lambda msg: None)
        original = vars(plugin).copy()
        try:
            vars(plugin).update(state)
            plugin._on_dossier_ready()
            plugin._on_dossier_ready()
            self.assertEqual(len(pending), 1)
            self.assertFalse(exports)
            if switched:
                plugin._current_identity = lambda: ('2', 'other')
            if second:
                summary['wtr'] = second
            pending.pop()()
            return exports
        finally:
            for key in state:
                if key in original:
                    setattr(plugin, key, original[key])
                else:
                    delattr(plugin, key)

    def test_retry_writes_both_snapshots_once(self):
        exports = self.simulate(6543)
        self.assertEqual(len(exports), 1)
        summary, full = exports[0]
        self.assertEqual((summary['wtr'], full['wtr'], summary['globalRating']), (6543, 6543, 8001))

    def test_timeout_and_switch(self):
        summary, full = self.simulate(None)[0]
        self.assertNotIn('wtr', summary)
        self.assertNotIn('wtr', full)
        self.assertFalse(self.simulate(6543, switched=True))
