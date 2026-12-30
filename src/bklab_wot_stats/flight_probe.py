# -*- coding: utf-8 -*-
"""仅在本车参与的战斗事件上保留本地诊断证据。"""
from __future__ import unicode_literals, division
from .aim_probe import value
from .spatial_probe import clock


def vector(p):
    return [value(p[i]) for i in range(3)]


def material_at(entity, hp, data):
    """在部件法线和弹道上各投一条短线，拒绝其他部件、偏移和多解。"""
    import Math
    idx = int(hp.componentIdx)
    if hp.isDynCollision or idx not in (0, 1, 2, 3):
        data['materialState'] = 'unsupportedComponent'
        return
    col = entity.appearance.collisions
    model = getattr(entity.appearance, 'compoundModel', None) or entity.model
    node = model.node(hp.componentName)
    if node is None:
        data['materialState'] = 'noNode'
        return
    transform = Math.Matrix(node)
    point = transform.applyPoint(hp.matrix.translation)
    data['worldPoint'] = vector(point)
    rays = data['materialRays'] = []
    for axis in (hp.normal, hp.matrix.applyToAxis(2)):
        delta = transform.applyVector(axis)
        delta.normalise()
        # 先从表面外侧沿法线向内，再沿入射方向，均以命中点为中心。
        if not rays:
            delta = -delta
        half = .04
        hits = col.collideAllWorld(point-delta*half, point+delta*half) or ()
        rows = []
        for dist, cosine, kind, part in hits[:12]:
            if part != idx or abs(dist-half) > .006:
                continue
            mat = entity.getMatinfo(part, kind)
            rows.append(dict(kind=int(kind), offset=value(dist-half), cosine=value(cosine),
                             armor=value(getattr(mat,'armor',None)),
                             damageFactor=value(getattr(mat,'vehicleDamageFactor',None))))
        rays.append(rows)
    keys = [set((h['kind'],h['armor']) for h in ray) for ray in rays]
    data['materialState'] = 'noMatch' if not any(keys) else 'ambiguous'
    if len(keys[0]) == 1 and keys[0] == keys[1]:
        kind, armor = next(iter(keys[0]))
        if armor is not None and armor > 0:
            data.update(materialState='twoRaysAgree', materialKind=kind, candidateArmor=armor)


class FlightLog(object):
    """临时监听原始回调。原方法只调用一次，保留返回值和异常。"""
    def __init__(self, rec):
        self.rec = rec
        self.bound = []
        self.ids = set()
        self.status = rec.trace['flightStatus'] = {}

    def attach(self, cls, key):
        if key in self.status:
            return
        original = getattr(cls, key)
        slot = [self]
        def observe(obj, *args, **kw):
            probe = slot[0]
            if probe is not None:
                try:
                    probe.record(key, obj, args, kw)
                except Exception as exc:
                    probe.rec.issue(key, exc)
            return original(obj, *args, **kw)
        setattr(cls, key, observe)
        self.bound.append((cls,key,original,observe,slot))
        self.status[key] = 0

    def bind(self, player):
        from Vehicle import Vehicle
        for cls,key in ((type(player),'showTracer'),(type(player),'stopTracer'),
                        (type(player),'explodeProjectile'),(Vehicle,'showDamageFromExplosion'),
                        (Vehicle,'showDamageFromShot')):
            try:
                self.attach(cls,key)
            except Exception as exc:
                self.rec.issue(key,exc)

    def record(self, key, obj, args, kw):
        r = self.rec
        if not r.active():
            return
        def arg(i, name):
            return args[i] if i<len(args) else kw.get(name)
        if key == 'showTracer':
            if arg(0,'shooterID') != r.own:
                return
            sid = int(arg(1,'shotID'))
            if len(self.ids) >= 4096 and sid not in self.ids:
                return
            self.ids.add(sid)
        elif key in ('stopTracer','explodeProjectile'):
            sid = int(arg(0,'shotID'))
            if sid not in self.ids:
                return
        else:
            attacker = arg(0,'attackerID')
            if obj.id != r.own and (attacker != r.own or not r.space.feedback or
                                   r.space.feedback.getVehicleProxy(obj.id) is None):
                return
        start = clock()
        try:
            if key == 'showTracer':
                d = dict(id=sid, ricochet=bool(arg(2,'isRicochet')), effects=value(arg(3,'effectsIndex')),
                         shellType=value(arg(5,'shellTypeIdx')), caliber=value(arg(6,'shellCaliber')),
                         muzzle=vector(arg(7,'refStartPoint')), velocity=vector(arg(8,'velocity')),
                         gravity=value(arg(9,'gravity')),gun=value(arg(11,'gunIndex')))
            elif key in ('stopTracer','explodeProjectile'):
                p = arg(1 if key=='stopTracer' else 6,'endPoint')
                d = dict(id=sid, end=vector(p) if p is not None else None)
                if key=='explodeProjectile':
                    d.update(material=value(arg(3,'effectMaterialIndex')),speed=value(arg(8,'speed')))
            else:
                direct = key == 'showDamageFromShot'
                d = dict(victim=int(obj.id),attacker=int(attacker or 0),effects=value(arg(2,'effectsIndex')),
                         damage=value(arg(4 if direct else 3,'damage')))
                if not direct:
                    d['center'] = vector(arg(1,'center'))
            r.emit(key,d)
            self.status[key] += 1
        finally:
            r.space.timing('flight',start)

    def close(self):
        for cls,key,original,observe,slot in self.bound:
            slot[0] = None
            try:
                if getattr(cls,key) == observe or getattr(getattr(cls,key),'im_func',None) is observe:
                    setattr(cls,key,getattr(original,'im_func',original))
            except Exception as exc:
                self.rec.issue('detach',exc)
        self.bound = []
