# -*- coding: utf-8 -*-
"""
打包 .wotmod（ZIP_STORED 不压缩），并生成 SHA-256 与 plugin/latest.json。
在 CI 中使用 Python 2.7 运行以生成游戏客户端可直接加载的 .pyc 字节码。
"""
from __future__ import print_function

import hashlib
import io
import json
import os
import py_compile
import re
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
DEFAULT_VERSION = ET.parse(os.path.join(ROOT, 'meta.xml')).findtext('version').strip()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def install_local(package, folder, digest):
    target = os.path.join(folder, os.path.basename(package))
    if os.path.isfile(target) and sha256_file(target) == digest:
        print('[install] already up to date')
        return
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=u'bklab.wot.stats_', suffix=u'.tmp')
    os.close(fd)
    try:
        shutil.copyfile(package, tmp)
        if sha256_file(tmp) != digest:
            raise IOError('Staged plugin checksum mismatch')
        if os.name == 'nt':
            # Standalone build Python only. The embedded game runtime needs no ctypes.
            import ctypes
            if not ctypes.windll.kernel32.MoveFileExW(tmp, target, 1):
                raise ctypes.WinError()
        else:
            os.rename(tmp, target)
        if sha256_file(target) != digest:
            raise IOError('Installed plugin checksum mismatch')
        print('[install] verified ' + os.path.basename(package))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# 固定的履迹包标识，升级版本时保持不变。
WBP_ID = 'B51B3292073D48D486E5CAC76EB921A3'


def build_wbp(package, version, client):
    if not re.match(r'^\d+\.\d+\.\d+(?:-rc[1-9]\d*)?\Z', version) or not re.match(r'^\d+(?:\.\d+){3}\Z', client):
        raise ValueError('Invalid mod or client version')
    mod = 'bklab.wot.stats_{0}.wotmod'.format(version)
    if os.path.basename(package) != mod:
        raise ValueError('Unexpected mod filename')
    name = 'bklab.wot.stats_{0}_{1}.wbp'.format(version, client)
    path = os.path.join(os.path.dirname(package), name)
    xml = u"""<?xml version="1.0" encoding="gb2312"?>
<Package>
  <ID>{0}</ID>
  <Name>履迹战绩助手 v{1}</Name>
  <Version>{2}</Version>
  <Author>Broderick</Author>
  <Url><![CDATA[https://wot.ly.run/]]></Url>
  <Summary><![CDATA[每场结算后自动保存战绩，默认仅存本机。按战车和地图看胜率、均伤，还能按场均净收益找出最赚银币的车。
也可以让能读取本地文件的 AI 帮你复盘：“扫描我的战绩文件夹，看看哪一场打出的伤害最高，哪一场净赚的银币最多？我当时开的分别是哪辆坦克？”
在车库通知中心点履迹的“打开目录”，到 https://wot.ly.run/import 导入账号文件夹即可分析，无需登录。也可在游戏内开启云端同步和一键登录。]]></Summary>
  <EscapePath>
    <File Name="mods\\{2}\\{3}"/>
  </EscapePath>
  <KeepPath></KeepPath>
  <FileList></FileList>
</Package>
""".format(WBP_ID, version, client, mod)
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(package, 'Files/' + mod)
        zf.write(os.path.join(ROOT, 'scripts', 'wbpimg.jpg'), 'wbpimg.jpg')
        zf.writestr('wbpinfo', xml.replace('\n', '\r\n').encode('gb2312'))
    digest = sha256_file(path)
    print('[build] {0} sha256={1}'.format(name, digest))
    return {'fileName': name, 'sha256': digest, 'size': os.path.getsize(path),
            'downloadUrl': 'https://wot-cdn.ly.run/plugin/releases/' + name}


def build(version=DEFAULT_VERSION, wot_version='1.x.x.x', install=True):
    setting = os.path.join(ROOT, 'install-dir.local.txt')
    if '-rc' in version and '--preview' not in sys.argv:
        raise ValueError('Release candidates require --preview')
    if version != DEFAULT_VERSION:
        raise ValueError('Version must match meta.xml')
    folder = None
    if os.path.isfile(setting):
        if sys.version_info[:2] != (2, 7):
            raise RuntimeError('Local installation requires Python 2.7')
        with io.open(setting, encoding='utf-8-sig') as f:
            folder = os.path.normpath(f.read().strip())
        if (not os.path.isabs(folder) or not os.path.isdir(folder) or
                os.path.basename(os.path.dirname(folder)).lower() != 'mods'):
            raise ValueError('Expected an existing absolute mods/<version> directory')
        if wot_version == '1.x.x.x':
            wot_version = os.path.basename(folder)
        if wot_version != os.path.basename(folder):
            raise ValueError('Client version differs from install-dir.local.txt')
    if wot_version == '1.x.x.x':
        with open(os.path.join(ROOT, 'release.json')) as f:
            wot_version = json.load(f)['wotVersion']
    if sys.version_info[:2] != (2, 7):
        raise RuntimeError('Packaging requires Python 2.7')
    if not os.path.isdir(DIST):
        os.makedirs(DIST)
    mod_name = 'bklab.wot.stats_{0}.wotmod'.format(version)
    out_path = os.path.join(DIST, mod_name)
    src_root = os.path.join(ROOT, 'src')

    with zipfile.ZipFile(out_path, 'w', compression=zipfile.ZIP_STORED) as zf:
        zf.write(os.path.join(ROOT, 'meta.xml'), 'meta.xml')
        for dirpath, _dirnames, filenames in os.walk(src_root):
            for fname in filenames:
                if not fname.endswith('.py'):
                    continue
                full = os.path.join(dirpath, fname)
                rel = os.path.relpath(full, src_root).replace('\\', '/')
                pyc_path = full + 'c'
                py_compile.compile(full, cfile=pyc_path, dfile='res/scripts/client/' + rel, doraise=True)
                zf.write(pyc_path, 'res/scripts/client/' + rel + 'c')
                os.remove(pyc_path)

    digest = sha256_file(out_path)
    latest = {
        'version': version,
        'wbp': build_wbp(out_path, version, wot_version),
        'wotVersion': wot_version,
        'fileName': mod_name,
        'builtAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(out_path))),
        'downloadUrl': 'https://wot-cdn.ly.run/plugin/releases/{0}'.format(mod_name),
        'sha256': digest,
        'size': os.path.getsize(out_path),
        'repoUrl': 'https://github.com/CNBroderick/bklab-wot-stats-plugin',
    }
    if '--preview' in sys.argv:
        for item in (latest, latest['wbp']):
            item['downloadUrl'] = item['downloadUrl'].replace('/releases/', '/preview/'+version+'/'+digest[:16]+'/')
    latest_path = os.path.join(DIST, 'preview.json' if '--preview' in sys.argv else 'latest.json')
    with open(latest_path, 'w') as f:
        json.dump(latest, f, indent=2)
    print('[build] {0} ({1} bytes) sha256={2}'.format(mod_name, latest['size'], digest))
    if folder and install:
        install_local(out_path, folder, digest)
    return out_path, latest_path


if __name__ == '__main__':
    if '--preview' in sys.argv:
        DIST = os.path.join(DIST, 'preview', DEFAULT_VERSION)
    args = [a for a in sys.argv[1:] if a not in ('--package-only', '--preview')]
    build(*args, install='--package-only' not in sys.argv)
