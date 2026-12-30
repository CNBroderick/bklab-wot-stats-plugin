# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json, os, sys, tempfile, shutil, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from bklab_wot_stats import round8, battle_probe, battle_settlement, battle_review
from bklab_wot_stats.config import atomic_write_text


class Obj(object):
    def __init__(self,**kw):
        self.__dict__.update(kw)


class TestRound8(unittest.TestCase):
    def test_live(self):
        d=dict(diagnosticRound=8,profile='self',samples=[[1,0,0,0,0,3,0]],selfEntity=1)
        bw=Obj(time=lambda:1.1)
        rec=battle_probe.Recorder(bw,lambda:True,d,0)
        probe=rec.probe
        desc=Obj(type=Obj(isWheeledVehicle=True),isTrackWithinTrack=True,
                 chassis=Obj(suspensionSpringsLength={'left':[1],'right':[2]}))
        player=Obj(vehicleTypeDescriptor=desc,deviceStates={'driver':'critical'},gunRotator=Obj(gunPitch=.1))
        own=Obj(siegeState=0,wheelsState=0,pitch=.1,roll=.2)
        probe.begin(round8.clock()-.01,1)
        probe.sample(player,own,1)
        probe.mark('mechanics')
        probe.finish()
        own.wheelsState=12
        probe.sample(player,own,1.2)
        own.wheelsState=4
        probe.sample(player,own,1.4)
        for args in [(2,(b'driver',b'critical',b'critical')),(2,('leftTrack0','destroyed','destroyed')),
                     (256,('leftTrack0',51,5.8,0)),(2,('leftTrack0','repaired','normal')),
                     (524288,(2,1.))]:
            rec.handle('onVehicleStateUpdated',args)
        rec.handle('onVehicleStateUpdated',(64,('notSaved',)))
        self.assertIsNone(d['events'][-1][2][1][0])
        round8.analyze(d)
        r=d['round8']
        self.assertEqual(r['devices'][0]['category'],'crew')
        self.assertEqual(r['devices'][1]['restoredEvent'],3)
        self.assertEqual(r['wheelChanges'][1]['destroyed'],[1])
        self.assertEqual(r['wheelChanges'][2]['recovered'],[1])
        self.assertEqual(r['repairs'][0]['name'],'leftTrack0')
        self.assertEqual(r['modes'][0]['mode'],'enabled')
        self.assertEqual(len(d['deviceSnapshots']),1)
        self.assertGreater(d['samplePeaks'][0]['stages']['mechanics'],2)
        json.dumps(d,allow_nan=False)
        rec.close()

    def test_segments(self):
        d=dict(selfEntity=1,events=[
            [1,'showTracer',dict(id=9,ricochet=False)],
            [2,'stopTracer',dict(id=9,end=[0,0,1])],
            [2.1,'showTracer',dict(id=9,ricochet=True,muzzle=[0,0,1])],
            [2.2,'onVehicleKilled',[2,3]],
            [2.3,'stopTracer',dict(id=9,end=[0,1,2])],
            [2.3,'impact',dict(attacker=1,victim=2)]],
            round7=dict(shots=[dict(number=1,shotEvent=0,tracerId=9)],
                        impacts=[dict(event=5,endpointEvidence=[dict(endpoint=4)])]))
        round8.analyze(d)
        r=d['round8']
        self.assertEqual(r['postKillImpacts'][0]['shot'],1)
        self.assertEqual(r['trajectories'][0]['segments'][1]['gapMeters'],0)
        self.assertEqual(r['trajectories'][0]['segments'][0]['endEvents'],[1])
        d['events'].append([3,'showTracer',dict(id=9,ricochet=False)])
        round8.analyze(d)
        self.assertNotIn('shot',d['round8']['trajectories'][0])

    def test_settlement(self):
        folder=tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree,folder)
        d=dict(arenaUniqueID='8123',diagnosticRound=8,selfEntity=1,vehicle=9,events=[])
        battle_settlement.update(folder,'8123',d)
        raw=dict(arenaUniqueID='8123',vehicles={'1':[dict(typeCompDescr=9,damageDealt=0)]},
                 personal={'9':dict(details={})})
        atomic_write_text(os.path.join(folder,'raw','8123.json'),json.dumps(raw))
        battle_settlement.update(folder,'8123')
        path=os.path.join(folder,'diagnostics','settlement-r8-8123.json')
        self.assertEqual(battle_settlement.load(path)['status'],'matched')
