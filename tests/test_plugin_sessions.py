# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import os, sys, json, tempfile, shutil, threading, unittest, time, io
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..','src'))
from bklab_wot_stats.config import PluginConfig
from bklab_wot_stats.exporter import StatsExporter
from bklab_wot_stats.plugin_sessions import PluginSessions,LIMIT


class Sessions(unittest.TestCase):
    def setUp(self):
        folder=tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree,folder)
        self.c=PluginConfig(os.path.join(folder,'config.json'))
        self.c.update_account_cfg('1',cloudUpload=True,token='wotp_'+'a'*43)
        self.c.update_account_cfg('2',cloudUpload=True)
        self.calls=[]
        self.closed=threading.Event()
        self.w=StatsExporter(self.c,http_post=self.post)
        self.s=self.w.sessions=PluginSessions(self.w)
        self.mode='primary'

    def post(self,url,body,headers,timeout):
        self.calls.append((url.split('/')[-1],headers['Authorization'].split()[1][:5]))
        if url.endswith('/close'):
            self.closed.set()
        if url.endswith('/open'):
            obj=dict(accountId=headers['X-Bkws-Account'],token='wots_'+'s'*43,
                     issuedAt=1000,expiresAt=1000+LIMIT*1000,mode=self.mode)
            if self.mode=='remember':obj['deviceToken']='wotd_'+'r'*43
            return 200,json.dumps(obj)
        return 200,'{"ok":true}'

    def test_auto_and_disconnect(self):
        self.s.enter('1')
        self.assertFalse(self.c.get_account_cfg('1').get('token'))
        self.assertTrue(self.s.open('1'))
        self.s.enter('1')
        self.assertTrue(self.w._upload_signed('1','/v1/dossier',{}))
        self.assertEqual(self.calls,[('open','wotp_'),('dossier','wots_')])
        self.s.enter('2')
        self.assertTrue(self.closed.wait(1))
        self.assertFalse(self.c.get_account_cfg('1')['token'])
        self.assertTrue(self.c.saved_account_cfg('1')['token'].startswith('wotp_'))

    def test_public_computer(self):
        self.mode='temporary'
        self.s.enter('2')
        self.assertTrue(self.s.open('2','wotg_'+'c'*43))
        with io.open(self.c.config_path,encoding='utf8') as f:
            data=f.read()
        for secret in ['wotg_', 'wots_', 'wotd_']:self.assertNotIn(secret,data)
        self.s.session['until']=time.time()-1
        self.assertFalse(self.w._upload_signed('2','/v1/battle',{}))
        self.assertFalse(self.w._ensure_token_and_upload_dossier('2','test',{}))
        self.assertEqual(len(self.calls),1)

    def test_remember(self):
        self.mode='remember'
        self.s.enter('2')
        self.assertTrue(self.s.open('2','wotg_'+'c'*43))
        self.s.leave()
        self.assertTrue(self.closed.wait(1))
        self.s.enter('2')
        self.assertTrue(self.s.open('2'))
        self.assertEqual(self.calls[-1],('open','wotd_'))
        self.assertNotIn('deviceCredential',self.c.get_account_cfg('2'))

    def test_logout_during_open(self):
        self.s.enter('1')
        def raced(url,*args):
            if url.endswith('/open'):self.s.leave()
            return self.post(url,*args)
        self.w.http_post=raced
        self.assertFalse(self.s.open('1'))
        self.assertTrue(self.closed.is_set())
        self.assertFalse(self.s.current('1'))

    def test_automatic_upload_without_device_secret(self):
        self.s.enter('2')
        sent=[]
        def post(url,body,headers,timeout):
            if url.endswith('/upload-session'):
                sent.append(json.loads(body))
                return 200,json.dumps(dict(accountId='2',mode='upload',grantId='b'*32,
                     token='wots_'+'t'*43,issuedAt=1000,expiresAt=1000+LIMIT*1000))
            return self.post(url,body,headers,timeout)
        self.w.http_post=post
        self.assertFalse(self.s.open('2'))
        self.s.capture('2',dict(payload=dict(creationTime=100)),dict(payload=dict(
            playerMeta=dict(databaseID=2),getTotalStats=dict(getVehicles={'1':[3,2,203]}))))
        self.assertTrue(self.s.open('2'))
        self.assertEqual(len(sent[0]['proof']['rows']),1)
        self.assertFalse(self.w.request_jump_ticket_url('2'))
        self.assertFalse(self.w._upload_signed('2','/v1/privacy',{}))
        self.assertTrue(self.w._upload_signed('2','/v1/dossier',{}))
        self.assertFalse(self.c.saved_account_cfg('2').get('token'))
        self.s.leave()
        self.s.enter('2')
        self.assertFalse(self.s.open('2'))
        self.assertEqual(len(sent),1)

    def test_login_and_retry_without_owner_access(self):
        self.c.data['exportRoot']=os.path.dirname(self.c.config_path)
        self.s.enter('2')
        sent=[]
        def post(url,body,headers,timeout):
            sent.append(url.split('/')[-1])
            if url.endswith('/upload-session'):
                return 200,json.dumps(dict(accountId='2',mode='upload',grantId='b'*32,
                    token='wots_'+'t'*43,issuedAt=1000,expiresAt=1000+LIMIT*1000))
            if url.endswith('/battle'):
                return 200,json.dumps(dict(ok=True,arenaUniqueID='23',rawStored=True))
            return 200,'{"ok":true}'
        self.w.http_post=post
        self.w._enqueue_pending('2',dict(summary=dict(arenaUniqueID='22')))
        self.w._enqueue_pending('2',dict(summary=dict(arenaUniqueID='23'),raw=dict(arenaUniqueID='23')))
        self.w.process_dossier('2','guest',dict(creationTime=1,totalBattles=40),
            fullPayload=dict(playerMeta=dict(databaseID=2)))
        self.assertEqual(sent,['upload-session','dossier','battle'])
        self.assertEqual(self.w.get_pending_count('2'),1)
        self.assertFalse(self.w.request_jump_ticket_url('2'))
        self.assertFalse(self.c.saved_account_cfg('2').get('token'))

    def test_second_pc_retry_uses_live_garage_without_local_export(self):
        self.c.data['exportRoot'] = os.path.dirname(self.c.config_path)
        self.c.update_account_cfg('2', localExport=False)
        self.s.enter('2')
        sent = []
        def post(url, body, headers, timeout):
            sent.append(url.split('/')[-1])
            if len(sent) == 1:
                return 403, '{"error":"SNAPSHOT_UNCONFIRMED"}'
            if url.endswith('/upload-session'):
                return 200, json.dumps(dict(accountId='2', mode='upload', grantId='b'*32,
                    token='wots_'+'t'*43, issuedAt=1000, expiresAt=61000))
            return 200, '{"ok":true}'
        self.w.http_post = post
        self.w.process_dossier('2', 'guest', dict(creationTime=1, totalBattles=40),
            fullPayload=dict(playerMeta=dict(databaseID=2)))
        self.assertIn('立即检查上报', self.s.message)
        self.s.retry_at = 0
        self.assertTrue(self.w.manual_sync_check('2', 'guest'))
        self.assertEqual(sent, ['upload-session', 'upload-session', 'dossier'])
        self.assertFalse(self.c.saved_account_cfg('2').get('token'))
        self.assertFalse(self.w.request_jump_ticket_url('2'))
