# -*- coding: utf-8 -*-
"""自车战斗与 Ares 本地诊断。只读取客户端已有状态，不调用会改变瞄准状态的计算方法。"""
from __future__ import unicode_literals, division
import math

ARES = frozenset((22305, 36129, 23073, 22049, 69921))
COLUMNS = 'time angle ideal heat autoFactor speed yawRate lastShot aimTime mult turretRate'.split()


def value(n):
    try:
        x = float(n)
        if not math.isnan(x) and not math.isinf(x):
            return round(x, 8)
    except (TypeError, ValueError):
        pass
    return None


def start(bw, active, trace):
    from .battle_probe import Recorder, clock
    try:
        from items.vehicle_mechanics_types import VehicleMechanicKeys as keys
        from vehicles.mechanics.mechanic_helpers import getPlayerVehicleMechanicComponent as component
    except ImportError:
        trace['mechanicsUnavailable'] = True
    origin = bw.time()
    recorder = Recorder(bw, active, trace, origin)
    rows = trace['samples'] = []
    trace['columns'] = COLUMNS

    def tick():
        if not active() or len(rows) >= 24000:
            return
        begin = clock()
        now = bw.time()
        if recorder.probe:
            recorder.probe.begin(begin, now-origin)
        try:
            player = bw.player()
            descr = player.vehicleTypeDescriptor
            cd = int(descr.type.compactDescr)
            if player.isObserver():
                if not rows and now-origin < 90:
                    bw.callback(0.5, tick)
                return
            if 'vehicle' not in trace:
                trace.update(vehicle=cd, isAres=cd in ARES, gun=value(getattr(descr.gun, 'compactDescr', None)),
                             baseAngle=value(descr.gun.shotDispersionAngle))
                trace['shells'] = []
                try:
                    for shot in descr.gun.shots:
                        shell = shot.shell
                        trace['shells'].append(dict(id=value(shell.compactDescr),
                            caliber=value(shell.caliber), damage=value(shell.armorDamage[0]),
                            speed=value(shot.speed), penetration=[value(x) for x in shot.piercingPower]))
                except Exception as exc:
                    recorder.issue('shells',exc)
                try:
                    trace['standardDamage'] = value(descr.gun.shots[0].shell.armorDamage[0])
                except Exception:
                    pass
            if trace['vehicle'] != cd:
                return
            own = player.getVehicleAttached()
            if not own or not own.isPlayerVehicle or not own.isAlive():
                if not rows and now-origin < 90:
                    bw.callback(0.5, tick)
                return
            try:
                if recorder.probe:
                    recorder.probe.mark('vehicle')
                recorder.frame(player, own, now-origin)
            except Exception as exc:
                recorder.issue('frame',exc)
            if recorder.probe:
                recorder.probe.mark('focusEncode')
            try:
                angles = player.gunRotator.getCurShotDispersionAngles()
                angles = (angles[0], angles[1])
            except Exception as exc:
                recorder.issue('angles',exc)
                angles = (None, None)
            try:
                speed, yaw = player.getOwnVehicleSpeeds(True)
            except Exception as exc:
                recorder.issue('speed',exc)
                speed = yaw = None
            aim = getattr(player, '_PlayerAvatar__dispersionInfo', None)
            heat = factor = last = None
            if cd in ARES:
                try:
                    heat = component(keys.TEMPERATURE_GUN).getMechanicState().currentTemperature
                except Exception as exc:
                    trace['heatIssue'] = type(exc).__name__
                try:
                    ctrl = component(keys.AUTO_SHOOT_GUN)
                    factor = ctrl.getDispersionState().getCurrentDispersionFactor()
                    stamp = getattr(ctrl.shootingEvents, '_AutoShootingEvents__lastDiscreteShotTime', None)
                    if stamp and origin <= stamp <= now:
                        last = stamp-origin
                except Exception as exc:
                    trace['autoIssue'] = type(exc).__name__
            rows.append([value(x) for x in (now-origin, angles[0], angles[1], heat, factor,
                         speed, yaw, last, aim[5] if aim else None, aim[0] if aim else None,
                         getattr(player.gunRotator, '_VehicleGunRotator__turretRotationSpeed', None))])
            delay = .05
            if (trace.get('previewSchema') or trace.get('profile')) and clock()-begin > .002:
                delay = .10
                trace['slowSamples'] = trace.get('slowSamples',0)+1
            bw.callback(delay, tick)
        except Exception as exc:
            trace['retryIssue'] = type(exc).__name__
            trace['retries'] = trace.get('retries', 0)+1
            if trace['retries'] <= 90:
                bw.callback(0.5, tick)
        finally:
            if recorder.probe:
                recorder.probe.finish()
            recorder.space.timing('sample',begin)
    if not trace.get('profile') and hasattr(bw,'getFPS'):
        bw.callback(3.,recorder.space.frame_window)
    if trace.get('profile')!='baseline':
        bw.callback(1.0, tick)
    return recorder


def cycles(rows):
    # 仅比较已观测到的静止、冷炮起手、连续射击并完全恢复的循环。
    shots, result = [], []
    prev = None
    last = None
    valid = True
    hot = False
    for row in rows:
        t, angle, ideal, heat, factor, speed, yaw, stamp = row[:8]
        if stamp is not None and stamp != last:
            last = stamp
            if not shots:
                valid = bool(prev and prev[3] == 0 and prev[1] and prev[2] and prev[1] <= 1.03*prev[2])
                hot = False
            if not prev or not prev[1] or not 0 <= stamp-prev[0] <= 0.15 or (shots and stamp-shots[-1][0] > 0.5):
                valid = False
            shots.append((stamp, prev[1] if prev else None))
        if shots:
            if ((len(row)>10 and row[10] is not None and abs(row[10]) > 0.01) or None in row[:7] or abs(speed) > 0.05 or abs(yaw) > 0.01 or
                    (prev and t-prev[0] > 0.2)):
                valid = False
            hot = hot or bool(heat and heat > 0)
            if hot and heat == 0 and angle and ideal and angle <= 1.03*ideal and t-last > 1:
                duration = t-shots[0][0]
                if valid and 1 <= len(shots) <= 20 and duration > 2:
                    result.append(dict(start=shots[0][0], rounds=len(shots), cycle=round(duration,3),
                                       rest=round(t-last,3), maxAngle=max(x[1] for x in shots),
                                       rpm=round(60*len(shots)/duration,3)))
                shots = []
        prev = row
    return result


def analyze(trace):
    trials = trace['cycles'] = cycles(trace['samples'])
    damage = trace.get('standardDamage')
    trace['method'] = '静止冷炮至回冷，取射前客户端散布角，比较散布半径不超过目标半径的实测循环。基础弹全穿假设。'
    table = trace['distance10m'] = []
    for distance in range(10, 501, 10):
        for radius in (0.5, 1.0, 1.5):
            fits = [i for i,c in enumerate(trials) if 0 < c['maxAngle'] < 1 and
                    math.tan(c['maxAngle'])*distance <= radius]
            best = max(fits, key=lambda i: trials[i]['rpm']) if fits else None
            table.append(dict(meters=distance, radius=radius, cycleIndex=best,
                         nominalDpm=round(trials[best]['rpm']*damage,1) if best is not None and damage else None))
