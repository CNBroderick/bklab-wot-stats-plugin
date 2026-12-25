# -*- coding: utf-8 -*-
"""按账号保存未结算战斗。独立写入线程不随导出队列暂停。"""
from __future__ import unicode_literals

import io
import json
import os
import threading
import time

try:
    import Queue as queue
except ImportError:
    import queue

from .config import atomic_write_text
from .sanitize import to_unicode


def arena_key(value):
    text = to_unicode(value or '')
    if text.isdigit() and len(text) <= 20 and text[0] != '0' and all('0' <= c <= '9' for c in text):
        return text
    return ''


class Settlements(object):
    def __init__(self, config, log):
        self.config = config
        self.log = log
        self.jobs = queue.Queue()
        self.worker = None
        self.snapshots = {}
        self.errors = set()
        self.retry = {}
        self.busy = None

    def start(self):
        self.worker = threading.Thread(target=self._run)
        self.worker.daemon = True
        self.worker.start()

    def stop(self, timeout):
        if self.worker:
            self.jobs.put(None)
            self.worker.join(timeout)

    def pending(self, aid):
        return self.snapshots.get(aid, ({}, ()))[0]

    def completed(self, aid, arena):
        return arena in self.snapshots.get(aid, ({}, ()))[1]

    def track(self, aid, arena=None):
        # 空 ID 只加载本账号的历史队列
        key = arena_key(arena)
        if aid and (arena is None or key):
            self.jobs.put((aid, key, False, int(time.time())))

    def finish(self, aid, arena):
        if self.worker:
            self.jobs.put((aid, arena, True, 0))

    def _run(self):
        while True:
            item = self.jobs.get()
            try:
                if item is None:
                    return
                self._apply(*item)
            except Exception as exc:
                self.errors.add(item[0])
                self.log('settlement queue error: {0}'.format(type(exc).__name__))
            finally:
                self.jobs.task_done()

    def _apply(self, aid, key, done, stamp):
        self.config.initialize()
        path = os.path.join(self.config.get_account_dir(aid), 'pending_results.json')
        if aid not in self.snapshots:
            source = path if os.path.isfile(path) else path + '.tmp'
            data = {}
            if os.path.isfile(source):
                with io.open(source, encoding='utf-8') as f:
                    data = json.load(f)
                if data.get('accountId') != aid:
                    raise ValueError('wrong account')
            self.snapshots[aid] = (data.get('pending', {}), data.get('recent', []))
        pending, recent = self.snapshots[aid]
        cfg = self.config.get_account_cfg(aid)
        if not (cfg.get('localExport', True) or cfg.get('cloudUpload')) and key not in pending:
            return
        pending = dict(pending)
        if key and key not in recent:
            if done:
                pending.pop(key, None)
                recent = (list(recent) + [key])[-128:]
            elif key not in pending:
                pending[key] = stamp
            elif aid not in self.errors:
                return
        elif aid not in self.errors:
            return
        # 原子发布只读快照。写盘异常时仍可在本次会话继续追踪。
        self.snapshots[aid] = (pending, recent)
        atomic_write_text(path, json.dumps(dict(accountId=aid, pending=pending, recent=recent)))
        self.errors.discard(aid)

    def next_request(self, aid, skip, now):
        if self.busy and self.busy[2] > now:
            return None
        self.busy = None
        pending = self.pending(aid)
        for key in list(self.retry):
            if key[0] == aid and key[1] not in pending:
                del self.retry[key]
        for arena in sorted(pending, key=pending.get):
            key = (aid, arena)
            due, delay = self.retry.get(key, (0, 5))
            if arena in skip or now < due:
                continue
            # 未结束、冷却和丢失回调均保留 ID，旧场次降低重试频率。
            interval = max(delay, 1800) if now - pending[arena] > 86400 else delay
            self.retry[key] = (now + interval, min(120, delay * 2))
            self.busy = (aid, arena, now + 15)
            return self.busy

    def release(self, request):
        if self.busy is request:
            self.busy = None
