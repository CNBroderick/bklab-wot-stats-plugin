# -*- coding: utf-8 -*-
"""
HMAC-SHA256 请求签名器（与后端 shared/plugin-auth.js 严格字节级对齐）。
规范串：METHOD \n PATH?QUERY \n TIMESTAMP_MS \n NONCE \n hex(sha256(raw_body))
"""
from __future__ import unicode_literals

import hashlib
import hmac
import time
import uuid


def sha256_hex(data_bytes):
    if not isinstance(data_bytes, bytes):
        data_bytes = data_bytes.encode('utf-8')
    return hashlib.sha256(data_bytes).hexdigest()


def build_canonical_string(method, url_path, timestamp_ms, nonce, raw_body):
    return '\n'.join([
        method.upper(),
        url_path,
        str(int(timestamp_ms)),
        str(nonce),
        sha256_hex(raw_body),
    ])


def sign_plugin_headers(account_id, token, method, url_path, raw_body, timestamp_ms=None, nonce=None):
    if timestamp_ms is None:
        timestamp_ms = int(time.time() * 1000)
    if nonce is None:
        nonce = uuid.uuid4().hex
    canonical = build_canonical_string(method, url_path, timestamp_ms, nonce, raw_body)
    sig = hmac.new(
        token.encode('utf-8'),
        canonical.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    return {
        'Authorization': 'Bearer {0}'.format(token),
        'X-Bkws-Account': str(account_id),
        'X-Bkws-Timestamp': str(int(timestamp_ms)),
        'X-Bkws-Nonce': str(nonce),
        'X-Bkws-Signature': sig,
    }
