# 履迹 · 战绩助手 · bklab-wot-stats-plugin

通知中心的快捷入口支持打开账号目录、插件设置、一键登录、复制登录链接和下载离线版。登录链接自签发起 60 秒内有效，仅能兑换一次。仅在自己的设备间传递，拿到链接的人也能登录，请勿公开分享。云端上报开启并完成初始化后可一键登录。

「立即检查上报」同步档案并重试失败队列。首次导入历史数据请单独点击「补传历史战绩」，默认仅上传摘要。勾选完整结算会包含队友及对手信息，public 状态下其他登录用户也能读取。每批确认后在账号目录记录已成功的场次，失败可重新点击续传。归档完成后可在网站选择「全部历史」。

坦克世界（360 国服 PC 端）战绩导出与分析插件：登录后导出全量战绩、每场战斗后导出单场战绩（JSON / JSONL）并自动生成可给 LLM 使用的 `AGENTS.md`。

- 默认导出位置：`系统文档/坦克世界战绩/<accountId>/`（同机多账号完全隔离，支持中文路径）
- 隐私优先：默认**仅本地导出**，需玩家显式开启云端上报
- 上报安全：所有云端请求使用 `HMAC-SHA256` + `X-Timestamp` + `X-Nonce` 防重放签名；网页一键跳转使用一次性短时票据（~60s）
- 查询网站：<https://wot.ly.run>
- 国内高速下载：<https://wot-cdn.ly.run/plugin/latest.json>

## 本地测试

```bash
python -m unittest discover -s tests -p "test_*.py"
```

## 打包 `.wotmod`

本地自动安装可在插件项目根目录创建 `install-dir.local.txt`（已忽略），以 UTF-8 写入一行现有的 `mods/<客户端版本>` 绝对路径。运行 Python 2.7 的 `python scripts/build_wotmod.py` 会从目录读取客户端版本，打包后校验并替换同名插件。显式指定的客户端版本不一致时停止。移走该配置即可恢复仅打包。

正式发布请使用 **Python 2.7** 编译字节码并以 `ZIP_STORED` 打包（GitHub Actions `release.yml` 已自动通过 `python:2.7-slim` 完成）。

## 偶游盒子安装

退出游戏，下载与客户端版本对应的 .wbp，双击交给偶游坦克世界盒子安装。在「工具 → 增强包管理」中检查履迹战绩助手。WBP 和独立 WOTMOD 包含相同插件，两种方式任选一种。从手动安装切换时请先移出旧版 WOTMOD。

Python 2.7 执行 `scripts/build_wotmod.py` 会同时生成 WOTMOD、WBP 和含两份 SHA-256 的 latest.json。指定 `--package-only` 可只打包，跳过本机安装。无本地目录设置时沿用 release.json 的游戏版本，亦可显式传入插件版本和游戏版本。WBP 使用固定包 ID、GB2312 清单及项目自有预览图。

## 配置与偶游盒子

从 v0.0.4 起，国服插件的账号设置保存在 `%LOCALAPPDATA%\bklab_wot_stats\CN\config.json`，与战绩导出目录分开。首次使用会从当前启用的 `mods\configs\bklab_wot_stats\config.json` 迁移。已有新配置时优先使用新配置。插件不会自动从 configs_bak 重新启用上报或恢复已撤销的凭证。

若账号已开通过云端同步却提示缺少原凭证，请退出游戏，检查旧配置及盒子备份。仅恢复本人对应游戏账号的记录，保留现有其他账号的设置。配置包含私人凭证，请勿分享或导入战绩网站。
