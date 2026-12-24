# -*- coding: utf-8 -*-
"""
生成给 LLM / 本地 Agent 使用的 AGENTS.md（支持脱敏开关）。
"""
from __future__ import unicode_literals

from .cn_time import cn_time
from .sanitize import to_unicode


VEHICLE_TYPE_ZH = {
    'heavyTank': '重型坦克',
    'mediumTank': '中型坦克',
    'lightTank': '轻型坦克',
    'AT-SPG': '自行反坦克炮',
    'SPG': '自行火炮',
}

ROLE_LABEL_ZH = {
    'role_HT_assault': '突击型重型坦克',
    'role_HT_break': '突破型重型坦克',
    'role_HT_support': '支援型重型坦克',
    'role_HT_universal': '全能型重型坦克',
    'role_MT_assault': '突击型中型坦克',
    'role_MT_support': '支援型中型坦克',
    'role_MT_universal': '全能型中型坦克',
    'role_MT_sniper': '狙击型中型坦克',
    'role_LT_universal': '全能型轻型坦克',
    'role_LT_wheeled': '轮式轻型坦克',
    'role_ATSPG_assault': '突击型自行反坦克炮',
    'role_ATSPG_universal': '全能型自行反坦克炮',
    'role_ATSPG_sniper': '狙击型自行反坦克炮',
    'role_ATSPG_support': '支援型自行反坦克炮',
    'role_SPG': '自行火炮',
    'role_SPG_flame': '喷火自行火炮',
    'role_SPG_assault': '突击型自行火炮',
}


def _describe_vehicle(vehicles_meta, cd):
    if cd is None:
        return '-', '-', '-'
    meta = vehicles_meta.get(to_unicode(cd)) or vehicles_meta.get(cd) or {}
    if not meta:
        return 'CD:{0}'.format(cd), '-', '-'
    vname = to_unicode(meta.get('userName') or meta.get('shortUserName') or meta.get('name') or 'CD:{0}'.format(cd))
    vlevel = meta.get('level') if meta.get('level') is not None else '-'
    role_key = to_unicode(meta.get('roleLabel') or '')
    vtype_raw = to_unicode(meta.get('type') or '')
    role_text = ROLE_LABEL_ZH.get(role_key) or VEHICLE_TYPE_ZH.get(vtype_raw) or vtype_raw or '-'
    return vname, vlevel, role_text


def _fmt_pct(num, den):
    if not den:
        return '0.0%'
    return '{0:.1f}%'.format(100.0 * float(num) / float(den))


def _fmt_avg(num, den, digits=0):
    if not den:
        return '0'
    fmt = '{{0:.{0}f}}'.format(digits)
    return fmt.format(float(num) / float(den))


def _fmt_int(val):
    try:
        return '{0:,}'.format(int(val or 0))
    except Exception:
        return to_unicode(val)


def render_agents_md(account_id, player_name, dossier_payload=None, dossier_full=None, recent_battles=None, anonymize=True, region='CN'):
    recent_battles = recent_battles or []
    dossier_payload = dossier_payload or {}
    dossier_full = dossier_full or {}

    display_name = 'Player_Self' if anonymize else to_unicode(player_name or account_id)
    display_id = 'HIDDEN' if anonymize else to_unicode(account_id)
    now_str = cn_time().strftime('%Y-%m-%dT%H:%M:%S+08:00')

    total_stats = dossier_full.get('getTotalStats') or {}
    rnd_stats = dossier_full.get('getRandomStats') or {}
    account_stats = dossier_full.get('accountStats') or {}
    wtr_info = dossier_full.get('wtrInfo') or {}
    vehicles_meta = dossier_full.get('vehiclesMeta') or {}

    battles = int(total_stats.get('getBattlesCount') or dossier_payload.get('totalBattles') or 0)
    wins = int(total_stats.get('getWinsCount') or dossier_payload.get('wins') or 0)
    losses = int(total_stats.get('getLossesCount') or dossier_payload.get('losses') or 0)
    draws = int(total_stats.get('getDrawsCount') or dossier_payload.get('draws') or 0)
    survived = int(total_stats.get('getSurvivedBattlesCount') or dossier_payload.get('survivedBattles') or 0)
    win_and_survived = int(total_stats.get('getWinAndSurvived') or 0)
    dmg = int(total_stats.get('getDamageDealt') or dossier_payload.get('damageDealt') or 0)
    dmg_recv = int(total_stats.get('getDamageReceived') or 0)
    frags = int(total_stats.get('getFragsCount') or dossier_payload.get('frags') or 0)
    xp = int(total_stats.get('getXP') or dossier_payload.get('xp') or 0)
    spotted = int(total_stats.get('getSpottedEnemiesCount') or 0)
    shots = int(total_stats.get('getShotsCount') or 0)
    hits = int(total_stats.get('getHitsCount') or 0)
    piercings = int(total_stats.get('getPiercingsCount') or 0)
    cap_pts = int(total_stats.get('getCapturePoints') or 0)
    def_pts = int(total_stats.get('getDroppedCapturePoints') or 0)
    radio = int(total_stats.get('getDamageAssistedRadio') or dossier_payload.get('damageAssistedRadio') or 0)
    track = int(total_stats.get('getDamageAssistedTrack') or dossier_payload.get('damageAssistedTrack') or 0)
    stun = int(total_stats.get('getDamageAssistedStun') or dossier_payload.get('damageAssistedStun') or 0)
    assist_total = radio + track + stun
    if not assist_total:
        assist_total = int(dossier_payload.get('damageAssisted') or 0)

    max_dmg = int(total_stats.get('getMaxDamage') or 0)
    max_frags = int(total_stats.get('getMaxFrags') or 0)
    max_xp = int(total_stats.get('getMaxXP') or 0)
    global_rating = dossier_full.get('getGlobalRating') or dossier_payload.get('globalRating') or account_stats.get('globalRating')
    achv_score = (wtr_info.get('IAchievementsController') or {}).get('getTotalScore')
    earned_achvs = total_stats.get('earnedAchievements') or []
    mastery = total_stats.get('getMarksOfMastery') or []
    clan_info = account_stats.get('clanInfo') or []

    lines = [
        '# AGENTS.md — 履迹 · 坦克世界战绩分析简报',
        '',
        '> 由 `bklab-wot-stats-plugin` 在本地自动生成。',
        '> 请作为一名坦克世界（360 国服）数据分析教练，**严格基于下方提供的精确聚合数据**给出复盘与改进建议，不要编造未出现的数值；样本量较少（<20 场）时请注明不确定性。',
        '',
        '## 玩家概况',
        '',
        '- 玩家：`{0}`（账号 ID：`{1}`）'.format(display_name, display_id),
        '- 区服：`{0}`'.format(to_unicode(region)),
    ]
    if not anonymize and clan_info and isinstance(clan_info, (list, tuple)) and clan_info[0]:
        lines.append('- 军团：`{0}`（DBID：`{1}`）'.format(to_unicode(clan_info[0]), to_unicode(account_stats.get('clanDBID', ''))))
    lines.extend([
        '- 更新时间（UTC+08:00）：`{0}`'.format(now_str),
        '- 脱敏状态：`{0}`'.format('已脱敏' if anonymize else '未脱敏'),
        '',
    ])

    if battles or dossier_payload:
        lines.extend([
            '## 生涯汇总（Dossier）',
            '',
            '| 指标 | 数值 |',
            '| :--- | :--- |',
            '| 总场次 | {0} |'.format(_fmt_int(battles)),
            '| 胜 / 负 / 平 | {0} / {1} / {2} |'.format(_fmt_int(wins), _fmt_int(losses), _fmt_int(draws)),
            '| 胜率 | {0} |'.format(_fmt_pct(wins, battles)),
            '| 存活场次 / 存活率 | {0}（{1}） |'.format(_fmt_int(survived), _fmt_pct(survived, battles)),
        ])
        if win_and_survived:
            lines.append('| 胜且存活率 | {0} |'.format(_fmt_pct(win_and_survived, battles)))
        if global_rating is not None:
            lines.append('| 个人等级（PR） | {0} |'.format(_fmt_int(global_rating)))
        if achv_score is not None:
            lines.append('| 成就总分 | {0} |'.format(_fmt_int(achv_score)))
        lines.extend([
            '| 总伤害 / 场均伤害 | {0} / {1} |'.format(_fmt_int(dmg), _fmt_avg(dmg, battles)),
            '| 单场最高伤害 | {0} |'.format(_fmt_int(max_dmg)),
            '| 承受总伤害 / 场均承伤 | {0} / {1} |'.format(_fmt_int(dmg_recv), _fmt_avg(dmg_recv, battles)),
            '| 协助伤害（合计 / 场均） | {0} / {1} |'.format(_fmt_int(assist_total), _fmt_avg(assist_total, battles)),
            '| 协助明细（点亮 / 断履 / 眩晕） | {0} / {1} / {2} |'.format(_fmt_int(radio), _fmt_int(track), _fmt_int(stun)),
            '| 总击杀 / 场均击杀 | {0} / {1} |'.format(_fmt_int(frags), _fmt_avg(frags, battles, 2)),
            '| 单场最高击杀 | {0} |'.format(_fmt_int(max_frags)),
            '| 点亮敌人数 / 场均点亮 | {0} / {1} |'.format(_fmt_int(spotted), _fmt_avg(spotted, battles, 2)),
            '| 命中率（命中 / 射击） | {0}（{1} / {2}） |'.format(_fmt_pct(hits, shots), _fmt_int(hits), _fmt_int(shots)),
        ])
        if piercings > 0:
            lines.append('| 击穿率（击穿 / 命中） | {0}（{1} / {2}） |'.format(_fmt_pct(piercings, hits), _fmt_int(piercings), _fmt_int(hits)))
        lines.append('| 总经验 / 场均经验 | {0} / {1} |'.format(_fmt_int(xp), _fmt_avg(xp, battles)))
        if max_xp > 0:
            lines.append('| 单场最高经验 | {0} |'.format(_fmt_int(max_xp)))
        lines.extend([
            '| 占领 / 防御点数 | {0} / {1} |'.format(_fmt_int(cap_pts), _fmt_int(def_pts)),
        ])
        if mastery and len(mastery) >= 4:
            lines.append('| 精通徽章（M / 1 / 2 / 3） | {0} / {1} / {2} / {3} |'.format(mastery[3], mastery[2], mastery[1], mastery[0]))
        if earned_achvs:
            lines.append('| 已获得勋章项数 | {0} |'.format(len(earned_achvs)))
        if not anonymize and account_stats:
            lines.append('| 当前资产（银币 / 金币 / 债券 / 全局经验） | {0} / {1} / {2} / {3} |'.format(
                _fmt_int(account_stats.get('credits')),
                _fmt_int(account_stats.get('gold')),
                _fmt_int(account_stats.get('crystal')),
                _fmt_int(account_stats.get('freeXP')),
            ))
        lines.append('')

    # 分模式战绩概览
    mode_rows = []
    for label, key in (
        ('随机战（15v15）', 'getRandomStats'),
        ('大军团/30v30', 'getEpicRandomStats'),
        ('排位赛', 'getRankedStats'),
        ('天梯/突击（Comp7）', 'getComp7Stats'),
        ('要塞前哨', 'getFortSortiesStats'),
        ('要塞攻防', 'getFortBattlesStats'),
        ('领土战（Global Map）', 'getGlobalMapStats'),
        ('7v7 团队战', 'getTeam7x7Stats'),
        ('前线模式', 'getEpicBattleStats'),
        ('军团战', 'getClanStats'),
    ):
        blk = dossier_full.get(key) or {}
        mb = int(blk.get('getBattlesCount') or 0)
        if mb <= 0:
            continue
        mw = int(blk.get('getWinsCount') or 0)
        md = int(blk.get('getDamageDealt') or 0)
        mf = int(blk.get('getFragsCount') or 0)
        ms = int(blk.get('getSurvivedBattlesCount') or 0)
        mode_rows.append('| {0} | {1} | {2} | {3} | {4} | {5} |'.format(
            label, _fmt_int(mb), _fmt_pct(mw, mb), _fmt_avg(md, mb), _fmt_avg(mf, mb, 2), _fmt_pct(ms, mb),
        ))
    if mode_rows:
        lines.extend([
            '## 分模式战绩概览',
            '',
            '| 模式 | 场次 | 胜率 | 场均伤害 | 场均击杀 | 存活率 |',
            '| :--- | :--- | :--- | :--- | :--- | :--- |',
        ])
        lines.extend(mode_rows)
        lines.append('')

    # Top 15 常用主力战车（优先使用随机战数据）
    veh_stats_map = (rnd_stats.get('getVehicles') if isinstance(rnd_stats.get('getVehicles'), dict) else None) or (total_stats.get('getVehicles') or {})
    if isinstance(veh_stats_map, dict) and veh_stats_map:
        veh_list = []
        for cd, st in veh_stats_map.items():
            # WoT Dossier vehicle tuple: (battles, wins, xp) 或 dict
            if isinstance(st, (list, tuple)) and len(st) >= 3:
                vb, vw, vxp = int(st[0] or 0), int(st[1] or 0), int(st[2] or 0)
                if vb > 0:
                    veh_list.append((vb, cd, vw, vxp))
            elif isinstance(st, dict):
                vb = int(st.get('battles') or st.get('getBattlesCount') or 0)
                vw = int(st.get('wins') or st.get('getWinsCount') or 0)
                vxp = int(st.get('xp') or st.get('getXP') or 0)
                if vb > 0:
                    veh_list.append((vb, cd, vw, vxp))
        veh_list.sort(key=lambda x: x[0], reverse=True)
        if veh_list:
            lines.extend([
                '## 主力战车 Top 15（按随机战场次排序，共 {0} 辆）'.format(len(veh_list)),
                '',
                '| 战车 | 等级 | 类型 | 场次 | 胜率 | 场均经验 |',
                '| :--- | :--- | :--- | :--- | :--- | :--- |',
            ])
            for vb, cd, vw, vxp in veh_list[:15]:
                vname, vlevel, vrole = _describe_vehicle(vehicles_meta, cd)
                lines.append('| {0} | {1} | {2} | {3} | {4} | {5} |'.format(
                    vname, vlevel, vrole, _fmt_int(vb), _fmt_pct(vw, vb), _fmt_avg(vxp, vb),
                ))
            lines.append('')

    if recent_battles:
        total = len(recent_battles)
        wins = sum(1 for b in recent_battles if b.get('win'))
        avg_dmg = sum(float(b.get('damageDealt', 0) or 0) for b in recent_battles) / float(total)
        avg_ast = sum(float(b.get('damageAssisted', 0) or 0) for b in recent_battles) / float(total)
        avg_blk = sum(float(b.get('damageBlockedByArmor', 0) or 0) for b in recent_battles) / float(total)
        avg_xp = sum(float(b.get('xp', 0) or 0) for b in recent_battles) / float(total)
        net_credits = sum(int(b.get('netCredits', b.get('credits', 0)) or 0) for b in recent_battles)
        gross_credits = sum(int(b.get('credits', 0) or 0) for b in recent_battles)

        lines.extend([
            '## 近期战绩聚合（最近 {0} 场）'.format(total),
            '',
            '| 指标 | 数值 |',
            '| :--- | :--- |',
            '| 胜率 | {0:.1f}% ({1}/{2}) |'.format(100.0 * wins / float(total), wins, total),
            '| 场均伤害 | {0:.0f} |'.format(avg_dmg),
            '| 场均协助 | {0:.0f} |'.format(avg_ast),
            '| 场均阻挡 | {0:.0f} |'.format(avg_blk),
            '| 场均经验 | {0:.0f} |'.format(avg_xp),
            '| 累计净银币（毛收入） | {0:+,}（{1:,}） |'.format(net_credits, gross_credits),
            '',
            '### 最近场次明细',
            '',
            '| 场次 | 战车 | 等级 | 车型/角色 | 结果 | 伤害 | 协助 | 阻挡 | 击杀 | 经验 | 净银币 | 存活 |',
            '| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |',
        ])
        for idx, b in enumerate(recent_battles[:20], 1):
            arena_label = 'Battle_{0}'.format(idx) if anonymize else to_unicode(b.get('arenaUniqueID', idx))
            vname, vlevel, vrole = _describe_vehicle(vehicles_meta, b.get('typeCompDescr'))
            b_net = int(b.get('netCredits', b.get('credits', 0)) or 0)
            lines.append('| {0} | {1} | {2} | {3} | {4} | {5} | {6} | {7} | {8} | {9} | {10:+,} | {11} |'.format(
                arena_label,
                vname,
                vlevel,
                vrole,
                to_unicode(b.get('result', '')),
                b.get('damageDealt', 0),
                b.get('damageAssisted', 0),
                b.get('damageBlockedByArmor', 0),
                b.get('kills', 0),
                b.get('xp', 0),
                b_net,
                '是' if b.get('survived') else '否',
            ))
        lines.append('')

    lines.extend([
        '## 本目录数据结构说明（供本地 Agent 按需检索）',
        '',
        '| 路径 | 内容 | 读取建议 |',
        '| :--- | :--- | :--- |',
        '| `AGENTS.md` | 生涯汇总、分模式统计、Top 15 主力车、最近 20 场与本说明 | 优先阅读 |',
        '| `dossier_latest.json` | 精简生涯汇总、注册/最后战斗时间（`createdAt`/`lastBattleAt`）、当前资产（银币/金币/债券/全局经验）、军团 | 查账号概况 |',
        '| `dossier_full.json` | 全部模式战绩、单车累计战绩、`payload.vehiclesMeta`（车辆中文名/等级/类型/角色）、已获得勋章 | 查单车/模式明细 |',
        '| `battles/YYYY-MM.jsonl` | 按月（UTC+08:00）保存的精简单场流水，每行 1 场 JSON | 查历史趋势、收益统计 |',
        '| `raw/<arenaUniqueID>.json` | 单场完整 30 人结算明细 | 仅在复盘指定场次时按需读取，勿全量读入 |',
        '',
        '**关键字段速查（`battles/YYYY-MM.jsonl`）**：`arenaUniqueID`（战斗唯一 ID）、`source`（`live_result` 正常结算 / `service_fetch` 提前退场通知自动补拉 / `battle_results_cache` 手动打开 / `battle_results_disk` 本地缓存补漏 / `replay` 历史录像）、`typeCompDescr`（对照 `dossier_full.json` → `payload.vehiclesMeta`）、`damageDealt`（伤害）、`damageAssisted`（协助合计）、`damageBlockedByArmor`（阻挡）、`credits`（毛收入）、`creditsExpense`（总支出）、`netCredits`（净银币变化）、`creditsBalance`（最新实时场次后的银币余额）。',
        '',
        '## 推荐向 AI 提问',
        '',
        '1. 基于近期胜率、均伤与存活率，我的核心短板是什么？',
        '2. 哪些对局表现异常波动（连败/高光），可能是什么原因？',
        '3. 给我 3 条可执行的具体提升建议（站位/换血/残局处理）。',
        '',
    ])
    return '\n'.join(lines)
