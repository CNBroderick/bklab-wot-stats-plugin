# -*- coding: utf-8 -*-
"""仅根据本人连续的客户端快照计算评级变化。"""
from __future__ import unicode_literals

from .sanitize import integer_types


def score(value):
    if isinstance(value, integer_types + (float,)) and not isinstance(value, bool):
        if 0 < value <= 9007199254740991 and int(value) == value:
            return int(value)
    return None


def rating_fields(previous, current, size, captured_at):
    """同一批次共用采样时刻，不向多场分摊变化。"""
    previous = previous or {}
    current = current or {}
    count = current.get('totalBattles')
    prior = previous.get('totalBattles')
    gap = count - prior if count and prior else None
    if not count:
        scope = 'unavailable'
    elif size > 1 or (gap is not None and gap > 1):
        scope = 'batch'
    elif gap == 1:
        scope = 'single'
    else:
        scope = 'snapshot'
    fields = {'ratingScope': scope, 'ratingCapturedAt': captured_at if count else None,
              'ratingBatchSize': size}
    for key in ('globalRating', 'wtr'):
        value = score(current.get(key)) if count else None
        old = score(previous.get(key))
        fields[key] = value
        fields[key + 'Delta'] = (value - old if scope == 'single' and
                                 value is not None and old is not None else None)
    return fields
