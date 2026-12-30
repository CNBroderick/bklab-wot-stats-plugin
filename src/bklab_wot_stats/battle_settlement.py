# -*- coding: utf-8 -*-
"""本地结算补全。只按当前账号目录和同一 arenaUniqueID 合并，不更改战绩。"""
from __future__ import unicode_literals
import io
import json
import os
from collections import Counter

from .sanitize import to_unicode
from .settlements import arena_key
from .config import atomic_write_text


def snapshot(d):
    me = d['selfEntity']
    out = Counter()
    for t,k,data in d['events']:
        if k=='onVehicleHealthChanged' and len(data)>=3 and data[1]==me and (data[2] or 0)>0:
            out[to_unicode(data[0])] += data[2]
    return dict(diagnosticRound=d.get('diagnosticRound',7), arenaUniqueID=arena_key(d['arenaUniqueID']),selfEntity=me,
                vehicle=d['vehicle'],vehicleNames=d.get('vehicleNames',{}),
                observed=dict(out),status='pending')


def reconcile(s, raw):
    if not s['arenaUniqueID'] or arena_key(raw.get('arenaUniqueID'))!=s['arenaUniqueID']:
        return
    rows = raw['vehicles'].get(to_unicode(s['selfEntity']))
    if not rows or len(rows)!=1 or rows[0].get('typeCompDescr')!=s['vehicle']:
        return
    personal = raw['personal'].get(to_unicode(s['vehicle']))
    if not personal or 'details' not in personal:
        return
    totals = {}
    for key, detail in personal['details'].items():
        target = to_unicode(key).split('_')[0]
        if not target.isdigit():
            return
        rec = totals.setdefault(target, Counter())
        for k in ('damageDealt','damageReceived','piercings','directHits','explosionHits',
                  'damageAssistedRadio','damageAssistedTrack','damageAssistedStun','damageBlockedByArmor'):
            rec[k]+=detail.get(k,0)
    result = []
    for key in sorted(set(totals)|set(s['observed'])):
        rec = dict(totals.get(key,{}))
        observed = s['observed'].get(key,0)
        rec.update(entity=key,name=s['vehicleNames'].get(key),liveDamage=observed,
                   delta=rec['damageDealt']-observed if key in totals else None)
        result.append(rec)
    official = rows[0]['damageDealt']
    roster={}
    for entity, vehicles in raw['vehicles'].items():
        if len(vehicles)==1:
            roster[to_unicode(entity)]={k:vehicles[0].get(k) for k in
                ('health','maxHealth','damageDealt','kills','deathCount','damageAssistedRadio','damageAssistedTrack','damageAssistedStun')}
    common=raw.get('common',{})
    return dict(s,status='matched',targets=result,totalDamage=official,
                roster=roster,winnerTeam=common.get('winnerTeam'),duration=common.get('duration'),
                totalDelta=official-sum(s['observed'].values()),
                unattributed=official-sum(x.get('damageDealt',0) for x in result),
                totals={k:rows[0].get(k) for k in ('shots','directHits','piercings','explosionHits',
                        'damageReceived','damageBlockedByArmor','damageAssistedRadio',
                        'damageAssistedTrack','damageAssistedStun')})


def load(path):
    with io.open(path,encoding='utf-8-sig') as f:
        return json.load(f)


def update(folder, arena, trace=None):
    arena = arena_key(arena)
    if not arena:
        return
    path = os.path.join(folder,'diagnostics','settlement-r8-'+arena+'.json')
    if (trace is not None and trace.get('diagnosticRound')!=8) or (trace is None and not os.path.isfile(path)):
        path = os.path.join(folder,'diagnostics','settlement-r7-'+arena+'.json')
    tactical = os.path.join(folder,'tactical',arena,'settlement.json')
    if (trace and trace.get('previewSchema')) or (trace is None and os.path.isfile(tactical)):
        path = tactical
    raw = os.path.join(folder,'raw',arena+'.json')
    if trace is not None:
        s = snapshot(trace)
        if s['arenaUniqueID']!=arena:
            return
        atomic_write_text(path,json.dumps(s,ensure_ascii=False))
    if not os.path.isfile(path) or not os.path.isfile(raw):
        return
    s = load(path)
    if s.get('arenaUniqueID')!=arena:
        return
    final = reconcile(s,load(raw))
    if not final:
        final = dict(s,status='mismatch')
    atomic_write_text(path,json.dumps(final,ensure_ascii=False,indent=2))
    if path==tactical and final.get('status')=='matched':
        replay=os.path.join(os.path.dirname(path),'replay.html')
        if os.path.isfile(replay):
            from .battle_review import attach_result
            with io.open(replay,encoding='utf8') as stream:
                page=stream.read()
            updated=attach_result(page,final)
            if page!=updated:
                atomic_write_text(replay,updated)


def retry(folder,wait):
    root=os.path.join(folder,'tactical')
    if not os.path.isdir(root):
        return
    for key in os.listdir(root):
        if not arena_key(key):
            continue
        wait()
        subdir=os.path.join(root,key)
        path=os.path.join(subdir,'settlement.json')
        try:
            if not os.path.isfile(path):
                main=os.path.join(subdir,'battle.json')
                if os.path.isfile(main):
                    update(folder,key,load(main))
            elif os.path.isfile(os.path.join(folder,'raw',key+'.json')) and load(path).get('status')!='matched':
                update(folder,key)
        except (IOError,OSError,ValueError,KeyError,TypeError):
            continue
