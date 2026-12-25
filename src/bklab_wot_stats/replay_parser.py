# -*- coding: utf-8 -*-
"""
.wotreplay 录像解析器（纯 Python 2.7 & 3.x 兼容）。
录像格式：[magic 4B][block_count 4B][len1 4B][json1 (开局信息)][len2 4B][json2 (完整结算列表)][compressed replay...]
"""
from __future__ import unicode_literals

import json
import struct

REPLAY_MAGIC = b'\x12\x32\x34\x11'


def parse_wotreplay_results(path):
    """
    读取单个 .wotreplay 文件末尾的完整结算 JSON。
    返回 (meta_dict, battle_results_dict) 或 (None, None)。
    """
    with open(path, 'rb') as f:
        magic = f.read(4)
        if magic != REPLAY_MAGIC:
            return None, None
        raw_count = f.read(4)
        if len(raw_count) < 4:
            return None, None
        block_count = struct.unpack('<I', raw_count)[0]
        blocks = []
        for _ in range(min(block_count, 4)):
            raw_len = f.read(4)
            if len(raw_len) < 4:
                break
            blen = struct.unpack('<I', raw_len)[0]
            if blen <= 0 or blen > 16 * 1024 * 1024:
                break
            data = f.read(blen)
            if len(data) < blen:
                break
            blocks.append(data)

    if not blocks:
        return None, None
    try:
        meta = json.loads(blocks[0].decode('utf-8', 'replace'))
    except Exception:
        meta = None
    if len(blocks) < 2:
        return meta, None
    try:
        second = json.loads(blocks[1].decode('utf-8', 'replace'))
        # 录像第二个 JSON 通常是 [results_dict, vehicles_dict, frags_dict]
        results = second[0] if isinstance(second, list) and second else second
        if isinstance(results, dict) and results.get('arenaUniqueID'):
            return meta, results
    except Exception:
        pass
    return meta, None
