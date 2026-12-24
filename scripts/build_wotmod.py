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
import shutil
import sys
import tempfile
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


def build(version=DEFAULT_VERSION, wot_version='1.x.x.x'):
    setting = os.path.join(ROOT, 'install-dir.local.txt')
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
        'wotVersion': wot_version,
        'fileName': mod_name,
        'downloadUrl': 'https://wot-cdn.ly.run/plugin/releases/{0}'.format(mod_name),
        'sha256': digest,
        'size': os.path.getsize(out_path),
        'repoUrl': 'https://github.com/CNBroderick/bklab-wot-stats-plugin',
    }
    latest_path = os.path.join(DIST, 'latest.json')
    with open(latest_path, 'w') as f:
        json.dump(latest, f, indent=2)
    print('[build] {0} ({1} bytes) sha256={2}'.format(mod_name, latest['size'], digest))
    if folder:
        install_local(out_path, folder, digest)
    return out_path, latest_path


if __name__ == '__main__':
    ver = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_VERSION
    wot_ver = sys.argv[2] if len(sys.argv) > 2 else '1.x.x.x'
    build(ver, wot_ver)
