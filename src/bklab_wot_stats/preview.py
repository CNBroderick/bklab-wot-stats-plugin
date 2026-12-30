# -*- coding: utf-8 -*-
"""0.0.9 预发布。战斗结束后在导出线程运行，目录按账号和战斗隔离。"""
from __future__ import unicode_literals
import io
import json
import os
import time
import zlib

from .settlements import arena_key
from .signer import sign_plugin_headers
from .sanitize import to_unicode


def enabled(cfg):
    return bool(cfg.get('localExport', True) and cfg.get('tacticalReplay'))


def consent(cfg):
    return bool(enabled(cfg) and cfg.get('cloudUpload') and cfg.get('shareDiagnostics'))


def directory(root, arena):
    key = arena_key(arena)
    if not key:
        raise ValueError('invalid arena')
    return os.path.join(root, 'tactical', key)


def prune(root, days, wait):
    # Only expire our own complete preview files. Leave legacy, pending and unrelated files alone.
    folder = os.path.join(root, 'tactical')
    if days != 30 or not os.path.isdir(folder):
        return
    cutoff = time.time() - 86400*days
    for key in os.listdir(folder):
        wait()
        if not arena_key(key):
            continue
        path = directory(root, key)
        main = os.path.join(path, 'battle.json')
        if os.path.islink(path) or os.path.realpath(path) != os.path.abspath(path):
            continue
        if not os.path.isfile(main) or os.path.getmtime(main) >= cutoff:
            continue
        try:
            with io.open(main,encoding='utf8') as f:
                head=f.read(256)
            if '"previewSchema": 1' not in head:
                continue
            for name in ('replay.html','distances.csv','settlement.json','battle.json'):
                target=os.path.join(path,name)
                if os.path.isfile(target) and not os.path.islink(target):
                    os.remove(target)
            if not os.listdir(path):
                os.rmdir(path)
        except (OSError,IOError):
            continue


def classify(trace):
    # 保持原始下标，避免破坏碰撞、弹道和场景之间的索引。
    owner=trace.get('selfEntity')
    spectator=False
    ignored=0
    for row in trace.get('events', []):
        t,k,x=row
        if (k=='onVehicleKilled' and x and x[0]==owner) or k=='onPostMortemSwitched':
            spectator=True
        elif spectator and k in ('onVehicleStateUpdated','onEquipmentUpdated','onEquipmentAdded',
                'onCombatEquipmentUsed','onShellsUpdated','onGunReloadTimeSet','onGunAutoReloadTimeSet',
                'onCurrentShellChanged','onNextShellChanged','ammo'):
            row[1]='observer.'+k
            ignored+=1
    trace['observerEvents']=ignored


def ammunition(trace):
    # 弹种分别计算。换弹时弹夹清零不等于射击，不能为每发伪造时间。
    stats=trace['review']['stats']
    previous, counts, batches = {}, {}, []
    for i,(t,k,data) in enumerate(trace['events']):
        if k not in ('ammo','onShellsUpdated') or not data or len(data)<3:
            continue
        shell,total,clip=data[:3]
        if shell is None or total is None or total<0:
            continue
        key=to_unicode(int(shell))
        # 单发炮的首次更新可能发生在开炮后。采样只提供同弹种初值，
        # 后续仅按更新事件扣减，避免采样与回调重复计数。
        if k=='ammo':
            previous.setdefault(key,total)
            continue
        used=previous.get(key,total)-total
        previous[key]=total
        if used>0:
            counts[key]=counts.get(key,0)+used
            batches.append(dict(event=i,sec=round(t-trace['review']['start'],3),shell=key,used=used,left=clip))
    if batches:
        trace['ammoBatches']=batches
        stats['ammoSpent']=sum(counts.values())
        if not stats.get('rounds'):
            stats.update(rounds=stats['ammoSpent'],shellCounts=counts,roundSource='ammoDelta')
            stats.pop('contactDpm',None)


def upload(worker, aid, trace, path):
    if not trace.get('shareAtStart'):
        return
    def post(endpoint, body):
        worker._wait_if_paused()
        cfg=worker.config.get_account_cfg(aid)
        if worker._stop.is_set() or not consent(cfg) or not cfg.get('token'):
            return None
        headers=sign_plugin_headers(aid,cfg['token'],'POST',endpoint,body)
        headers['Content-Type']='application/octet-stream'
        status,text=worker.http_post('https://wot-ingest.ly.run'+endpoint,body,headers,20)
        if status!=200:
            worker._log('preview HTTP %s'%status)
            return None
        return json.loads(text)
    gate=post('/v1/preview/status',b'')
    if not gate or gate.get('enabled') is not True:
        worker._log('preview retained locally')
        return
    if os.path.getsize(path)>24*1024*1024:
        worker._log('preview too large, local only')
        return
    compressor=zlib.compressobj(3,zlib.DEFLATED,31)
    chunks=[]
    with open(path,'rb') as f:
        while True:
            worker._wait_if_paused()
            block=f.read(65536)
            if not block:
                break
            chunks.append(compressor.compress(block))
    chunks.append(compressor.flush())
    body=b''.join(chunks)
    if len(body)<=5*1024*1024:
        res=post('/v1/preview/detail',body)
        if res and res.get('ok'):
            worker._log('preview upload complete')
