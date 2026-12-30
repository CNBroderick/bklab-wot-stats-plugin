# -*- coding: utf-8 -*-
"""每次登录独立会话。仅在工作线程访问网络和配置文件。"""
from __future__ import unicode_literals
import json
import hashlib
import uuid
import re
import threading
import time
from .signer import sign_plugin_headers

HOST = 'https://wot-ingest.ly.run'
LIMIT = 168 * 3600


class PluginSessions(object):
    def __init__(self, worker):
        self.worker = worker
        self.config = worker.config
        self.config.sessions = self
        self.active = None
        self.snapshot = None
        self.new_account = False
        self.serial = 0
        self.session = None
        self.lock = threading.Lock()
        self.opening = threading.Lock()
        self.message = ''
        self.retry_at = 0

    def capture(self, aid, latest, full):
        # 只接受本次车库事件，不从本地导入、历史文件或排队的战绩建立会话。
        if self.active == aid and full and str(full['payload'].get('playerMeta',{}).get('databaseID')) == aid:
            self.snapshot=(aid,latest,full)

    def automatic(self,aid,source):
        _,latest,full=source
        data=full['payload']
        nonce=uuid.uuid4().hex
        base='%s|%s|%s|' % (aid,nonce,latest['payload'].get('creationTime'))
        def digest(value):
            return hashlib.sha256((base+value).encode('utf8')).hexdigest()
        inventory=sorted(str(k) for k,v in (data.get('vehiclesMeta') or {}).items()
                         if v.get('isInInventory') is True)
        rows=[]
        for k,v in ((data.get('getTotalStats') or {}).get('getVehicles') or {}).items():
            if isinstance(v,(list,tuple)) and len(v)>=3 and str(k).isdigit() and v[0]:
                rows.append(digest('%s|%s' % (k,','.join(str(x) for x in v[:3]))))
        proof=dict(rows=rows,inventory=digest('garage|'+','.join(inventory)) if inventory else None)
        payload=dict(accountId=aid,region='CN',nonce=nonce,timestamp=int(time.time()*1000),proof=proof)
        return self.worker.http_post(HOST+'/v1/plugin/upload-session',json.dumps(payload).encode('utf8'),
                                     {'Content-Type':'application/json'},10)

    def current(self, aid):
        s = self.session
        if s and self.active == aid == s['accountId'] and s['until'] > time.time():
            return s
        return {}

    def request(self, aid, credential, action):
        path = '/v1/plugin/' + action
        body = b'{"uploadOnly":true}' if action=='open' else b''
        headers = sign_plugin_headers(aid, credential, 'POST', path, body)
        headers['Content-Type']='application/json'
        return self.worker.http_post(HOST+path, body, headers, 4 if action=='close' else 10)

    def close_remote(self, s):
        try:
            status, _ = self.request(s['accountId'],s['token'],'close')
            self.worker._log('plugin session close HTTP %s' % status)
        except Exception as exc:
            self.worker._log('session close unavailable: '+type(exc).__name__)

    def leave(self, aid=None, keep_snapshot=False):
        with self.lock:
            if aid is not None and aid != self.active:
                return
            self.serial += 1
            if not keep_snapshot:
                self.snapshot=None
            self.new_account=False
            old,self.session,self.active = self.session,None,None
            self.message = ''
            self.retry_at = 0
        if old:
            task=threading.Thread(target=self.close_remote,args=(old,))
            task.daemon=True
            task.start()

    def enter(self, aid, activate=False):
        if not aid:
            return
        if self.active != aid:
            self.leave(keep_snapshot=bool(self.snapshot and self.snapshot[0]==aid))
            with self.lock:
                self.active=aid
        if activate and self.snapshot and self.snapshot[0]==aid:
            self.worker._queue.put(('activate_upload',(aid,self.serial)))
        elif not self.current(aid):
            self.worker._queue.put(('session',(aid,self.serial)))

    def open(self, aid, code=None, serial=None):
        with self.opening:
            if self.active != aid or (serial is not None and serial != self.serial):
                return False
            seq=self.serial
            if self.current(aid):
                return not code
            cfg=self.config.saved_account_cfg(aid)
            if not cfg.get('cloudUpload') or self.worker._stop.is_set():
                return False
            secret=code or cfg.get('token') or cfg.get('deviceCredential')
            source=self.snapshot
            if not secret and (not source or source[0]!=aid):
                return False
            if not code and time.time()<self.retry_at:
                return False
            if code and (cfg.get('token') or not re.match(r'^wotg_[a-zA-Z0-9_-]{43}\Z',code)):
                return False
            try:
                started=time.time()
                if secret:
                    status,text=self.request(aid,secret,'open')
                else:
                    status,text=self.automatic(aid,source)
                    if seq==self.serial:
                        self.new_account=(status==404 and 'NO_ACCOUNT' in text)
                        if self.new_account:
                            return False
                self.worker._log('plugin session open HTTP %s' % status)
                if status!=200:
                    if self.serial==seq:
                        self.message='授权码无效、已使用或已过期' if code else '未能建立会话，请检查网络或重新授权'
                        if not secret and status==403:
                            self.message='车库档案未匹配。请在原电脑更新云端档案，15 秒后在本机点击「立即检查上报」，或使用备用授权。'
                        self.retry_at=time.time()+15
                        if status==401 and 'TOKEN_REVOKED' in text:
                            self.config.update_account_cfg(aid,cloudUpload=False,token='',deviceCredential='')
                        elif not code and status==401 and 'SESSION_INVALID' in text and cfg.get('deviceCredential'):
                            self.config.update_account_cfg(aid,deviceCredential='',pairedOnly=True)
                    return False
                s=json.loads(text)
                if not secret and (s.get('mode')!='upload' or not s.get('grantId') or s.get('deviceToken')):
                    return False
                life=(s['expiresAt']-s['issuedAt'])/1000.0
                if (s['accountId']!=aid or not 0<life<=LIMIT or
                        not re.match(r'^wots_[a-zA-Z0-9_-]{43}\Z',s['token'])):
                    return False
                s['until']=started+life
                device=s.pop('deviceToken','')
                if code and s.get('mode')=='remember' and not re.match(r'^wotd_[a-zA-Z0-9_-]{43}\Z',device):
                    self.close_remote(s)
                    return False
                if code and seq==self.serial and self.config.saved_account_cfg(aid).get('cloudUpload'):
                    # 网吧授权仅保存非敏感标志，不保存授权码或会话令牌。
                    try:
                        self.config.update_account_cfg(aid,deviceCredential=device if s['mode']=='remember' else '',
                                                       pairedOnly=True)
                    except Exception:
                        self.close_remote(s)
                        raise
                with self.lock:
                    if seq==self.serial and self.config.saved_account_cfg(aid).get('cloudUpload'):
                        self.session=s
                        self.retry_at=0
                        self.message=''
                        return True
                self.close_remote(s)
            except Exception as exc:
                self.worker._log('plugin session error '+type(exc).__name__)
                self.message='连接失败，请稍后重新尝试'
                self.retry_at=time.time()+15
            return False
