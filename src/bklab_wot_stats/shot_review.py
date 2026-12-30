# -*- coding: utf-8 -*-
"""回库后关联开炮、碰撞特效、血量和伤害通知。只产生候选，保留原始事件索引。"""
from __future__ import unicode_literals, division
from bisect import bisect_left
from collections import defaultdict
import math


def distance(p,q):
    if p and q:
        return round(math.sqrt(sum((a-b)**2 for a,b in zip(p,q))),2)


def analyze(d,wait=lambda:None):
    events=d['events']
    me=d.get('selfEntity')
    links=dict(d['sceneEvents'])
    poses=d['pose']
    times=[p[0] for p in poses]
    begin=d['review']['start']
    def pos(i,vid):
        if i in links:
            return next((p[1:4] for p in d['scene'][links[i]][1] if p[0]==vid),None)
    rounds,contacts,losses,notices=[],[],[],[]
    sources=defaultdict(list)
    hp=poses[0][7] if d.get('diagnosticRound') in (7,8) and poses and len(poses[0])>7 else None
    for i,(t,kind,data) in enumerate(events):
        if i%160==0:
            wait()
        sec=round(t-begin,4)
        if kind=='onDiscreteShotsDone' and data:
            actor=data[0]
            record=dict(event=i,actor=actor,sec=sec,position=pos(i,actor))
            sources[actor].append(record)
            if actor==me:
                rounds.append(record)
                record.update(number=len(rounds),links=[])
                j=bisect_left(times,t)-1
                if j>=0 and 0<=t-times[j]<=.2:
                    p=poses[j]
                    record.update(shell=p[20],focus=p[23],distance=p[26],muzzle=p[14:17],velocity=p[17:20])
                    if None not in p[17:20]:
                        record['speed']=round(math.sqrt(sum(x*x for x in p[17:20])),2)
        elif kind=='onVehicleStateUpdated' and data and data[0]==4:
            if hp is not None and data[1]<hp:
                losses.append(dict(event=i,sec=sec,amount=hp-data[1],remaining=data[1],position=pos(i,me)))
            hp=data[1]
        elif kind=='onPlayerFeedbackReceived' and data.get('label')=='ENEMY_DAMAGED_HP_PLAYER':
            notices.append((i,sec,data))
        elif kind=='impact':
            contacts.append(dict(event=i,sec=sec,kind='impact',actor=data['attacker'],victim=data['victim'],
                                 points=data.get('points',[]),shield=data.get('shield')))
        elif kind=='onVehicleHealthChanged' and len(data)>=3 and me in data[:2] and (data[2] or 0)>0:
            contacts.append(dict(event=i,sec=sec,kind='hp',actor=data[1],victim=data[0],amount=data[2]))
        elif kind=='onVehicleFeedbackReceived' and data[0] in ('VEHICLE_ARMOR_PIERCED','VEHICLE_RICOCHET',
                'VEHICLE_HIT','VEHICLE_CRITICAL_HIT_CHASSIS','VEHICLE_CRITICAL_HIT_CHASSIS_PIERCED','VEHICLE_CRITICAL_HIT') and data[1][1]!=me:
            contacts.append(dict(event=i,sec=sec,kind='marker',actor=me,victim=data[1][1],code=data[0]))
    for loss in losses:
        direct=[x for x in contacts if x['kind']=='hp' and x['victim']==me and x['amount']==loss['amount']
                and abs(x['sec']-loss['sec'])<=.15]
        if len(direct)==1:
            loss.update(actor=direct[0]['actor'],healthEvent=direct[0]['event'])
    for i,sec,v in notices:
        n=v.get('getCount') or 1
        eligible=[x for x in losses if 'notice' not in x and -.12<=sec-x['sec']<=2.0]
        groups=[eligible[j:j+n] for j in range(len(eligible)-n+1)]
        groups=[g for g in groups if sum(x['amount'] for x in g)==v.get('getDamage') and
                all(x.get('actor',v.get('getTargetID'))==v.get('getTargetID') for x in g)]
        if len(groups)==1:
            for x in groups[0]:
                x.update(notice=i,actor=v.get('getTargetID'))
    for x in losses:
        x.update(kind='loss',victim=me)
    for x in contacts+losses:
        actor=x.get('actor')
        target=x['victim']
        x['victimPosition']=pos(x['event'],target)
        x['actorPosition']=pos(x['event'],actor)
        candidates=[]
        for r in sources.get(actor,[]):
            dt=x['sec']-r['sec']
            if not -.06<=dt<=3:
                continue
            dist=distance(r.get('muzzle') if r.get('speed') else r['position'],x['victimPosition'])
            travel=dist/r['speed'] if dist and r.get('speed') else None
            err=abs(dt-(travel or 0))
            score=err+(.12 if r.get('focus') and r['focus']!=target else 0)
            candidates.append((score,r,dict(shotEvent=r['event'],number=r.get('number'),
                dt=round(dt,4),flight=round(travel,4) if travel else None,
                residual=round(err,4),source=r['position'])))
        candidates.sort(key=lambda y:y[0])
        x['candidates']=[v for score,r,v in candidates[:5]]
        if candidates:
            score,r,v=candidates[0]
            # 无弹速时仅保留时间候选，不把相邻连发按最近时间强制配对。
            if score<=.22 and (len(candidates)==1 or candidates[1][0]-score>.08) and (
                    v['flight'] is not None or len(candidates)==1):
                x['likelyEvent']=r['event']
                if actor==me:
                    r['links'].append(x['event'])
    timeline=d.get('costTimeline',[])
    grouped=defaultdict(float)
    for t,kind,ms in timeline:
        grouped[t]+=ms
    costs=sorted(grouped.values())
    d['shotReview']=dict(rounds=rounds,contacts=contacts,losses=losses,
        missingNotices=[i for i,t,v in notices if not any(l.get('notice')==i for l in losses)],
        sampledTickCostMs=[round(costs[int((len(costs)-1)*q)],4) for q in (.5,.95,.99,1)] if costs else [])
    for x in contacts+losses:
        if x['kind']=='marker':
            continue
        incoming=x['victim']==me
        desc={'impact':'弹痕','hp':'伤害变化','loss':'实际扣血'}[x['kind']]
        details=['候选开炮事件 '+str(v['shotEvent'])+' / '+str(v['dt'])+'s' for v in x['candidates'][:3]]
        for p in x.get('points',[]):
            details.append('%s · 局部 %s · 法线 %s · 表面码 %s'%(p['part'],p['local'],p.get('normal'),p.get('surfaceCode')))
        e=dict(index=x['event'],kind=desc,sec=x['sec'],other=x.get('actor') if incoming else x['victim'],
               damage=x.get('amount'),scene=links.get(x['event']),own=pos(x['event'],me),ownDt=0,
               otherPos=x['actorPosition'] if incoming else x['victimPosition'],detail=dict(manual='　'.join(details)))
        if incoming and 'likelyEvent' in x:
            e['sourceCandidate']=x['candidates'][0]['source']
        d['review']['events'].append(e)
    d['review']['events'].sort(key=lambda x:x['sec'])
