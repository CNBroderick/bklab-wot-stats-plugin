# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import os
import sys
import tempfile
import unittest
import shutil
import struct
import io
import json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from bklab_wot_stats import aim_probe, armor_probe
from bklab_wot_stats.exporter import StatsExporter
from bklab_wot_stats.config import PluginConfig


class RoundFour(unittest.TestCase):
    def series(self):
        return [[i/10., .004 if i < 4 or i >= 34 else .008, .004,
                 11 if 4 <= i < 33 else 0, 0, 0, 0, .35 if i>=4 else None, 2, 1, 0]
                for i in range(36)]

    def test_distance(self):
        trace = dict(samples=self.series(), standardDamage=105)
        aim_probe.analyze(trace)
        self.assertEqual(len(trace['cycles']), 1)
        self.assertEqual(len(trace['distance10m']), 150)
        self.assertEqual(trace['distance10m'][0]['cycleIndex'], 0)
        self.assertIsNone(trace['distance10m'][-1]['nominalDpm'])
        self.assertAlmostEqual(trace['cycles'][0]['rest'], 3.05)

    def test_reject(self):
        for key in (5,6,10):
            samples = self.series()
            samples[7][key] = 1
            self.assertFalse(aim_probe.cycles(samples))
        self.assertFalse(aim_probe.cycles(self.series()[:-2]))

    def test_export(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        cfg = PluginConfig(os.path.join(root,'config.json'))
        cfg.data['exportRoot'] = root
        cfg.update_account_cfg('123',localExport=False)
        worker = StatsExporter(cfg)
        trace = dict(samples=self.series(), standardDamage=105)
        worker._save_aim_probe('123',trace)
        folder = os.path.join(root,'123','diagnostics')
        self.assertFalse(os.path.exists(folder))
        cfg.update_account_cfg('123',localExport=True)
        worker._save_aim_probe('123',trace)
        self.assertEqual(len(os.listdir(folder)),2)
        for name in os.listdir(folder):
            with io.open(os.path.join(folder,name),encoding='utf8') as f:
                if name.endswith('.json'):
                    self.assertEqual(len(json.load(f)['cycles']),1)
                else:
                    self.assertEqual(len(f.readlines()),151)

    def test_coordinates(self):
        self.assertRaises(ValueError,armor_probe.decode,b'bad')
        data = bytearray(160)
        struct.pack_into('<5I',data,64,1,2,3,0,4)
        struct.pack_into('<4B3H3Q',data,88,0,1,2,2,0,1,2,0,2097151,2097151<<21)
        t = [(0,0,0),(0,0,1),(0,88,1),(0,92,3),(0,98,3)]
        point = armor_probe.surface(data,0,t,[0,0,0],[3,3,0])[0]
        self.assertEqual(point['point'],[1,1,0])
        self.assertEqual(point['normal'],[0,0,1])

    def test_battle_lifecycle(self):
        class Mock(object):
            def __init__(self, **kw):
                self.__dict__.update(kw)
        hooks, callbacks = [], []
        class Signal(object):
            def __iadd__(self, fn):
                hooks.append(fn)
                return self
            def __isub__(self, fn):
                hooks.remove(fn)
                return self
        vehicle = Mock(isPlayerVehicle=True,isAlive=lambda:True,position=(1,2,3),health=222)
        rot = Mock(getCurShotDispersionAngles=lambda:(.002,.001),getCurShotPosition=lambda:((1,2,3),(100,0,0)))
        desc = Mock(type=Mock(compactDescr=12),gun=Mock(shotDispersionAngle=.004))
        feedback = Mock(onPlayerFeedbackReceived=Signal())
        shared = Mock(feedback=feedback,ammo=Mock(getCurrentShellCD=lambda:44,getCurrentShells=lambda:(50,4)))
        player = Mock(playerVehicleID=44,vehicleTypeDescriptor=desc,gunRotator=rot,
                      guiSessionProvider=Mock(shared=shared),arena=Mock(arenaType=Mock(),vehicles={}),
                      isObserver=lambda:False,getVehicleAttached=lambda:vehicle,getOwnVehicleSpeeds=lambda x:(0,0))
        bw = Mock(player=lambda:player, time=lambda:10.,serverTime=lambda:12.,target=lambda:None,
                  callback=lambda delay,fn:callbacks.append(fn))
        trace, active = {}, [True]
        rec = aim_probe.start(bw,lambda:active[0],trace)
        for i in range(300):
            callbacks.pop(0)()
        self.assertEqual(len(trace['pose']),300)
        self.assertEqual(len(trace['pose'][0]),len(trace['poseColumns']))
        self.assertEqual(len(hooks),1)
        hooks[0]([Mock(getType=lambda:9,getExtra=lambda:Mock(getDamage=lambda:300))])
        self.assertEqual(trace['events'][-1][2]['getDamage'],300)
        active[0] = False
        callbacks.pop(0)()
        rec.close()
        self.assertFalse(hooks or callbacks)
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree,root)
        cfg = PluginConfig(os.path.join(root,'config.json'))
        cfg.data['exportRoot'] = root
        StatsExporter(cfg)._save_aim_probe('123',trace)
        folder = os.path.join(root,'123','diagnostics')
        files = os.listdir(folder)
        self.assertEqual(len(files),1)
        with io.open(os.path.join(folder,files[0]),encoding='utf8') as f:
            saved = json.load(f)
        self.assertEqual(saved,trace)
