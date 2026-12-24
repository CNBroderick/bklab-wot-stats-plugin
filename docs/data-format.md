# 数据格式说明（Schema v1）

0.0.1 起，`dossier_latest.json` 与 `dossier_full.json` 在可用时均写入 `payload.wtr`（当前账号 WTR，正整数）。若车库同步较慢，延迟 4 秒重试一次，仍不可用则省略。PR 保留在精简快照的 `payload.globalRating`。地图使用摘要中原始 `arenaTypeID`，中文名称由前端离线映射。

## 本地目录结构（同机多账号隔离）

默认位于系统真实「文档」目录下：

```text
文档/坦克世界战绩/<accountId>/
├─ AGENTS.md                # 自动生成的 LLM 分析简报（支持脱敏）
├─ dossier_latest.json      # 登录及实时战后刷新的精简档案
├─ dossier_full.json        # 同步采集的完整档案，PR 位于 payload.getGlobalRating
├─ battles/YYYY-MM.jsonl    # 按月（UTC+8）保存的精简单场流水，一行一场
├─ pending_upload.jsonl     # 断网/失败待补传队列
├─ history-summary-v1.log   # 本账号已补传的历史摘要场次编号
├─ history-full-v1.log      # 本账号已补传摘要和完整结算的场次编号
└─ raw/                     # 固定保存：单场完整 30 人明细 JSON
```

## 单场精简战绩（`battles/YYYY-MM.jsonl`）

实时结算在车库延迟采样，场次尚未更新或评级缺失时再等 4 秒重试一次。两份档案的 `capturedAt` 与对应流水的 `ratingCapturedAt` 一致。完整档案读取失败时保留上次有效文件。旧流水不回填。

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `schemaVersion` | number | 固定 `1` |
| `arenaUniqueID` | string | 唯一战斗 ID（幂等键） |
| `accountId` | string | 玩家账号 ID |
| `region` | string | 默认 `CN`（360 国服） |
| `battleTime` | number / ISO | 战斗时间戳（秒/毫秒/ISO） |
| `globalRating`、`wtr` | number / null | 当前账号 PR 和 WTR，缺失时为 null |
| `globalRatingDelta`、`wtrDelta` | number / null | 本次减上次，只有单场且对应评级前后均有效时计算。0 表示没有涨跌 |
| `ratingCapturedAt` | ISO / null | 车库采样时间（UTC） |
| `ratingScope` | string | single 单场、batch 多场共用或场次跳增、snapshot 无法确认场次变化、historical 历史补录、unavailable 无有效档案 |
| `ratingBatchSize` | number，可选 | 共用本次快照的实时流水条数。多场间不分摊涨跌 |
| `result` | string | `win` / `loss` / `draw` |
| `win` | bool | 是否胜利 |
| `damageDealt` | number | 造成伤害 |
| `damageAssisted` | number | 协助伤害（点亮+断履+眩晕） |
| `damageBlockedByArmor` | number | 装甲阻挡 |
| `kills` | number | 击杀数 |
| `xp` | number | 经验 |
| `credits` | number | 银币 |
| `survived` | bool | 是否存活 |
