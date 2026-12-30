# -*- coding: utf-8 -*-
"""录像对照，四档使用同一开战后 60 秒窗口，只写性能指标。"""
from __future__ import unicode_literals, division
import os
import threading
import json
from datetime import datetime
from .config import atomic_write_text
from .spatial_probe import clock

MODES = ('baseline','self','positions','full')
_session = []


def summary(rows):
    times = sorted(ms for t,ms in rows if ms>0)
    if not times:
        return {}
    return dict(callbackHz=round(len(times)*1000/sum(times),2),
                p95=times[int(.95*(len(times)-1))],p99=times[int(.99*(len(times)-1))],
                maxMs=times[-1],over33=sum(t>1000/30 for t in times),count=len(times))


def begin(bw, worker, identity):
    profile = os.environ.get('LUJI_R7_PROFILE','')
    if profile not in MODES or _session:
        return
    from .aim_probe import start
    data = dict(diagnosticRound=8,profile=profile,complete=False)
    recorder = start(bw,lambda:bool(_session) and _session[1] is data,data)
    _session.extend([recorder,data,worker,identity,clock()])
    timing = []
    def check():
        if not _session or _session[1] is not data:
            return
        try:
            import BattleReplay
            playing = BattleReplay.g_replayCtrl.isPlaying
            if not (playing() if callable(playing) else playing):
                finish()
                return
            arena = bw.player().arena
            if arena.period!=3:
                if timing or clock()-_session[-1]>150:
                    finish()
                else:
                    bw.callback(.1,check)
                return
            now = clock()
            if not timing:
                timing.extend([bw.time(),now,now])
                data['map'] = arena.arenaType.geometryName
                data['startOffset'] = round(timing[0]-recorder.origin,3)
            else:
                rows = data['frameIntervalsMs']
                rows.append([round(now-timing[1],4),round((now-timing[2])*1000,4)])
                timing[2] = now
                elapsed = bw.time()-timing[0]
                if elapsed>=60 or len(rows)>=30000 or now-timing[1]>100:
                    data['elapsed'] = round(elapsed,3)
                    data['complete'] = 60<=elapsed<61 and abs(now-timing[1]-elapsed)<2
                    finish()
                    return
            bw.callback(.001,check)
        except Exception as exc:
            recorder.issue('benchmark',exc)
            if clock()-_session[-1]<120:
                bw.callback(.5,check)
            else:
                finish()
    bw.callback(.5,check)


def finish():
    if not _session:
        return
    recorder,d,worker,aid,started = _session
    del _session[:]
    recorder.close()
    duration = clock()-started
    def write():
        if not aid or not worker.config.get_account_cfg(aid).get('localExport',True):
            return
        metrics = {k:d.get(k) for k in ('profile','diagnosticRound','frameIntervalsMs','perf',
                  'costTimeline','samplePeaks','issues','impactStatus','sceneDropped','dropped','complete',
                  'startOffset','elapsed','map','flightStatus')}
        metrics.update(wallSeconds=round(duration,3),sampleCount=len(d.get('samples',[])),
                       eventCount=len(d.get('events',[])),sceneCount=len(d.get('scene',[])),
                       summary=summary(d['frameIntervalsMs']))
        filename = 'replay-r8-'+d['profile']+'-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json'
        atomic_write_text(os.path.join(worker.config.get_account_dir(aid),'diagnostics',filename),
                          json.dumps(metrics,allow_nan=False))
    threading.Thread(target=write).start()
