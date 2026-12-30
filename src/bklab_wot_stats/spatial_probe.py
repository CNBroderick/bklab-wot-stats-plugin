# -*- coding: utf-8 -*-
"""第七轮。仅保留本机战斗界面已显示的车辆，局内 ID 和数值状态。"""
from __future__ import unicode_literals, division
import time

from .aim_probe import value
from .sanitize import to_unicode

clock = getattr(time, 'perf_counter', None) or time.clock
EVENTS = frozenset(('impact','showDamageFromExplosion','onVehicleHit','onVehicleHealthChanged','onPlayerFeedbackReceived','onDiscreteShotsDone','onVehicleDetected',
                    'onVehicleKilled','onEnemySPGShotReceived','onEquipmentUpdated',
                    'onCombatEquipmentUsed','onPostMortemSwitched','onPeriodChange','onShellsUpdated',
                    'ammo','onCurrentShellChanged','onGunReloadTimeSet','onGunAutoReloadTimeSet',
                    'onNextShellChanged','onShotBlocked','onDebuffStarted','onGunAutoReloadBoostUpdated'))
LIMIT = 120000


class Spatial(object):
    def __init__(self, recorder):
        self.rec = recorder
        self.wallStart = clock()
        self.feedback = None
        self.ids = []
        self.nextFrame = 0
        self.count = 0
        self.until = 0
        self.previous = None
        self.stats = {}
        recorder.trace.update(scene=[], sceneEvents=[], sceneColumns='id x y z yaw pitch roll hp'.split(),
            teams={}, vehicleNames={}, frameIntervalsMs=[], perf=self.stats, sceneDropped=0)

    def bind(self, player, shared):
        arena = player.arena
        self.feedback = getattr(shared,'feedback',None)
        trace = self.rec.trace
        # 重试绑定时复用已完整建立的战场名册。可见性仍在每次采样实时检查。
        if (trace.get('diagnosticRound')==8 and self.ids and trace.get('bounds')
                and len(self.ids)==len(arena.vehicles)
                and len(trace['vehicleNames'])==len(self.ids) and len(trace['teams'])==len(self.ids)
                and all(i in arena.vehicles for i in self.ids)):
            return
        if not hasattr(self,'hp_seen'):
            self.hp_seen=set()
        self.ids = list(arena.vehicles)
        for i,v in arena.vehicles.items():
            if v.get('team') is not None:
                trace['teams'][to_unicode(i)] = int(v['team'])
            hp = getattr(v.get('vehicleType'), 'maxHealth', None)
            if isinstance(hp,(int,float)) and hp>0:
                trace.setdefault('vehicleMaxHp',{})[to_unicode(i)] = int(hp)
            vt = getattr(v.get('vehicleType'),'type',None)
            if getattr(vt,'userString',None):
                trace['vehicleNames'][to_unicode(i)] = to_unicode(vt.userString)[:96]
        try:
            bottom,top=arena.arenaType.boundingBox
            low,high=([float(p[0]),float(p[1])] for p in (bottom,top))
            if all(-50000 < a < b < 50000 for a,b in zip(low,high)):
                trace['bounds']=[low,high]
        except Exception as exc:
            self.rec.issue('bounds',exc)

    def timing(self, kind, begin):
        ms = (clock()-begin)*1000
        item = self.stats.setdefault(kind,[0,0.,0.,0])
        item[0] += 1
        item[1] += ms
        item[2] = max(item[2],ms)
        item[3] += int(ms>2)
        r=self.rec
        timeline=r.trace.get('costTimeline')
        if timeline is not None and len(timeline)<60000:
            try:
                timeline.append([round(r.bw.time()-r.origin,5),kind,round(ms,5)])
            except Exception:
                pass

    def frame_window(self):
        # 每十秒抽样一秒。回调间隔是帧间隔近似，调度延迟也会计入。
        r = self.rec
        if not r.active() or len(r.trace['frameIntervalsMs'])>=30000:
            return
        try:
            now = clock()-self.wallStart if r.trace.get('profile') else r.bw.time()-r.origin
            if self.previous is None:
                self.until = now+1.
            elif now>self.previous:
                r.trace['frameIntervalsMs'].append([round(now,4),round((now-self.previous)*1000,3)])
            if now >= self.until:
                self.previous = None
                r.bw.callback(9.,self.frame_window)
            else:
                self.previous = now
                r.bw.callback(.001,self.frame_window)
        except Exception as exc:
            r.issue('frameIntervals',exc)

    def event(self, name, data, t, idx):
        if name not in EVENTS and not (
                name=='onVehicleFeedbackReceived' and data[0] in ('VEHICLE_HEALTH','VEHICLE_STUN',
                'VEHICLE_ARMOR_PIERCED','VEHICLE_RICOCHET','VEHICLE_HIT','VEHICLE_CRITICAL_HIT','VEHICLE_CRITICAL_HIT_CHASSIS','VEHICLE_CRITICAL_HIT_CHASSIS_PIERCED')) and not (
                name=='onVehicleStateUpdated' and data and data[0] in (2,4,256,524288,16777216)):
            return
        self.capture(t,idx)

    def capture(self,t,idx=None):
        r = self.rec
        trace = r.trace
        scenes = trace['scene']
        if trace.get('profile') in ('baseline','self'):
            return
        if idx is None and t<self.nextFrame:
            return
        if not self.feedback or not self.ids:
            return
        if not scenes or scenes[-1][0]!=t:
            if self.count+len(self.ids)>LIMIT or len(scenes)>=6000:
                trace['sceneDropped']+=1
                return
            self.nextFrame=t+.5
            points=[]
            for i in self.ids:
                try:
                    if i!=r.own and self.feedback.getVehicleProxy(i) is None:
                        if r.impacts:
                            r.impacts.remove(i)
                        continue
                    obj=r.bw.entity(i)
                    if obj is None or not obj.isAlive() or (i!=r.own and not getattr(obj,'isStarted',False)):
                        continue
                    if r.impacts:
                        try:
                            r.impacts.sync(obj,i,t)
                        except Exception as exc:
                            r.issue('impactBind',exc)
                    pos=obj.position
                    if i not in self.hp_seen and isinstance(getattr(obj,'maxHealth',None),(int,float)) and obj.maxHealth>0:
                        self.hp_seen.add(i)
                        trace.setdefault('vehicleMaxHp',{})[to_unicode(i)] = int(obj.maxHealth)
                    row=[i]+[value(v) for v in (pos[0],pos[1],pos[2],obj.yaw,obj.pitch,obj.roll,obj.health)]
                    if None not in row[1:4]:
                        points.append(row)
                except Exception as exc:
                    r.issue('visible',exc)
            self.count+=len(points)
            try:
                fps=value(r.bw.getFPS()[1])
            except Exception:
                fps=None
            scenes.append([t,points,fps])
        if idx is not None:
            trace['sceneEvents'].append([idx,len(scenes)-1])
