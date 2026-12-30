# -*- coding: utf-8 -*-
"""仅记录自车、当前瞄准目标和战斗界面反馈，使用局内实体编号。"""
from __future__ import unicode_literals
from .aim_probe import value
from .spatial_probe import Spatial, clock
from .sanitize import integer_types, to_unicode

POSE = ('time x y z yaw pitch roll hp maxHp stunUntil onFire turretYaw gunPitch '
        'turretRate muzzleX muzzleY muzzleZ velocityX velocityY velocityZ shell ammo clip '
        'target targetType targetHp targetRange targetYaw targetPitch targetRoll '
        'gear locked serverTime').split()
EXTRA = ('getDamage getAttackReasonID getSecondaryAttackReasonID getShellType isShellGold '
         'isBurst isFire isRam isShot getCritsCount getTargetsAmount isDirect isVisible '
         'getAttackerMechanicShotMode isRoleAction').split()


def numeric(x, depth=0):
    if isinstance(x, integer_types):
        return int(x)
    if isinstance(x, float):
        return value(x)
    if depth < 2 and isinstance(x, (list, tuple)):
        return [numeric(v, depth+1) for v in x[:12]]
    return None


def fields(obj, names):
    result = {}
    for name in names:
        try:
            attr = getattr(obj, name, None)
            v = numeric(attr() if callable(attr) else attr)
            if v is not None:
                result[name] = v
        except Exception:
            pass
    return result


class Recorder(object):
    def __init__(self, bw, active, trace, origin):
        self.bw, self.active, self.trace, self.origin = bw, active, trace, origin
        self.hooks, self.codes = {}, {}
        self.ammo = None
        self.probe = None
        if trace.get('diagnosticRound') == 8:
            from .round8 import Probe
            self.probe = Probe(trace)
        self.space = Spatial(self)
        self.impacts = None
        self.flight = None
        if trace.get('diagnosticRound') in (6,7,8):
            trace.setdefault('costTimeline',[])
        if trace.get('diagnosticRound') in (6,7,8) and trace.get('profile','full')=='full':
            from .impact_probe import ImpactProbe
            self.impacts=ImpactProbe(self)
            if trace.get('diagnosticRound') in (7,8):
                from .flight_probe import FlightLog
                self.flight = FlightLog(self)
        self.retry = 0
        self.last = None
        trace.update(events=[], pose=[], poseColumns=POSE, channels=[], issues={}, dropped=0)
        try:
            from gui.battle_control.battle_constants import FEEDBACK_EVENT_ID as ids
            for key in dir(ids):
                if key.isupper() and isinstance(getattr(ids,key), integer_types):
                    self.codes[getattr(ids,key)] = to_unicode(key)
        except Exception:
            pass

    def issue(self, channel, exc):
        key = channel + '.' + type(exc).__name__
        self.trace['issues'][key] = self.trace['issues'].get(key, 0)+1

    def emit(self, channel, data):
        if len(self.trace['events']) >= 30000:
            self.trace['dropped'] += 1
            return
        t = value(self.bw.time()-self.origin)
        self.trace['events'].append([t,channel,data])
        try:
            self.space.event(channel,data,t,len(self.trace['events'])-1)
        except Exception as exc:
            self.issue('eventScene',exc)

    def handle(self, name, args):
        if self.probe and name=='onVehicleStateUpdated' and len(args)>1 and args[0] in (2,256,524288):
            self.emit(name,self.probe.state(args))
        elif name in ('onEquipmentUpdated','onEquipmentAdded') and len(args)>1:
            item = args[1]
            data = fields(item,'getQuantity getPrevQuantity getStage getPrevStage getTimeRemaining getTotalTime isInCooldown isReady'.split())
            data['id'] = numeric(args[0])
            if item is not None:
                try:
                    desc = item.getDescriptor()
                    data['name'] = to_unicode(desc.name)[:80]
                    data['title'] = to_unicode(getattr(desc,'userString',''))[:80]
                except Exception as exc:
                    self.issue('equipmentName',exc)
            self.emit(name,data)
        elif name in ('onPlayerFeedbackReceived','onVehicleDetected'):
            for e in (args[0] if name=='onPlayerFeedbackReceived' else args[:1]):
                data = fields(e, ['getType','getTargetID','getCount','getBattleEventType','getRole'])
                data['label'] = self.codes.get(data.get('getType'))
                data.update(fields(e.getExtra(), EXTRA))
                self.emit(name, data)
        elif name == 'onPlayerSummaryFeedbackReceived':
            for e in args:
                for event in (e if isinstance(e,list) else [e]):
                    self.emit(name, fields(event, ['getTotalDamage','getTotalAssistDamage',
                                                  'getTotalBlockedDamage','getTotalStunDamage']))
        elif name == 'onVehicleFeedbackReceived':
            code = self.codes.get(args[0], '')
            if args[1] == self.own or any(k in code for k in ('HIT','HEALTH','STUN','RICOCHET','PIERCE')):
                self.emit(name,[code,numeric(args)])
        else:
            self.emit(name,numeric(args))

    def listen(self, source, name):
        if name in self.hooks:
            return
        def receive(*args, **kwargs):
            try:
                if self.active():
                    begin=clock()
                    try:
                        self.handle(name,args)
                    finally:
                        self.space.timing('event',begin)
            except Exception as exc:
                self.issue(name,exc)
        try:
            event = getattr(source,name)
            event += receive
            self.hooks[name] = event, receive
            self.trace['channels'].append(name)
        except Exception as exc:
            self.issue(name,exc)

    def close(self):
        for event, handler in self.hooks.values():
            try:
                event -= handler
            except Exception:
                pass
        if self.flight:
            self.flight.close()
        if self.impacts:
            self.impacts.close()
        self.hooks.clear()
        self.space.feedback = None
        self.ammo = None

    def bind(self, player):
        self.own = player.playerVehicleID
        shared = player.guiSessionProvider.shared
        self.ammo = getattr(shared,'ammo',None)
        try:
            self.space.bind(player,shared)
        except Exception as exc:
            self.issue('sceneBind',exc)
        if self.flight:
            try:
                self.flight.bind(player)
            except Exception as exc:
                self.issue('flightBind',exc)
        if self.impacts:
            for channel in ('onVehicleHit','onVehicleHealthChanged'):
                self.listen(player.arena,channel)
        for source, names in (
            (getattr(shared,'feedback',None), 'onPlayerFeedbackReceived onPlayerSummaryFeedbackReceived '
             'onVehicleFeedbackReceived onVehicleDetected onDiscreteShotsDone onEnemySPGShotReceived'),
            (self.ammo,'onShellsUpdated onNextShellChanged onCurrentShellChanged onGunReloadTimeSet '
             'onGunAutoReloadTimeSet onGunAutoReloadBoostUpdated onShotBlocked onDebuffStarted'),
            (getattr(shared,'vehicleState',None),'onVehicleStateUpdated onPostMortemSwitched'),
            (getattr(shared,'equipments',None),'onEquipmentAdded onEquipmentUpdated onCombatEquipmentUsed'),
            (player.arena,'onVehicleKilled onPeriodChange')):
            if source is not None:
                for name in names.split():
                    self.listen(source,name)
        self.trace['selfEntity'] = numeric(self.own)
        self.trace['map'] = to_unicode(getattr(player.arena.arenaType,'geometryName',''))[:80]
        if (self.probe and self.trace.get('vehicleTypes') and
                len(self.trace['vehicleTypes'])==len(player.arena.vehicles) and
                all(to_unicode(i) in self.trace['vehicleTypes'] for i in player.arena.vehicles)):
            return
        self.trace['vehicleTypes'] = {to_unicode(i): numeric(v['vehicleType'].type.compactDescr)
            for i,v in player.arena.vehicles.items() if v.get('vehicleType') is not None}

    def frame(self, player, own, t):
        if self.trace.get('profile')!='self' and t >= self.retry and self.retry < 90:
            self.retry = t + (15 if self.hooks and self.space.ids and self.ammo else 5)
            try:
                self.bind(player)
            except Exception as exc:
                self.issue('bind',exc)
        if len(self.trace['pose']) >= 24000:
            return
        if self.probe:
            self.probe.mark('bind')
            try:
                self.probe.sample(player, own, t)
            except Exception as exc:
                self.issue('mechanics',exc)
            self.probe.mark('mechanics')
        try:
            self.space.capture(value(t))
        except Exception as exc:
            self.issue('scene',exc)
        if self.probe:
            self.probe.mark('scene')
        rot = player.gunRotator
        pos = own.position
        row = [t,pos[0],pos[1],pos[2]]
        row.extend(getattr(own,k,None) for k in ('yaw','pitch','roll','health','maxHealth','stunInfo','isOnFire'))
        row.extend(getattr(rot,k,None) for k in ('turretYaw','gunPitch','turretRotationSpeed'))
        try:
            a,b = rot.getCurShotPosition()
            shot = [a[0],a[1],a[2],b[0],b[1],b[2]]
        except Exception as exc:
            self.issue('muzzle',exc)
            shot = [None]*6
        row.extend(shot)
        if self.probe:
            self.probe.mark('poseMuzzle')
        ammo = [None]*3
        if self.ammo is not None:
            try:
                shell = self.ammo.getCurrentShellCD()
                total,clip = self.ammo.getCurrentShells()
                ammo = [shell,total,clip]
                if ammo != self.last:
                    self.emit('ammo',numeric(ammo))
                    self.last = ammo
            except Exception as exc:
                self.issue('ammo',exc)
        row.extend(ammo)
        if self.probe:
            self.probe.mark('ammo')
        focus = [None]*7
        try:
            target = self.bw.target()
            if target is not None and getattr(target,'isStarted',False) and hasattr(target,'typeDescriptor'):
                focus = [target.id, target.typeDescriptor.type.compactDescr, target.health,
                         (pos-target.position).length,target.yaw,target.pitch,target.roll]
        except Exception as exc:
            self.issue('focus',exc)
        row.extend(focus)
        row.extend((getattr(player,'ownVehicleGear',None),getattr(player,'isGunLocked',None),self.bw.serverTime()))
        self.trace['pose'].append([value(v) for v in row])
