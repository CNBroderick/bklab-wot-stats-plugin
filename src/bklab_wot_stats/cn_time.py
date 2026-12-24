# -*- coding: utf-8 -*-
"""国服时间显示和月份划分。输入时间戳、历史 UTC 字符串或带时区的 ISO 时间。"""
from __future__ import unicode_literals

import re
from datetime import datetime, timedelta

from .sanitize import to_unicode

_OFFSET = timedelta(hours=8)
_DATE = re.compile(r'^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:\.\d+)?(?: ?UTC)?(Z|[+-]\d\d:?\d\d)?$')


def cn_time(value=None):
    if value is None:
        return datetime.utcnow() + _OFFSET
    text = to_unicode(value).strip()
    match = _DATE.match(text)
    if not match:
        seconds = float(text)
        if seconds <= 0:
            raise ValueError('Invalid timestamp')
        return datetime.utcfromtimestamp(seconds / 1000.0 if seconds >= 1e11 else seconds) + _OFFSET
    parts = match.groups()
    instant = datetime(*map(int, parts[:6]))
    zone = parts[6]
    if zone and zone != 'Z':
        delta = timedelta(hours=int(zone[1:3]), minutes=int(zone[-2:]))
        instant = instant - delta if zone[0] == '+' else instant + delta
    elif not zone and not text.endswith('UTC'):
        raise ValueError('Missing timezone')
    return instant + _OFFSET


def sync_label(value):
    if not value:
        return '从未同步'
    try:
        return cn_time(value).strftime('%Y-%m-%d %H:%M:%S UTC+08:00')
    except (ValueError, TypeError, OverflowError, OSError):
        return to_unicode(value)
