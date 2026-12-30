# -*- coding: utf-8 -*-
"""回库后整理事件。各类时间均保留客户端反馈含义，未观察到的坐标不补点。"""
from __future__ import unicode_literals, division

import base64
import json
import math
import os
import re
from bisect import bisect_left
from collections import Counter
from .sanitize import to_unicode

LABELS = {'ENEMY_DAMAGED_HP_PLAYER':'受击','PLAYER_DAMAGED_HP_ENEMY':'输出',
          'PLAYER_SPOTTED_ENEMY':'点亮','PLAYER_KILLED_ENEMY':'击毁','PLAYER_DAMAGED_DEVICE_ENEMY':'模块伤害',
          'ENEMY_DAMAGED_DEVICE_PLAYER':'模块受损','PLAYER_ASSIST_TO_KILL_ENEMY':'协助击毁'}


def nearest(rows, times, t):
    i = bisect_left(times,t)
    return min(rows[max(i-1,0):i+1], key=lambda x:abs(x[0]-t)) if rows else None


def point(scene, who):
    return next((row[1:4] for row in scene if row[0]==who),None)


def summarize(d, wait=lambda: None):
    poses, samples, events = d['pose'], d['samples'], d['events']
    times = [p[0] for p in poses]
    st = [s[0] for s in samples]
    me = d.get('selfEntity')
    start = next((t for t,n,v in events if n=='onPeriodChange' and v and v[0]==3),0)
    links = dict(d.get('sceneEvents',[]))
    scenes = d.get('scene',[])
    timeline, shots = [], []
    last_shots = {}
    stats = Counter()
    previousHeat = 0
    for a,b in zip(samples,samples[1:]):
        if a[3]==100 and previousHeat!=100:
            stats['overheats']+=1
        previousHeat=a[3]
    for a,b in zip(poses,poses[1:]):
        if a[0]<start or b[0]-a[0]>.25:
            continue
        dt = b[0]-a[0]
        if a[9]:
            stats['stunSeconds']+=dt
        if a[23]:
            stats['focusSeconds']+=dt
    for idx,(t,n,v) in enumerate(events):
        if idx%128==0:
            wait()
        kind,who,damage,detail = None,None,None,{}
        sceneIndex=links.get(idx)
        scene=scenes[sceneIndex][1] if sceneIndex is not None else []
        if n=='onDiscreteShotsDone' and v:
            who=v[0]
            last_shots.setdefault(who,[]).append((t,point(scene,who),idx))
            kind='开炮' if who==me else '他车开炮'
        elif n=='showDamageFromExplosion':
            kind='爆炸反馈'
            who=v['attacker'] if v['victim']==me else v['victim']
            detail['manual']='爆炸中心 '+to_unicode(v.get('center'))
        elif n=='onPlayerFeedbackReceived':
            code=v.get('label') or ''
            kind=LABELS.get(code,'协助' if 'ASSIST' in code else (code or '反馈'))
            who,damage=v.get('getTargetID'),v.get('getDamage')
            detail['feedback']=code
            detail['premium']=v.get('isShellGold')
        elif n in ('onGunReloadTimeSet','onGunAutoReloadTimeSet','onCurrentShellChanged','onShotBlocked'):
            kind='装填与弹药'
            detail.update(feedback=n,state=v)
        elif n in ('onEquipmentUpdated','onCombatEquipmentUsed'):
            kind='消耗品状态' if n=='onEquipmentUpdated' else '消耗品事件'
            detail['item']=v
        elif (d.get('diagnosticRound')==8 and n=='onVehicleStateUpdated' and len(v)>1
              and v[0] in (2,256,524288) and isinstance(v[1],list) and v[1]):
            kind={2:'部件与乘员',256:'部件维修',524288:'驾驶模式'}[v[0]]
            detail['state']=v[1]
            if v[0]==524288:
                detail['manual']={0:'常规',1:'正在切入',2:'特殊模式',3:'正在退出',4:'固定模式'}.get(v[1][0],'待核')
        elif n=='onVehicleStateUpdated' and v and v[0]==16777216 and isinstance(v[1],list) and v[1]:
            kind='弹震开始' if v[1][0] else '弹震解除'
            detail['state']=v[1]
        elif n=='onVehicleKilled' and v:
            kind='阵亡' if v[0]==me else '车辆被毁'
            who=v[1] if v[0]==me else v[0]
        elif n=='onVehicleFeedbackReceived' and v[0] in ('VEHICLE_ARMOR_PIERCED','VEHICLE_RICOCHET',
                    'VEHICLE_HIT','VEHICLE_CRITICAL_HIT','VEHICLE_CRITICAL_HIT_CHASSIS','VEHICLE_CRITICAL_HIT_CHASSIS_PIERCED'):
            kind='命中反馈'
            who=v[1][1]
            detail['feedback']=v[0]
        if not kind:
            continue
        p=nearest(poses,times,t)
        if p and abs(t-p[0])>.5:
            p=None
        own=point(scene,me)
        entry=dict(index=idx, sec=round(t-start,3),kind=kind,other=who,damage=damage,scene=sceneIndex,
                   own=own or (p[1:4] if p else None),ownDt=0 if own else (round(p[0]-t,3) if p else None),
                   otherPos=point(scene,who),detail=detail)
        if kind=='开炮':
            i=bisect_left(st,t)-1
            pre=samples[i] if i>=0 and t-st[i]<.2 else None
            j=bisect_left(times,t)-1
            before=poses[j] if j>=0 and t-times[j]<.2 else None
            stats['rounds']+=1
            detail.update(number=stats['rounds'],shell=before[20] if before else None,
                          focus=before[23] if before else None, distance=before[26] if before else None)
            if pre and pre[1] and pre[2]:
                detail.update(spread100=round(100*math.tan(pre[1]),4),heat=pre[3],
                              ratio=round(pre[1]/pre[2],3),speed=pre[5])
                stats['aimMeasured']+=1
                stats['aboveIdeal10']+=int(pre[1]>pre[2]*1.1)
                if pre[5] is not None:
                    stats['movingShots']+=int(abs(pre[5])>.5)
            shots.append(entry)
        if kind in ('输出','受击','命中反馈'):
            if kind!='命中反馈':
                stats['damageOut' if kind=='输出' else 'damageIn']+=damage or 0
            if kind=='受击':
                candidates=[(round(x-start,3),loc,ix) for x,loc,ix in last_shots.get(who,[]) if 0<=t-x<=2]
                detail['fireCandidates']=candidates
                if len(candidates)==1 and candidates[0][1]:
                    entry['sourceCandidate']=candidates[0][1]
            else:
                near=[x for x in shots[-16:] if 0<=entry['sec']-x['sec']<=2]
                aligned=[x for x in near if x['detail']['focus']==who and who]
                detail['roundCandidates']=[x['detail']['number'] for x in (aligned or near)]
                detail['match']='focus+time' if aligned else 'time'
        timeline.append(entry)
    spent=Counter()
    for x in shots:
        shell=x['detail'].get('shell')
        if shell is not None:
            spent[str(int(shell))]+=1
    stats['shellCounts']=dict(spent)
    stats['focusNoRecentShot']=0.
    stats['overheatUntilCold']=0.
    firing=[x['sec']+start for x in shots]
    for a,b in zip(poses,poses[1:]):
        dt=b[0]-a[0]
        if a[23] and a[0]>=start and 0<dt<=.25:
            i=bisect_left(firing,a[0]-.5)
            if i==len(firing) or firing[i]>b[0]:
                stats['focusNoRecentShot']+=dt
    locked=False
    for a,b in zip(samples,samples[1:]):
        if a[3]==100:
            locked=True
        if not a[3]:
            locked=False
        if locked and b[0]-a[0]<=.25:
            stats['overheatUntilCold']+=b[0]-a[0]
    for key in ('overheatUntilCold','focusNoRecentShot'):
        stats[key]=round(stats[key],2)
    linked={x['detail']['number']:x for x in shots}
    first=None
    for x in timeline:
        if x['kind'] in ('受击','输出','开炮') and x['sec']>=0 and first is None:
            first=x['sec']
        choices=x['detail'].get('roundCandidates',[])
        if len(choices)==1:
            linked[choices[0]]['detail'].setdefault('possibleResults',[]).append([x['sec'],x['kind'],x['damage']])
        if x['kind']=='受击':
            x['detail']['return5s']=sum(y['damage'] or 0 for y in timeline if y['kind']=='输出'
                 and y['other']==x['other'] and 0<=y['sec']-x['sec']<=5)
    if first is not None and poses:
        end=next((x['sec'] for x in timeline if x['kind']=='阵亡'),poses[-1][0]-start)
        if end-first>0:
            stats['contactDpm']=round(60*stats['damageOut']/(end-first),1)
    aimed=sum(1 for x in shots if x['detail']['focus'])
    stats['shotsWithFocus']=aimed
    for key in ('focusSeconds','stunSeconds'):
        stats[key]=round(stats[key],2)
    frames=sorted(x[1] for x in d.get('frameIntervalsMs',[]))
    perf={k:dict(count=n,avgMs=round(total/n,4),maxMs=round(peak,4),above2ms=slow)
          for k,(n,total,peak,slow) in d.get('perf',{}).items() if n}
    if frames:
        perf['intervalMs']=[frames[int((len(frames)-1)*q)] for q in (.5,.95,.99)]
    d['review']=dict(start=start,events=timeline,stats=dict(stats),performance=perf)


def map_png(key,folder,wait):
    import zipfile
    if not re.match(r'^[A-Za-z0-9_-]+$',key):
        return ''
    target='gui/maps/icons/map/'+key+'.png'
    for file in sorted(os.listdir(folder)):
        if not file.startswith('gui') or not file.endswith('.pkg'):
            continue
        wait()
        try:
            with zipfile.ZipFile(os.path.join(folder,file)) as z:
                if target in z.NameToInfo and z.getinfo(target).file_size<2000000:
                    raw=z.read(target)
                    if raw.startswith(b'\x89PNG'):
                        return 'data:image/png;base64,'+to_unicode(base64.b64encode(raw))
        except Exception:
            continue
    return ''


def dataset(d,folder,wait=lambda:None):
    # 仅嵌入播放所需的字段，不含账号、授权状态和原始结算。
    view={k:d.get(k) for k in ('map','arenaUniqueID','vehicle','selfEntity','vehicleNames',
                              'teams','vehicleMaxHp','bounds','isAres')}
    view['review']=dict(start=d['review']['start'],events=d['review']['events'],stats=d['review']['stats'])
    view['bg']=map_png(d.get('map',''),folder,wait) if d.get('bounds') and os.path.isdir(folder) else ''
    view['events']=[r for r in d.get('events',[]) if r[1] in ('onVehicleKilled','onVehicleHealthChanged')]
    view['scene']=d.get('scene',[])
    view['pose']=[row[:12] for row in d.get('pose',[])[::2]]
    view['samples']=[row[:4] for row in d.get('samples',[])[::2]] if d.get('isAres') else []
    return view


def inject(page, key, obj):
    marker='id="'+key+'">'
    start=page.index(marker)+len(marker)
    end=page.index('</script>',start)
    data=to_unicode(json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')))
    return page[:start]+data.replace('<','\\u003c')+page[end:]


def attach_result(page, result):
    if result and result.get('status')=='matched' and 'id="result">' in page:
        return inject(page,'result',{k:result.get(k) for k in
                      ('status','arenaUniqueID','winnerTeam','duration','roster','totals')})
    return page


def html(games, result=None):
    from .replay_template import PAGE
    return attach_result(inject(PAGE,'embedded',games[0]),result)
