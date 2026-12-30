# -*- coding: utf-8 -*-
"""战后诊断，订阅可见车辆的命中特效，只保留本车参与的本地碰撞信息。"""
from __future__ import unicode_literals, division
from .aim_probe import value
from .sanitize import to_unicode, integer_types
from .spatial_probe import clock


def vec(p):
    return [value(p[i]) for i in range(3)]


def decode(entity, raw, round7=False):
    from VehicleEffects import DamageFromShotDecoder as decoder
    component = entity.appearance.collisions
    if component is None:
        return []
    result = []
    started = clock()
    for hp in decoder.parseHitPoints(raw[:8], component):
        point = vec(hp.matrix.translation)
        direction = vec(hp.matrix.applyToAxis(2))
        data = dict(part=to_unicode(hp.componentName), component=int(hp.componentIdx),
                    dynamic=bool(hp.isDynCollision), local=point, direction=direction,
                    effect=value(hp.hitEffectCode), shellType=value(hp.shellType),
                    caliber=value(hp.caliber), hitType=value(hp.hitType))
        try:
            data['normal'] = vec(hp.normal)
            data['incidenceCos'] = round(abs(sum(a*b for a,b in zip(data['normal'],direction))),5)
        except Exception:
            pass
        # 客户端返回的第四项尚待验证，不将其声明为真实材料或装甲厚度。
        if round7:
            try:
                if clock()-started < .0015:
                    from .flight_probe import material_at
                    material_at(entity,hp,data)
                else:
                    data['materialState']='budget'
            except Exception as exc:
                data['materialState']=type(exc).__name__
        elif not hp.isDynCollision:
            try:
                hit = component.collideLocalPoint(hp.componentIdx,hp.matrix.translation,0.025)
                if 0 <= hit[0] <= 0.025 and isinstance(hit[3],integer_types):
                    data['surfaceCode'] = int(hit[3])
                    data['surfaceDistance'] = value(hit[0])
                    part = getattr(entity.typeDescriptor,data['part'].lower(),None)
                    mats = getattr(part,'materials',None)
                    if mats is not None and 0 <= hit[3] < 4096:
                        mat = mats[hit[3]]
                        data['candidateArmor'] = value(getattr(mat,'armor',None))
            except Exception as exc:
                data['surfaceIssue'] = type(exc).__name__
        result.append(data)
    return result


class ImpactProbe(object):
    def __init__(self, recorder):
        self.rec = recorder
        self.listeners = {}
        self.trace = recorder.trace
        self.trace.update(impactStatus={'bound':0,'calls':0,'points':0},costTimeline=[])
        self.nextBind = {}

    def sync(self, obj, vid, now):
        old = self.listeners.get(vid)
        if old and old[0]==id(obj):
            return
        if self.nextBind.get(vid,-1)>now:
            return
        self.nextBind[vid]=now+2
        if old:
            self.remove(vid)
        event = obj.events.onShowDamageFromShot
        def receive(attacker, hitPoints, effectsIndex, factor, shield, *args):
            r=self.rec
            if not r.active() or (attacker!=r.own and vid!=r.own):
                return
            begin=clock()
            try:
                live=r.bw.entity(vid)
                if live is None or (vid!=r.own and (not r.space.feedback or r.space.feedback.getVehicleProxy(vid) is None)):
                    return
                status=self.trace['impactStatus']
                status['calls']+=1
                data=dict(victim=vid,attacker=attacker,effectIndex=value(effectsIndex),
                          factor=value(factor),shield=bool(shield),points=[])
                try:
                    data['points']=decode(live,hitPoints,self.trace.get('diagnosticRound') in (7,8))
                    status['points']+=len(data['points'])
                except Exception as exc:
                    data['decodeIssue']=type(exc).__name__
                r.emit('impact',data)
            except Exception as exc:
                r.issue('impact',exc)
            finally:
                r.space.timing('impact',begin)
        event += receive
        self.listeners[vid]=(id(obj),event,receive)
        self.trace['impactStatus']['bound']+=1

    def remove(self,vid):
        old=self.listeners.pop(vid,None)
        if old:
            try:
                _,event,fn=old
                event-=fn
            except Exception:
                pass
        self.nextBind.pop(vid,None)

    def close(self):
        for vid in list(self.listeners):
            self.remove(vid)
