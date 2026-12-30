# -*- coding: utf-8 -*-
import sys, os, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from bklab_wot_stats import shot_review, impact_probe, replay_benchmark, spatial_probe

class Obj(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)

class Event(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self
    def __isub__(self, fn):
        self.remove(fn)
        return self

class TestRound6(unittest.TestCase):
    def test_merged(self):
        d=dict(events=[[0,'onVehicleStateUpdated',[4,800]],
              [1,'onDiscreteShotsDone',[2]],[1.05,'onDiscreteShotsDone',[2]],
              [1.1,'onVehicleStateUpdated',[4,700]],[1.3,'onVehicleStateUpdated',[4,580]],
              [1.5,'onPlayerFeedbackReceived',dict(label='ENEMY_DAMAGED_HP_PLAYER',getCount=2,getDamage=220,getTargetID=2)]],
              pose=[],selfEntity=1,sceneEvents=[],review=dict(start=0,events=[]),costTimeline=[[1,'a',1],[1,'b',2]])
        shot_review.analyze(d)
        s=d['shotReview']
        self.assertEqual([x['notice'] for x in s['losses']],[5,5])
        self.assertEqual(len(s['losses'][0]['candidates']),2)
        self.assertNotIn('likelyEvent',s['losses'][0])
        self.assertEqual(s['sampledTickCostMs'][-1],3)
    def test_impact(self):
        ev=Event()
        car=Obj(events=Obj(onShowDamageFromShot=ev),appearance=Obj(collisions=Obj(collideLocalPoint=lambda *a:(.01,None,None,3))),
            typeDescriptor=Obj(hull=Obj(materials={3:Obj(armor=55)})))
        hp=Obj(matrix=Obj(translation=[1,2,3],applyToAxis=lambda n:[0,0,1]),componentIdx=0,
            componentName='hull',normal=[0,0,-1],shellType=1,hitEffectCode=2,caliber=90,hitType=0,isDynCollision=False)
        old=sys.modules.get('VehicleEffects')
        sys.modules['VehicleEffects']=Obj(DamageFromShotDecoder=Obj(parseHitPoints=lambda *a:[hp]))
        events=[]
        r=Obj(trace={},own=1,active=lambda:True,bw=Obj(entity=lambda vid:car),
            space=Obj(timing=lambda *a:None),emit=lambda k,d:events.append(d))
        probe=impact_probe.ImpactProbe(r)
        try:
            probe.sync(car,1,0)
            probe.sync(car,1,2)
            self.assertEqual(len(ev),1)
            ev[0](2,[3],4,1,False)
            point=events[0]['points'][0]
            self.assertEqual(point['candidateArmor'],55)
            self.assertEqual(point['incidenceCos'],1)
        finally:
            probe.close()
            if old is None:
                del sys.modules['VehicleEffects']
            else:
                sys.modules['VehicleEffects']=old
        self.assertFalse(ev)
    def test_replay_clock(self):
        for profile in replay_benchmark.MODES:
            r=Obj(trace=dict(profile=profile),active=lambda:True,bw=Obj(callback=lambda *a:None))
            space=spatial_probe.Spatial(r)
            space.frame_window()
            space.previous-=.02
            space.frame_window()
            self.assertGreaterEqual(r.trace['frameIntervalsMs'][0][1],20)
