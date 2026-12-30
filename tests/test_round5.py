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
from bklab_wot_stats.battle_probe import Recorder
from bklab_wot_stats import battle_review
from bklab_wot_stats.config import PluginConfig
from bklab_wot_stats.exporter import StatsExporter


class Obj(object):
    def __init__(self, **k):
        self.__dict__.update(k)


class SpatialTest(unittest.TestCase):
    def setUp(self):
        self.now=1.
        self.seen=[2,3]
        self.read=[]
        self.d=dict(diagnosticRound=5,pose=[],samples=[],selfEntity=1,isAres=False)
        def lookup(i):
            self.read.append(i)
            return Obj(isStarted=True,isAlive=lambda:True,position=[i,2,3],yaw=0,pitch=0,roll=0,health=600)
        self.r=Recorder(Obj(time=lambda:self.now,entity=lookup,getFPS=lambda:(30,60)),lambda:True,self.d,0)
        self.r.own=1
        self.r.space.bind(Obj(arena=Obj(vehicles={i:dict(team=1 if i<3 else 2) for i in range(1,5)},
                  arenaType=Obj(boundingBox=((-500,-500),(500,500))))),
                  Obj(feedback=Obj(getVehicleProxy=lambda i: i if i in self.seen else None)))

    def test_scene(self):
        self.r.emit('onDiscreteShotsDone',[3,None])
        self.r.emit('onDiscreteShotsDone',[1,None])
        self.assertEqual(self.read,[1,2,3])
        self.assertEqual(self.d['sceneEvents'],[[0,0],[1,0]])
        self.now+=.2
        self.seen.remove(3)
        self.r.emit('onPlayerFeedbackReceived',dict(label='ENEMY_DAMAGED_HP_PLAYER',getDamage=250,getTargetID=3))
        battle_review.summarize(self.d)
        last=self.d['review']['events'][-1]
        self.assertIsNone(last['otherPos'])
        self.assertEqual(last['sourceCandidate'],[3,2,3])
        self.assertNotIn(4,self.read)
        self.assertEqual(self.d['review']['stats']['damageIn'],250)
        self.assertEqual(self.d['scene'][0][2],60)

    def test_partial(self):
        self.r.space.count=120000
        self.r.emit('onVehicleKilled',[1,3,0])
        self.assertEqual(self.d['sceneDropped'],1)
        self.assertFalse(self.d['scene'])
        battle_review.summarize(self.d)
        self.assertIsNone(self.d['review']['events'][0]['otherPos'])

    def test_equipment(self):
        item=Obj(getDescriptor=lambda:Obj(name='medkit',userString='急救包'),getQuantity=lambda:0)
        self.r.handle('onEquipmentUpdated',(123,item))
        self.assertEqual(self.d['events'][0][2]['title'],'急救包')
        self.assertEqual(len(self.d['scene']),1)

    def test_local(self):
        root=tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        cfg=PluginConfig(os.path.join(root,'test.json'))
        cfg.data['exportRoot']=root
        self.r.emit('onDiscreteShotsDone',[1,None])
        self.d['map']='invalid</script>'
        StatsExporter(cfg)._save_aim_probe('123',self.d)
        path=os.path.join(root,'123','diagnostics')
        self.assertEqual(len(os.listdir(path)),2)
        for n in os.listdir(path):
            with io.open(os.path.join(path,n),encoding='utf8') as f:
                if n.endswith('.json'):
                    self.assertEqual(json.load(f)['scene'],self.d['scene'])
                else:
                    self.assertNotIn('invalid</script>',f.read())
