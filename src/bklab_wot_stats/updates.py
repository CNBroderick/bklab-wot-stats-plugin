# -*- coding: utf-8 -*-
"""只读取公开版本清单，不携带账号、票据或战绩。"""
from __future__ import unicode_literals

import io
import json
import os
import re
import threading
import time

from . import __version__

CDN = 'https://wot-cdn.ly.run/plugin/'
_VERSION = re.compile(r'^[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}\Z')
_CLIENT = re.compile(r'(?<![0-9])([0-9]+(?:\.[0-9]+){3})(?![.0-9])')


def client_version(value):
    match = _CLIENT.search(value or '')
    if not match:
        with io.open('version.xml', encoding='utf-8') as f:
            tag = re.search(r'<version>([^<]+)</version>', f.read(8192))
        match = tag and _CLIENT.search(tag.group(1))
    return match.group(1) if match else ''


def fetch_manifest():
    # 与战绩上报分开，禁止重定向，不执行下载的内容。
    import subprocess
    tool = os.path.join(os.environ.get('SystemRoot', 'C:\\Windows'), 'System32', 'curl.exe')
    cmd = [tool, '-q', '-fsS', '--max-time', '8', '--max-filesize', '16384', CDN + 'latest.json']
    proc = subprocess.Popen([x.encode('ascii') for x in cmd], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=0x08000000)
    data, _ = proc.communicate()
    if proc.returncode or len(data) > 16384:
        raise IOError('version manifest unavailable')
    return json.loads(data.decode('utf-8'))


def available(manifest, client, current=__version__):
    version = manifest.get('version')
    if not client or manifest.get('wotVersion') != client or not version or not _VERSION.match(version):
        return None
    # 稳定版清单仍只接受三段数字，同号正式版高于 RC。
    core, _, rc = current.partition('-rc')
    if not _VERSION.match(core) or (current != core and not re.match(r'^[1-9][0-9]*\Z', rc)):
        return None
    if tuple(map(int, version.split('.'))) + (True,) <= tuple(map(int, core.split('.'))) + (not rc,):
        return None
    # 只允许固定发布域名、文件名与版本匹配的下载地址。
    base = CDN + 'releases/bklab.wot.stats_' + version
    mod = base + '.wotmod'
    if manifest.get('downloadUrl') != mod:
        return None
    result = {'version': version, 'mod': mod}
    wbp = base + '_' + client + '.wbp'
    if (manifest.get('wbp') or {}).get('downloadUrl') == wbp:
        result['wbp'] = wbp
    return result


class UpdateChecker(object):
    def __init__(self, fetch=fetch_manifest):
        self.fetch = fetch
        self.worker = None
        self.next_check = 0
        self.result = None
        self.notified = None

    def check(self, game_version):
        if self.worker and self.worker.is_alive():
            return
        if time.time() < self.next_check:
            return
        self.next_check = time.time() + 900
        self.worker = threading.Thread(target=self._load, args=(game_version,))
        self.worker.daemon = True
        self.worker.start()

    def _load(self, game_version):
        try:
            client = client_version(game_version)
            if client:
                self.result = available(self.fetch(), client)
                self.next_check = time.time() + 21600
        except Exception:
            # 更新服务离线时不影响导出，下次回车库再试。
            return

    def take_notice(self):
        if not self.result or self.result['version'] == self.notified:
            return None
        self.notified = self.result['version']
        return self.result
