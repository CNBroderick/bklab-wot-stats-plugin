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
from bklab_wot_stats import round7, battle_settlement, flight_probe, replay_benchmark
from bklab_wot_stats.config import atomic_write_text


class Obj(object):
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class V(list):
    def normalise(self):
        pass
    def __mul__(self,x):
        return V(i*x for i in self)
    def __neg__(self):
        return self*(-1)
    def __add__(self,other):
        return V(i+j for i,j in zip(self,other))
    def __sub__(self,other):
        return self+(-other)


class Round7(unittest.TestCase):
    def test_material(self):
        old=sys.modules.get('Math')
        sys.modules['Math']=Obj(Matrix=lambda node:node)
        try:
            transform=Obj(applyPoint=lambda p:p,applyVector=lambda p:p)
            surface=[(.04,.9,92,1),(.04,.9,3,2)]
            col=Obj(collideAllWorld=lambda a,b:surface)
            entity=Obj(appearance=Obj(collisions=col,compoundModel=Obj(node=lambda name:transform)),
                       getMatinfo=lambda part,kind:Obj(armor=120))
            hp=Obj(componentIdx=1,isDynCollision=False,normal=V([0,1,0]),componentName='hull',
                   matrix=Obj(translation=V([1,2,3]),applyToAxis=lambda x:V([0,-1,0])))
            point={}
            flight_probe.material_at(entity,hp,point)
            self.assertEqual(point['candidateArmor'],120)
            self.assertEqual(point['materialKind'],92)
            surface.append((.041,.8,61,1))
            point={}
            flight_probe.material_at(entity,hp,point)
            self.assertNotIn('candidateArmor',point)
        finally:
            if old is None:
                del sys.modules['Math']
            else:
                sys.modules['Math']=old

    def test_hooks(self):
        class Avatar(object):
            def showTracer(self,*args):
                return 42
        original=Avatar.__dict__['showTracer']
        events=[]
        log=flight_probe.FlightLog(Obj(trace={},own=1,active=lambda:True,issue=lambda *a:None,
            emit=lambda k,y:events.append(y),space=Obj(timing=lambda *a:None)))
        log.attach(Avatar,'showTracer')
        a=Avatar()
        self.assertEqual(a.showTracer(2,8),42)
        self.assertEqual(a.showTracer(1,8),42)
        a.showTracer(1,9,False,0,0,0,90,[1,2,3],[4,5,6],9)
        self.assertEqual([x['id'] for x in events],[9])
        log.close()
        self.assertIs(Avatar.__dict__['showTracer'],original)

    def test_association(self):
        events=[[1,'onDiscreteShotsDone',[1]],[1,'showTracer',dict(id=90,ricochet=False)],
                [1.5,'stopTracer',dict(id=90,end=[0,0,500])],
                [1.5,'impact',dict(effectIndex=1,points=[dict(worldPoint=[0,0,500],effect=4,hitType=4)])],
                [1.5,'showDamageFromShot',dict(victim=2,attacker=1,effects=1)],
                [1.5,'onVehicleHealthChanged',[2,1,230]]]
        row=dict(event=0,number=1,sec=1,muzzle=[0,0,0],speed=1000)
        contact=dict(event=3,sec=1.5,actor=1,victim=2,victimPosition=[0,0,500],kind='impact')
        d=dict(events=events,selfEntity=1,review=dict(events=[]),shotReview=dict(rounds=[row],contacts=[contact]))
        round7.analyze(d)
        self.assertEqual(d['round7']['shots'][0]['agreement'],'corroborated')
        self.assertEqual(d['round7']['impacts'][0]['label'],'直接击穿候选')
        events.append([1.5,'showDamageFromExplosion',dict(victim=2,attacker=1,effects=1,center=[0,0,500])])
        events.append([1.5,'explodeProjectile',dict(id=90,end=[0,0,500])])
        round7.analyze(d)
        self.assertNotEqual(d['round7']['impacts'][0]['label'],'直接击穿候选')
        self.assertEqual(events[6][2]['projectileCandidates'],[7])
        self.assertEqual(round7.windows([row,dict(row,number=2)],[contact],lambda:None)[0]['status'],'ambiguous')

    def test_late_and_early_results(self):
        folder=tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree,folder)
        for arena in ('401','402'):
            raw=dict(arenaUniqueID=arena,vehicles={'1':[dict(typeCompDescr=9,damageDealt=305)]},
                     personal={'9':dict(details={'2_0':dict(damageDealt=305,directHits=2)})})
            trace=dict(arenaUniqueID=arena,selfEntity=1,vehicle=9,events=[[1,'onVehicleHealthChanged',[2,1,205]]])
            if arena=='401':
                battle_settlement.update(folder,arena,trace)
            atomic_write_text(os.path.join(folder,'raw',arena+'.json'),json.dumps(raw))
            battle_settlement.update(folder,arena,trace if arena=='402' else None)
            result=battle_settlement.load(os.path.join(folder,'diagnostics','settlement-r7-'+arena+'.json'))
            self.assertEqual(result['totalDelta'],100)
            self.assertEqual(result['targets'][0]['delta'],100)
            self.assertIsNone(battle_settlement.reconcile(result,dict(raw,arenaUniqueID='403')))

    def test_benchmark(self):
        self.assertEqual(replay_benchmark.summary([[1,10],[2,40]])['over33'],1)
        self.assertEqual(replay_benchmark.summary([]),{})
