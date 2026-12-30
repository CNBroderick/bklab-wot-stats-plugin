# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from bklab_wot_stats import vehicle_diagnostic as diag
from bklab_wot_stats.config import PluginConfig
from bklab_wot_stats.exporter import StatsExporter


class Item(object):
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class DiagnosticTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        shot = Item(piercingPower=(250, 230), shell=Item(caliber=105, armorDamage=390, kind=b'AP'))
        guns = [Item(shots=[shot], reloadTime=10.5, clip=Item(size=2)),
                Item(shots=[], reloadTime=12)]
        self.vt = Item(name=b'example', turrets=[[Item(guns=guns)], [Item(guns=[])]],
                       hulls=[Item(primaryArmor=(100, 80, 50))])
        self.vehicle = Item(userName='样车', isInInventory=False, playerName='PRIVATE')

    def test_unowned_with_and_without_history(self):
        rows = [diag.capture(cd, self.vehicle, lambda _: self.vt, {2}) for cd in (1, 2)]
        self.vehicle.isInInventory = True
        rows.append(diag.capture(3, self.vehicle, lambda _: self.vt, {2}))
        msg = diag.save(self.root, 'TEST', rows, lambda: None)
        self.assertIn('第四轮车辆诊断完成：共 3 辆', msg)
        folder = os.path.join(self.root, 'diagnostics')
        self.assertEqual(len(os.listdir(folder)), 2)
        for name in os.listdir(folder):
            with io.open(os.path.join(folder, name), encoding='utf8') as stream:
                raw = stream.read()
                self.assertNotIn('PRIVATE', raw)
                if name.endswith('.json'):
                    r = json.loads(raw)['vehicles'][0]
                    self.assertFalse(r['in_total_stats'])
                    self.assertEqual(len(r['turrets']), 2)
                    self.assertEqual(len(r['turrets'][0]['guns']), 2)
                    self.assertIn('穿深', r['coverage'])
                    self.assertIn('伤害', r['coverage'])
                else:
                    self.assertIn('总战绩无记录　1 辆', raw)

    def test_missing_not_counted_as_unowned(self):
        def fail(cd):
            raise KeyError(cd)
        row = diag.capture(5, Item(), fail, None)
        self.assertIsNone(row['inventory'])
        self.assertIsNone(row['in_total_stats'])
        self.assertTrue(diag.coverage(row)[-1])
        self.assertEqual(row['lookup_error'], 'KeyError')

    def test_opt_out(self):
        cfg = PluginConfig(os.path.join(self.root, 'test.json'))
        cfg.data['exportRoot'] = self.root
        cfg.update_account_cfg('123', localExport=False)
        result = {}
        StatsExporter(cfg)._save_vehicle_diagnostic('123', 'TEST', [], result)
        self.assertIn('已关闭', result['message'])
        self.assertFalse(os.path.exists(os.path.join(self.root, '123', 'diagnostics')))

    def test_hangar_interrupt_resume_and_no_duplicate(self):
        path = os.path.join(os.path.dirname(diag.__file__), '..', 'gui', 'mods', 'mod_bklab_wot_stats.py')
        if sys.version_info[0] == 2:
            import imp
            mod = imp.load_source('diagnostic_hangar_test', path)
        else:
            import importlib.util
            spec = importlib.util.spec_from_file_location('diagnostic_hangar_test', path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        callbacks, writes, notices = [], [], []
        mod.BigWorld = Item(callback=lambda delay, fn: callbacks.append(fn))
        mod._in_hangar = True
        mod._current_identity = lambda: ('123', 'unused')
        mod._notify = notices.append
        mod.IItemsCache = object()
        cache = Item(getVehicles=lambda: dict((i, self.vehicle) for i in range(18)))
        mod.dependency = Item(instance=lambda key: Item(items=cache))
        def enqueue(aid, version, rows, result, meta):
            self.assertEqual(meta['diagnosticRound'], 4)
            writes.append((aid, len(rows)))
            result['message'] = 'done'
        mod._exporter = Item(config=Item(get_account_cfg=lambda aid: {'vehicleDiagnostics': True}),
                             is_paused=lambda: False, enqueue_vehicle_diagnostic=enqueue)
        old = sys.modules.get('items')
        sys.modules['items'] = Item(vehicles=Item(getVehicleType=lambda cd: self.vt))
        try:
            mod._schedule_vehicle_diagnostic()
            callbacks.pop(0)()
            mod._in_hangar = False
            mod._battle_generation += 1
            callbacks.pop(0)()
            self.assertEqual(writes, [])
            mod._in_hangar = True
            for _ in range(2):
                mod._schedule_vehicle_diagnostic()
                while callbacks:
                    callbacks.pop(0)()
            self.assertEqual(writes, [('123', 18)])
            self.assertEqual(notices.count('done'), 1)
        finally:
            if old is None:
                del sys.modules['items']
            else:
                sys.modules['items'] = old

    def test_round_two(self):
        from collections import namedtuple
        from bklab_wot_stats.vehicle_probe import Context
        class Heat(object):
            __slots__ = ('heatingPerShot', 'thermalStates')
        thermal = Heat()
        thermal.heatingPerShot = 11
        state = namedtuple('State', 'temperature modifiers')
        thermal.thermalStates = Item(states=[state(88, {'factor': 1.25})])
        gun = self.vt.turrets[0][0].guns[0]
        gun.mechanicsParams = {'temperatureGun': thermal}
        gun.tags = frozenset(['autoShoot'])
        gun.materials = {42: Item(armor=55, mayRicochet=False, owner='PRIVATE')}
        self.vt.chassis = [Item(materials={1: Item(armor=15)})]
        self.vt.tags = ['special']
        self.vehicle.isOnlyForEventBattles = True
        self.vt.turrets[0][0].secondaryGuns = [gun]
        shot = gun.shots[0]
        shot.speed = 800
        shot.shell.compactDescr = 50
        shot.shell.stun = Item(stunDuration=15)
        price = Item(isDefined=True, toDict=lambda: {'credits': 350})
        ctx = Context(Item(shop=Item(getItemPrice=lambda cd: price)),
                      Item(g_cache=Item(commonConfig={'miscParams': {'projectileSpeedFactor': 0.8}})))
        row = diag.capture(5, self.vehicle, lambda _: self.vt, set(), ctx)
        self.assertEqual(row['classification']['modes'], ['event_battles'])
        result = row['turrets'][0]['secondaryGuns'][0]
        self.assertEqual(result['materials']['42']['armor'], 55)
        self.assertEqual(result['shots'][0]['panelSpeed'], 1000)
        self.assertEqual(result['shots'][0]['shell']['shopPrice']['credits'], 350)
        params = result['mechanicsParams']['temperatureGun']
        self.assertEqual(params['thermalStates']['states'][0]['modifiers']['factor'], 1.25)
        self.assertNotIn('PRIVATE', json.dumps(row))
        diag.save(self.root, 'TEST', [row], lambda: None, ctx.meta)
        self.assertIn('火炮材料', row['coverage'])

    def test_special_reward_is_not_event(self):
        from bklab_wot_stats.vehicle_probe import classification
        self.assertEqual(classification(Item(), {'name': 'x', 'tags': ['special']})['group'], '常规候选')
        self.assertEqual(classification(Item(), {'name': 'x', 'tags': ['testTank', 'regular_battles']})['group'], '测试标签')

    def test_mechanic_slot_does_not_follow_gun_back_reference(self):
        class SoftException(Exception):
            pass
        class Gun(object):
            compactDescr = 123
            name = 'test'
            def items(self):
                raise SoftException()
        class Params(object):
            __slots__ = ('gunInstallationSlot', 'coolingDelay')
        p = Params()
        p.coolingDelay = 2
        g = Gun()
        g.mechanicsParams = {'temperatureGun': p}
        p.gunInstallationSlot = Item(installationIndex=0, gun=g)
        self.vehicle.descriptor = Item(mechanicsParams=g.mechanicsParams, gun=g)
        for cd in diag.r3.RECHECK:
            row = diag.capture(cd, self.vehicle, lambda _: self.vt, None)
            self.assertEqual(row['descriptor']['mechanismStatus'], 'read')
            packed = row['descriptor']['mechanicsParams']['temperatureGun']
            self.assertEqual(packed['gunInstallationSlot']['gunId'], 123)
            self.assertEqual(packed['coolingDelay'], 2)
            self.assertEqual(list(diag.r3.errors(row)), [])
            json.dumps(row)

    def test_local_armor_sample_and_unloaded(self):
        tester = Item(isBspModelLoaded=lambda: False, bbox=((-1,-1,-1), (1,1,1)))
        part = Item(hitTesterManager=Item(modelHitTester=tester))
        record = {'materials': {'2': {'armor': 120}}}
        diag.r3.sample(part, record)
        self.assertEqual(record['positionProbe']['status'], 'notLoaded')
        tester.isBspModelLoaded = lambda: True
        tester.localHitTest = lambda start, stop, value: [(0.25, (1,0,0), 1.0, 2)]
        diag.r3.sample(part, record, True)
        hits = record['positionProbe']['hits']
        self.assertEqual(len(hits), 54)
        self.assertEqual(hits[0]['armor'], 120)
        self.assertAlmostEqual(hits[0]['point'][0], -0.8)
        self.assertAlmostEqual(hits[1]['point'][0], 0.8)

    def test_nested_failure_reported(self):
        from collections import Counter
        row = {'vehicle_id': 22305, 'descriptor': {'mechanismStatus': 'read',
               'mechanicsParams': {'thermal': {'probeErrors': {'slot': 'SoftException'}}}}}
        totals, rechecks = Counter(), []
        failures = diag.r3.summarize(row, totals, rechecks)
        self.assertEqual(totals['read'], 0)
        self.assertEqual(totals['soft'], 1)
        self.assertIn('partial', rechecks[0])
        self.assertIn('thermal.slot', failures[0])
