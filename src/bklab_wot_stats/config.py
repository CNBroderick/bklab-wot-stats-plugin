# -*- coding: utf-8 -*-
"""
配置管理与 Windows 中文路径支持（按 accountId 隔离 Token 与开关，防同机多账号串号）。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys
import threading

from .sanitize import to_unicode

DEFAULT_FOLDER_NAME = '坦克世界战绩'
DEFAULT_INGEST_URL = 'https://wot-ingest.ly.run'
DEFAULT_WEB_URL = 'https://wot.ly.run'

DEFAULT_CONFIG = {
    'exportRoot': '',  # 为空时自动读取系统真实「文档」目录并拼接「坦克世界战绩」
    'ingestUrl': DEFAULT_INGEST_URL,
    'webUrl': DEFAULT_WEB_URL,
    'timeoutSeconds': 10,
    'region': 'CN',
    'defaults': {
        'localExport': True,
        'cloudUpload': False,  # 隐私优先：需玩家显式开启云端上报
        'tacticalReplay': False,
        'shareDiagnostics': False,
        'expireReplay': False,
        'vehicleDiagnostics': False,
        'mapContribution': False,
        'anonymizeMarkdown': True,
        'visibility': 'private',
    },
    'accounts': {},
}


def get_windows_documents_dir():
    """获取真实的 Windows「文档」目录（不使用 ctypes，兼容 WoT 精简 Python 2.7）。"""
    if os.name == 'nt':
        # 优先读取注册表 User Shell Folders\Personal（兼容把「文档」迁到 D 盘）
        try:
            try:
                import _winreg as winreg  # Python 2.7
            except ImportError:
                import winreg  # Python 3.x
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                'Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders',
            )
            try:
                val, _ = winreg.QueryValueEx(key, 'Personal')
            finally:
                winreg.CloseKey(key)
            if val:
                expanded = os.path.expandvars(to_unicode(val))
                if expanded:
                    return to_unicode(expanded)
        except Exception:
            pass
    return to_unicode(os.path.join(os.path.expanduser('~'), 'Documents'))


def default_export_root():
    return os.path.join(get_windows_documents_dir(), DEFAULT_FOLDER_NAME)


def ensure_dir(path):
    p = to_unicode(path)
    if not os.path.isdir(p):
        os.makedirs(p)
    return p


def atomic_write_text(path, text):
    p = to_unicode(path)
    parent = os.path.dirname(p)
    if parent:
        ensure_dir(parent)
    tmp = p + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        f.write(to_unicode(text))
        f.flush()
    if os.path.exists(p):
        try:
            os.remove(p)
        except Exception:
            pass
    os.rename(tmp, p)


def user_config_path():
    # 不放在 mods 下，避免盒子切换纯净模式或更换游戏版本时配置随目录被移走。
    local = os.environ.get('LOCALAPPDATA')
    if local and os.path.isabs(local):
        if isinstance(local, bytes) and os.name == 'nt':
            local = local.decode('mbcs')
        base = to_unicode(local)
    else:
        base = os.path.join(os.path.expanduser(u'~'), 'AppData', 'Local')
    return os.path.join(base, 'bklab_wot_stats', 'CN', 'config.json')


class PluginConfig(object):
    def __init__(self, config_path, legacy_path=None):
        self.config_path = to_unicode(config_path)
        self._lock = threading.RLock()
        self._legacy_path = legacy_path
        self._invalid = False
        self.data = json.loads(json.dumps(DEFAULT_CONFIG))
        if not legacy_path:
            self.load()

    def initialize(self):
        # 在导出线程处理首个任务前完成。只认当前启用的旧配置，不自动恢复备份中的上报授权。
        with self._lock:
            if not self._legacy_path:
                return
            source = self.config_path
            if not os.path.exists(source):
                # Windows 旧版 Python 的替换操作可能在删除和重命名之间中断。
                source = source + '.tmp' if os.path.isfile(source + '.tmp') else self._legacy_path
            self.load(source)
            if self._invalid:
                raise ValueError('Invalid config.json')
            if source != self.config_path and os.path.isfile(source):
                self.save()
            self._legacy_path = None

    def load(self, source=None):
        source = source or self.config_path
        data = json.loads(json.dumps(DEFAULT_CONFIG))
        if os.path.isfile(source):
            try:
                with io.open(source, 'r', encoding='utf-8') as f:
                    loaded = json.loads(f.read().lstrip(u'\ufeff'))
                if not isinstance(loaded, dict) or not isinstance(loaded.get('accounts', {}), dict):
                    raise ValueError('Invalid config.json')
                for k, v in loaded.items():
                    if k == 'defaults' and isinstance(v, dict):
                        data['defaults'].update(v)
                    else:
                        data[k] = v
            except Exception:
                self._invalid = True
                return
        self._invalid = False
        self.data = data

    def save(self):
        with self._lock:
            if self._invalid:
                raise ValueError('Invalid config.json')
            atomic_write_text(self.config_path, json.dumps(self.data, ensure_ascii=False, indent=2))

    def get_export_root(self):
        root = self.data.get('exportRoot') or ''
        return to_unicode(root) if root else default_export_root()

    def get_account_dir(self, account_id):
        return os.path.join(self.get_export_root(), to_unicode(account_id))

    def get_account_cfg(self, account_id):
        cfg = self.saved_account_cfg(account_id)
        sessions = getattr(self, 'sessions', None)
        if sessions:
            cfg.pop('deviceCredential', None)
            cfg['token'] = sessions.current(account_id).get('token', '') if cfg.get('cloudUpload') else ''
        return cfg

    def saved_account_cfg(self, account_id):
        aid = to_unicode(account_id)
        accts = self.data.setdefault('accounts', {})
        entry = accts.get(aid)
        if not isinstance(entry, dict):
            entry = {}
            accts[aid] = entry
        merged = dict(self.data.get('defaults', {}))
        merged.update(entry)
        return merged

    def update_account_cfg(self, account_id, **kwargs):
        with self._lock:
            self.initialize()
            aid = to_unicode(account_id)
            accts = self.data.setdefault('accounts', {})
            entry = accts.get(aid)
            if not isinstance(entry, dict):
                entry = {}
                accts[aid] = entry
            entry.update(kwargs)
            self.save()
