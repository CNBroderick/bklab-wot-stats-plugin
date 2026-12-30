# -*- coding: utf-8 -*-
"""第八轮。战中只复制本车数值和已知状态字段，战后按原始事件索引关联。"""
from __future__ import unicode_literals, division
from collections import defaultdict
from bisect import bisect_left
from .aim_probe import value
from .sanitize import integer_types, text_type, binary_type, to_unicode
from .spatial_probe import clock
from .shot_review import distance

MODES = ('disabled', 'switchingOn', 'enabled', 'switchingOff', 'pillboxEnabled')


def field(x, depth=0):
    if isinstance(x, (text_type, binary_type)):
        return to_unicode(x)[:80]
    if isinstance(x, integer_types):
        return int(x)
    if isinstance(x, float):
        return value(x)
    if depth < 3 and isinstance(x, (list, tuple)):
        return [field(y, depth+1) for y in x[:32]]
    if depth < 3 and isinstance(x, dict):
        return {to_unicode(k)[:64]:field(v, depth+1) for k,v in list(x.items())[:64]
                if isinstance(k,(text_type,binary_type))}
    return None


def wheels(bits):
    # Client Vehicle.set_wheelsState stores 8 slots. Slot count is not wheel count.
    return [(bits >> (2*i)) & 3 for i in range(8)]


class Probe(object):
    def __init__(self, trace):
        self.trace = trace
        trace.update(mechanics=[], mechanicsColumns='time siegeState wheelsState pitch roll gunPitch hullPitch hullRoll'.split(),
                     deviceSnapshots=[], samplePeaks=[], mechanicsInfo={}, mechanicsDropped=0)
        self.nextCheck = self.nextDevices = self.nextHull = 0
        self.prev = self.prevMode = None
        self.dirty = True

    def begin(self, start, t):
        self.start = self.last = start
        self.t = t
        self.parts = {}

    def mark(self, key):
        now = clock()
        self.parts[key] = round((now-self.last)*1000, 4)
        self.last = now

    def finish(self):
        self.mark('aimSchedule')
        ms = round((self.last-self.start)*1000, 4)
        peaks = self.trace['samplePeaks']
        if ms >= 2 or not peaks or ms > peaks[0]['ms']:
            entry = dict(time=value(self.t), ms=ms, stages=self.parts)
            if len(peaks)<100 or ms > peaks[-1]['ms']:
                peaks.append(entry)
                peaks.sort(key=lambda x:-x['ms'])
                del peaks[100:]

    def state(self, args):
        self.dirty = True
        data = field(args)
        if data[1] is None and args[1] is not None:
            self.trace['mechanicsInfo']['unsupported'+to_unicode(args[0])] = type(args[1]).__name__
        return data

    def sample(self, player, own, t):
        if not self.dirty and t < self.nextCheck:
            return
        force = self.dirty
        self.dirty = False
        self.nextCheck = t+.095
        info = self.trace['mechanicsInfo']
        desc = player.vehicleTypeDescriptor
        mode = field(getattr(own,'siegeState',None))
        if 'hasSiegeMode' not in info or self.prevMode != mode:
            self.prevMode = mode
            for key in ('hasSiegeMode','hasAutoSiegeMode','hasHydraulicChassist','isTrackWithinTrack'):
                info[key] = field(getattr(desc,key,None))
            info['wheeled'] = field(getattr(getattr(desc,'type',None),'isWheeledVehicle',None))
            springs = getattr(getattr(desc,'chassis',None),'suspensionSpringsLength',None)
            info.setdefault('springSettings',{})[to_unicode(mode)] = field(springs)
        snaps = self.trace['deviceSnapshots']
        if force or t>=self.nextDevices:
            self.nextDevices = t+.5
            devices = field(getattr(player,'deviceStates',None))
            if devices is not None and devices!=self.prev:
                self.prev = devices
                if len(snaps)<512:
                    snaps.append([value(t),devices])
                else:
                    self.trace['mechanicsDropped']+=1
        hp = hr = None
        if (info.get('hasHydraulicChassist') or info.get('hasSiegeMode') or mode) and t>=self.nextHull:
            try:
                import Math
                model = own.appearance.compoundModel
                node = model.node('hull')
                if node is not None:
                    matrix = Math.Matrix(node)
                    hp,hr = value(matrix.pitch),value(matrix.roll)
                    info['hullNode'] = 'observed'
                else:
                    info['hullNode'] = 'missing'
                    self.nextHull=t+5
            except Exception as exc:
                info['hullNode'] = type(exc).__name__
                self.nextHull=t+5
        if len(self.trace['mechanics'])<16000:
            self.trace['mechanics'].append([value(t),mode,field(getattr(own,'wheelsState',None)),
                value(getattr(own,'pitch',None)),value(getattr(own,'roll',None)),
                value(getattr(player.gunRotator,'gunPitch',None)),hp,hr])
        else:
            self.trace['mechanicsDropped']+=1


def section(name):
    key = (name or '').lower()
    if key.startswith(('commander','driver','radioman','gunner','loader')):
        return 'crew'
    if 'track' in key:
        return 'track'
    if 'wheel' in key:
        return 'wheel'
    return 'device' if key else 'unknown'


def analyze(d,wait=lambda: None):
    start = d.get('review',{}).get('start',0)
    events = d['events']
    samples = d.get('samples',[])
    times = [u[0] for u in samples]
    out = d['round8'] = dict(devices=[],repairs=[],modes=[],wheelChanges=[],trajectories=[],
                             postKillImpacts=[],consumables=[],trackWindows=[])
    def stamp(t):
        i=bisect_left(times,t)
        row=dict(sec=round(t-start,4))
        if i and t-times[i-1]<.25:
            u=samples[i-1]
            row.update(sample=i-1, speedKmh=value(u[5]*3.6) if u[5]!=None else None,
                       yawRate=u[6],spreadAngle=u[1])
        return row
    tracks, killed, active = {},{},{}
    first = defaultdict(list)
    shots = d.get('round7',{}).get('shots',[])
    assigned = {x['tracerId']:x for x in shots if 'tracerId' in x}
    endpoints = defaultdict(list)
    for x in d.get('round7',{}).get('impacts',[]):
        for match in x.get('endpointEvidence',[]):
            endpoints[match['endpoint']].append(x['event'])
    for i,(t,k,x) in enumerate(events):
        if i%128==0:
            wait()
        if k=='onVehicleStateUpdated' and len(x)>1 and isinstance(x[1],list):
            code,p=x[:2]
            if not p or code not in (2,256,524288):
                continue
            row=dict(stamp(t),event=i)
            if code==524288:
                n=p[0]
                row.update(state=n,mode=MODES[n] if n in range(5) else 'unknown',
                           declaredSeconds=p[1] if len(p)>1 else None)
                out['modes'].append(row)
                continue
            name=p[0] if isinstance(p[0],(text_type,binary_type)) else None
            row.update(name=name,category=section(name))
            if code==2 and len(p)>=3:
                row.update(state=p[1],actual=p[2])
                out['devices'].append(row)
                if row['category']=='track':
                    if 'destroyed' in p[1:3]:
                        tracks.setdefault(name,row)
                    elif name in tracks and ('normal' in p[1:3] or 'repaired' in p[1:3] or 'critical' in p[1:3]):
                        tracks.pop(name)['restoredEvent']=i
            elif code==256 and len(p)>=3:
                row.update(progress=p[1],remaining=p[2],repairMode=p[3] if len(p)>3 else None)
                out['repairs'].append(row)
        elif k=='onEquipmentUpdated' and x.get('getStage')==6:
            out['consumables'].append(dict(stamp(t),event=i,name=x.get('name')))
        elif k=='onVehicleKilled' and x:
            killed[x[0]]=i
        elif k=='impact' and x.get('attacker')==d.get('selfEntity') and x.get('victim') in killed:
            j=killed[x['victim']]
            if t>events[j][0]:
                out['postKillImpacts'].append(dict(stamp(t),event=i,killEvent=j,
                    delay=round(t-events[j][0],4),victim=x['victim'],status='candidate'))
        elif k=='showTracer' and x.get('id',0)>0:
            sid=x['id']
            prev=active.get(sid)
            if not x.get('ricochet') or prev is None or t-events[prev['firstEvent']][0]>15:
                path=dict(id=sid,firstEvent=i,segments=[],missingStart=bool(x.get('ricochet')))
                active[sid]=path
                out['trajectories'].append(path)
                first[sid].append(path)
            path=active[sid]
            seg=dict(stamp(t),event=i,ricochet=bool(x.get('ricochet')),endEvents=[],impacts=[])
            if path['segments'] and path['segments'][-1]['endEvents']:
                end=events[path['segments'][-1]['endEvents'][-1]][2].get('end')
                pos=x.get('muzzle')
                if end and pos and None not in end and None not in pos:
                    seg['gapMeters']=distance(end,pos)
            path['segments'].append(seg)
        elif k in ('stopTracer','explodeProjectile') and x.get('id') in active:
            path=active[x['id']]
            if 0<=t-events[path['firstEvent']][0]<=15:
                seg=path['segments'][-1]
                seg['endEvents'].append(i)
                seg['impacts'].extend(endpoints[i])
    details={e['index']:e['detail'] for e in d.get('review',{}).get('events',[]) if 'detail' in e}
    for sid,paths in first.items():
        if len(paths)==1 and sid in assigned and not paths[0]['missingStart']:
            shot=assigned[sid]
            paths[0]['shot']=shot['number']
            detail=details.get(shot['shotEvent'],{})
            count=sum(seg['ricochet'] for seg in paths[0]['segments'])
            if count:
                detail['manual']=detail.get('manual','')+'　跳弹续段 %d'%count
            for hit in out['postKillImpacts']:
                if any(hit['event'] in seg['impacts'] for seg in paths[0]['segments']):
                    hit['shot']=shot['number']
                    detail['manual']=detail.get('manual','')+'　目标被毁后 %.3f 秒碰撞候选'%hit['delay']
    end=times[-1] if times else start
    for j,row in enumerate(out['modes']):
        stop=out['modes'][j+1]['sec'] if j+1<len(out['modes']) else end-start
        row['seconds']=round(max(0,stop-max(0,row['sec'])),4)
        row['shots']=[s['number'] for s in shots if row['event']<=s['shotEvent'] and
                      (j+1==len(out['modes']) or s['shotEvent']<out['modes'][j+1]['event'])]
    for row in out['devices']:
        if row['category']!='track' or 'destroyed' not in (row['state'],row['actual']):
            continue
        wait()
        lo=bisect_left(times,events[row['event']][0])
        hi=bisect_left(times,events[row['restoredEvent']][0]) if 'restoredEvent' in row else len(times)
        speeds=[abs(u[5])*3.6 for u in samples[lo:hi] if u[5]!=None]
        out['trackWindows'].append(dict(event=row['event'],until=row.get('restoredEvent'),
            maxKmh=round(max(speeds),3) if speeds else None,observations=len(speeds),
            trackWithinTrack=d.get('mechanicsInfo',{}).get('isTrackWithinTrack')))
    previous=None
    for i,u in enumerate(d.get('mechanics',[])):
        if i%256==0:
            wait()
        if not isinstance(u[2],integer_types) or u[2]==previous:
            continue
        slots=wheels(u[2])
        old=wheels(previous) if previous is not None else None
        out['wheelChanges'].append(dict(stamp(u[0]),index=i,slots=slots,initial=old is None,
            destroyed=[j for j,n in enumerate(slots) if n==3 and old and old[j]!=3],
            recovered=[j for j,n in enumerate(slots) if n!=3 and old and old[j]==3]))
        previous=u[2]
