# -*- coding: utf-8 -*-
"""第七轮，仅由本地导出线程调用。事件索引均指向原始 events。"""
from __future__ import unicode_literals, division
from collections import Counter, defaultdict
from .shot_review import distance
from .sanitize import to_unicode


def windows(rounds, contacts, wait):
    # 接收回调可早于开炮通知，不以时间先后硬配对。窗口是经验值。
    modes = ((.40,.12,.08),(.35,.10,.06),(.50,.20,.12))
    pairs = [defaultdict(list) for _ in modes]
    for x in contacts:
        wait()
        for s in rounds:
            dt = x['sec']-s['sec']
            if not -.12 <= dt <= 3:
                continue
            if not (s.get('speed') and s.get('muzzle') and None not in s['muzzle'] and x.get('victimPosition')):
                pairs[-1][s['number']].append(x['event'])
                continue
            flight = distance(s['muzzle'],x['victimPosition'])/s['speed']
            for links,(early,late,lead) in zip(pairs,modes):
                if dt >= -lead and -early <= dt-flight <= late:
                    links[s['number']].append(x['event'])
    uses = Counter(i for ids in pairs[-1].values() for i in ids)
    result = []
    for s in rounds:
        n = s['number']
        base, tight, wide = [w[n] for w in pairs]
        stable = len(wide)==1 and tight==base==wide and uses[wide[0]]==1
        result.append(dict(number=n, shotEvent=s['event'], candidates=base, wide=wide,
                           status='stable' if stable else 'ambiguous' if wide else 'unobserved'))
    return result


def analyze(d, wait=lambda:None):
    me, events = d['selfEntity'], d['events']
    r = d['shotReview']
    rounds = r['rounds']
    impacts = [x for x in r['contacts'] if x['kind']=='impact']
    links = windows(rounds,[x for x in impacts if x['actor']==me],wait)
    starts, ends, direct, blasts, health = [],defaultdict(list),[],[],[]
    for i,(t,key,y) in enumerate(events):
        if key=='showTracer' and not y['ricochet']:
            starts.append((i,t,y['id']))
        elif key in ('stopTracer','explodeProjectile'):
            ends[y['id']].append(i)
        elif key=='showDamageFromShot':
            direct.append(i)
        elif key=='showDamageFromExplosion':
            blasts.append(i)
        elif key=='onVehicleHealthChanged' and len(y)>=3 and me in y[:2]:
            health.append(i)
    used = Counter()
    freq = Counter(sid for i,t,sid in starts)
    for row in links:
        time = events[row['shotEvent']][0]
        row['tracers'] = [i for i,t,sid in starts if abs(time-t)<=.16]
        used.update(row['tracers'])
    for row in links:
        if len(row['tracers'])!=1:
            continue
        i = row['tracers'][0]
        sid = events[i][2]['id']
        if used[i]!=1 or freq[sid]!=1 or sid<=0:
            continue
        row['tracerId'] = sid
        row['endEvents'] = [j for j in ends[sid] if 0<=events[j][0]-events[i][0]<=15]
    review = {x['index']:x for x in d['review']['events']}
    states = Counter()
    contacts = []
    for x in impacts:
        wait()
        i = x['event']
        t,_,data = events[i]
        def same(j):
            u,_,y = events[j]
            return (abs(t-u)<=.005 and y['victim']==x['victim'] and y['attacker']==x['actor']
                    and y.get('effects')==data.get('effectIndex'))
        ds = [j for j in direct if same(j)]
        bs = [j for j in blasts if same(j)]
        hp = [j for j in health if abs(t-events[j][0])<=.005 and
              events[j][2][:2]==[x['victim'],x['actor']]]
        pts = data['points']
        effects = [p.get('effect') for p in pts]
        types = [p.get('hitType') for p in pts]
        # 直接命中特效与爆炸伤害可能同时发生，不能据单一击穿特效判定。
        if 2 in effects:
            label = '最终跳弹'
        elif 3 in types and any(v in (4,5,6) for v in effects):
            label = '未穿伴伤害特效，待核'
        elif types and types[-1]==4 and effects[-1] in (4,5,6) and ds and not bs and hp:
            label = '直接击穿候选'
        elif effects and effects[-1]==3 and not hp:
            label = '未击穿特效'
        else:
            label = '仅特效或待核'
        target = dict(event=i, direct=ds, splash=bs, health=hp, label=label)
        if x['actor']==me:
            matches = []
            for row in links:
                for j in row.get('endEvents',[]):
                    end = events[j][2].get('end')
                    if not end or None in end or abs(events[j][0]-t)>.16:
                        continue
                    errors = [distance(p['worldPoint'],end) for p in pts if p.get('worldPoint') and None not in p['worldPoint']]
                    if errors and min(errors)<=1.5:
                        matches.append(dict(number=row['number'],id=row['tracerId'],endpoint=j,meters=min(errors)))
            target['endpointEvidence'] = matches
            for match in matches:
                row = links[match['number']-1]
                row.setdefault('endpointMatches',[]).append(i)
        contacts.append(target)
        text = [label]
        for p in pts:
            states[p.get('materialState','unknown')] += 1
            if p.get('materialState')=='twoRaysAgree':
                text.append('%s 双射线候选 %s mm'%(p['part'],p['candidateArmor']))
        if i in review:
            review[i]['detail']['manual']='　'.join(text+[review[i]['detail'].get('manual','')])
    for i in blasts:
        t,_,y = events[i]
        nearby = [j for row in links for j in row.get('endEvents',[])
                  if events[j][1]=='explodeProjectile' and abs(events[j][0]-t)<=.15
                  and y['attacker']==me and events[j][2].get('end') and y.get('center')
                  and None not in y['center'] and None not in events[j][2]['end']
                  and distance(y['center'],events[j][2]['end'])<=2]
        y['projectileCandidates']=nearby
    for row in links:
        marked = set(row.get('endpointMatches',[]))
        if marked:
            row['agreement'] = ('corroborated' if row['status']=='stable' and marked==set(row['candidates'])
                                else 'conflict' if not marked.intersection(row['wide']) else 'partial')
        detail = review.get(row['shotEvent'],{}).get('detail',{})
        detail['manual']='第 %d 发　%s　候选事件 %s　曳光编号候选 %s'%(
            row['number'],{'stable':'窗口稳定','ambiguous':'待核','unobserved':'无关联'}[row['status']],
            row['wide'],row.get('tracerId','—'))
    d['round7']=dict(shots=links, impacts=contacts, explosionEvents=blasts,
                     materialStatus=dict(states), associationCounts=dict(Counter(x['status'] for x in links)))
