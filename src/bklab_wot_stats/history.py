# -*- coding: utf-8 -*-
"""仅在用户确认后读取当前账号月流水，按大小分批补传。"""
from __future__ import unicode_literals

import io
import json
import os
import re

from .sanitize import to_unicode


def history_batches(root, aid, include_raw, confirmed=None):
    folder = os.path.join(root, 'battles')
    seen = set(confirmed or ())
    batch, size = [], 0
    for name in sorted(os.listdir(folder), reverse=True):
        if not re.match(r'^[0-9]{4}-(0[1-9]|1[0-2])\.jsonl\Z', name):
            continue
        with io.open(os.path.join(folder, name), encoding='utf-8-sig') as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                arena = to_unicode(row.get('arenaUniqueID', ''))
                if not re.match(r'^[0-9]{1,24}\Z', arena) or to_unicode(row.get('accountId')) != aid:
                    raise ValueError('战斗编号或账号不匹配')
                if arena in seen:
                    continue
                seen.add(arena)
                item = {'summary': row}
                if include_raw:
                    with io.open(os.path.join(root, 'raw', arena + '.json'), encoding='utf-8-sig') as f:
                        raw = json.load(f)
                    owner = ((raw.get('personal') or {}).get('avatar') or {}).get('accountDBID')
                    if (to_unicode(raw.get('arenaUniqueID')) != arena or
                            to_unicode(raw.get('accountId', aid)) != aid or
                            (owner is not None and to_unicode(owner) != aid) or
                            (owner is None and aid not in (raw.get('players') or {}))):
                        raise ValueError('完整结算与当前账号不匹配')
                    item['raw'] = raw
                data = json.dumps(item, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
                if len(data) > 4000000:
                    raise ValueError('单场结算过大')
                if batch and (len(batch) >= 25 or size + len(data) > 4000000):
                    yield batch
                    batch, size = [], 0
                batch.append((arena, data))
                size += len(data)
    if batch:
        yield batch


def import_body(batch):
    return b'{"items":[' + b','.join(data for _, data in batch) + b']}'


def check_import(batch, result):
    if (not result.get('ok') or result.get('total') != len(batch) or result.get('errors') or
            result.get('stored', 0) + result.get('duplicated', 0) != len(batch)):
        raise ValueError('部分场次未成功，请检查后重试')
