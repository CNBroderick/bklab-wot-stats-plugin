# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json
import os
import sys
import tempfile
import shutil
import time
import unittest
import zlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'src'))
from bklab_wot_stats import preview, battle_settlement, battle_review, round8
from bklab_wot_stats.config import DEFAULT_CONFIG, atomic_write_text


class PreviewTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree,self.root)
        self.path = preview.directory(self.root,'456')
        self.cfg = dict(localExport=True,tacticalReplay=True,cloudUpload=True,shareDiagnostics=True,token='fixture')
        self.trace = dict(previewSchema=1,diagnosticRound=8,arenaUniqueID='456',vehicle=21,
                          selfEntity=1,pose=[],samples=[],events=[],shareAtStart=True)

    def test_defaults(self):
        self.assertFalse(preview.enabled(DEFAULT_CONFIG['defaults']))
        self.assertFalse(DEFAULT_CONFIG['defaults']['vehicleDiagnostics'])
        for key in self.cfg:
            if key!='token':
                self.assertFalse(preview.consent(dict(self.cfg,**{key:False})))
        self.assertRaises(ValueError,preview.directory,self.root,'../')

    def test_observer(self):
        d=self.trace
        d['events']=[[1,'onVehicleKilled',[1,2]],[2,'onVehicleStateUpdated',[2,['gun','destroyed','destroyed']]],
                     [3,'onEquipmentUpdated',{'getStage':6}],[4,'onVehicleHealthChanged',[2,1,45]]]
        preview.classify(d)
        battle_review.summarize(d)
        round8.analyze(d)
        self.assertEqual(d['observerEvents'],2)
        self.assertFalse(d['round8']['devices'] or d['round8']['consumables'])
        self.assertEqual(battle_settlement.snapshot(d)['observed'],{'2':45})

    def test_ammo(self):
        d=self.trace
        d['events']=[[i,'onShellsUpdated',row] for i,row in enumerate([[10,100,6],[10,97,3],[10,97,0],
            [11,50,6],[11,49,5],[10,97,6],[10,95,4]])]
        battle_review.summarize(d)
        preview.ammunition(d)
        self.assertEqual(d['review']['stats']['rounds'],6)
        self.assertEqual(d['review']['stats']['shellCounts'],{'10':5,'11':1})
        self.assertEqual(len(d['ammoBatches']),3)

    def test_ammo_first_update_after_shot(self):
        d=self.trace
        d['events']=[[i,k,[shell,total,0]] for i,(k,shell,total) in enumerate([
            ('ammo',10,20),('ammo',11,15),('onShellsUpdated',11,14),
            ('ammo',11,14),('ammo',11,13),('onShellsUpdated',11,13),
            ('onShellsUpdated',11,12),('onShellsUpdated',11,11),
            ('observer.ammo',11,10),('observer.onShellsUpdated',11,9)])]
        battle_review.summarize(d)
        stats=d['review']['stats']
        stats['rounds']=3
        preview.ammunition(d)
        self.assertEqual(stats['ammoSpent'],4)
        self.assertEqual(stats['rounds'],3)
        self.assertEqual([b['event'] for b in d['ammoBatches']],[2,5,6,7])

    def test_late_result(self):
        battle_settlement.update(self.root,'456',self.trace)
        path=os.path.join(self.path,'settlement.json')
        self.assertEqual(battle_settlement.load(path)['status'],'pending')
        raw=os.path.join(self.root,'raw','456.json')
        atomic_write_text(raw,json.dumps(dict(arenaUniqueID='456',vehicles={})))
        battle_settlement.retry(self.root,lambda:None)
        self.assertEqual(battle_settlement.load(path)['status'],'mismatch')
        atomic_write_text(raw,json.dumps(dict(arenaUniqueID='456',vehicles={'1':[dict(typeCompDescr=21,damageDealt=0)]},personal={'21':dict(details={})})))
        battle_settlement.retry(self.root,lambda:None)
        self.assertEqual(battle_settlement.load(path)['status'],'matched')

    def test_late_result_updates_player(self):
        import io
        battle_settlement.update(self.root,'456',self.trace)
        replay=os.path.join(self.path,'replay.html')
        atomic_write_text(replay,battle_review.html([{'map':'</script>bad'}]))
        raw=dict(arenaUniqueID='456',common={'winnerTeam':2},vehicles={'1':[dict(
            typeCompDescr=21,damageDealt=321,health=70,maxHealth=80,accountDBID=123456789)]},
            personal={'21':dict(details={})})
        atomic_write_text(os.path.join(self.root,'raw','456.json'),json.dumps(raw))
        battle_settlement.retry(self.root,lambda:None)
        with io.open(replay,encoding='utf8') as f:
            page=f.read()
        self.assertNotIn('</script>bad',page)
        self.assertNotIn('accountDBID',page)
        data=json.loads(page.split('id="result">')[1].split('</script>')[0])
        self.assertEqual(data['winnerTeam'],2)
        self.assertEqual(data['roster']['1']['damageDealt'],321)

    def test_retention(self):
        path=os.path.join(self.path,'battle.json')
        keep=os.path.join(self.path,'notes.txt')
        atomic_write_text(path,'{"previewSchema": 1}')
        atomic_write_text(keep,'test')
        os.utime(path,(1,1))
        preview.prune(self.root,0,lambda:None)
        self.assertTrue(os.path.exists(path))
        preview.prune(self.root,30,lambda:None)
        self.assertFalse(os.path.exists(path))
        self.assertTrue(os.path.exists(keep))

    def test_gate(self):
        from bklab_wot_stats.exporter import StatsExporter
        self.get_account_cfg=lambda aid:self.cfg
        worker=StatsExporter(self)
        path=os.path.join(self.path,'battle.json')
        atomic_write_text(path,'{}')
        calls=[]
        def post(url,body,headers,timeout):
            calls.append(body)
            return 200,'{"enabled":true,"ok":true}'
        worker.http_post=post
        preview.upload(worker,'123',dict(self.trace,shareAtStart=False),path)
        self.assertFalse(calls)
        preview.upload(worker,'123',self.trace,path)
        self.assertEqual(zlib.decompress(calls[1],31),b'{}')
        self.cfg['shareDiagnostics']=False
        preview.upload(worker,'123',self.trace,path)
        self.assertEqual(len(calls),2)
