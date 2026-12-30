# -*- coding: utf-8 -*-
"""
插件内置本地设置网页服务（仅绑定 127.0.0.1 随机端口 + 一次性启动 CSRF Token）。
零第三方依赖，严格兼容 Python 2.7 与 Python 3.x。
"""
from __future__ import unicode_literals

import json
import sys
import threading
import uuid

from . import __version__
from .sanitize import to_unicode

PY2 = sys.version_info[0] == 2
if PY2:
    import BaseHTTPServer as http_server
    from urlparse import parse_qs, urlparse
    from SocketServer import ThreadingMixIn
else:
    import http.server as http_server
    from urllib.parse import parse_qs, urlparse
    from socketserver import ThreadingMixIn


class _ThreadingHTTPServer(ThreadingMixIn, http_server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


SETTINGS_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>履迹 · 战绩助手设置</title>
<style>
  :root {
    --bg: #0f1318;
    --card: #171d25;
    --border: #283240;
    --text: #e6ecf2;
    --muted: #8b9bb0;
    --accent: #f0b429;
    --accent-hover: #ffca4b;
    --ok: #38c172;
    --danger: #ef5350;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 28px 16px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
    background: var(--bg); color: var(--text);
    line-height: 1.5;
  }
  .wrap { max-width: 680px; margin: 0 auto; }
  .head {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 18px;
  }
  .title { font-size: 22px; font-weight: 700; letter-spacing: .3px; }
  .badge {
    font-size: 12px; padding: 3px 10px; border-radius: 999px;
    background: #232c38; color: var(--accent); border: 1px solid #394659;
  }
  .card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 18px 20px; margin-bottom: 14px;
  }
  .card h2 { font-size: 14px; margin: 0 0 12px; color: var(--muted); font-weight: 600; }
  .kv { display: flex; justify-content: space-between; gap: 12px; padding: 6px 0; font-size: 14px; }
  .kv .k { color: var(--muted); flex-shrink: 0; }
  .kv .v { text-align: right; word-break: break-all; }
  .row {
    display: flex; align-items: center; justify-content: space-between;
    padding: 12px 0; border-top: 1px solid rgba(255,255,255,.06);
  }
  .row:first-of-type { border-top: none; padding-top: 4px; }
  .row-desc { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .switch {
    position: relative; width: 44px; height: 24px; flex-shrink: 0;
  }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider {
    position: absolute; inset: 0; background: #2c3747; border-radius: 999px;
    cursor: pointer; transition: .2s;
  }
  .slider:before {
    content: ""; position: absolute; width: 18px; height: 18px;
    left: 3px; top: 3px; border-radius: 50%; background: #fff; transition: .2s;
  }
  input:checked + .slider { background: var(--ok); }
  input:checked + .slider:before { transform: translateX(20px); }
  .seg { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
  .seg button {
    flex: 1; min-width: 110px; padding: 9px 12px; border-radius: 8px;
    border: 1px solid var(--border); background: #1e2631; color: var(--text);
    cursor: pointer; font-size: 14px; transition: .15s;
  }
  .seg button.active {
    border-color: var(--accent); background: rgba(240,180,41,.14); color: var(--accent); font-weight: 600;
  }
  .actions { display: flex; gap: 10px; flex-wrap: wrap; }
  .btn {
    padding: 10px 16px; border-radius: 8px; border: 1px solid var(--border);
    background: #232d3b; color: var(--text); cursor: pointer; font-size: 14px; font-weight: 500;
  }
  .btn:hover { background: #2c3849; }
  .btn.primary { background: var(--accent); border-color: var(--accent); color: #16181c; font-weight: 700; }
  .btn.primary:hover { background: var(--accent-hover); }
  .btn.danger { color: var(--danger); border-color: rgba(239,83,80,.4); }
  .btn:disabled { opacity: .45; cursor: not-allowed; }
  .toast {
    margin-top: 12px; padding: 10px 12px; border-radius: 8px;
    background: #10161d; border: 1px solid var(--border); font-size: 13px; color: var(--muted);
    min-height: 20px;
  }
  .ok { color: var(--ok); }
  .err { color: var(--danger); }
  .pop {
    position: fixed; left: 50%; bottom: 28px; transform: translateX(-50%) translateY(12px);
    background: #1f2a36; color: var(--ok); border: 1px solid rgba(56,193,114,.55);
    padding: 9px 18px; border-radius: 999px; font-size: 13px; font-weight: 600;
    box-shadow: 0 8px 24px rgba(0,0,0,.45);
    opacity: 0; pointer-events: none; transition: opacity .18s ease, transform .18s ease;
    z-index: 999;
  }
  .pop.show { opacity: 1; transform: translateX(-50%) translateY(0); }
</style>
</head>
<body>
<div class="wrap">
  <div class="head">
    <div class="title">履迹 · 战绩助手设置</div>
    <span class="badge" id="ver">v--</span>
  </div>

  <div class="card">
    <h2>账号与状态</h2>
    <div class="kv"><span class="k">当前账号</span><span class="v" id="acct">-</span></div>
    <div class="kv" style="align-items:center">
      <span class="k">数据目录</span>
      <span style="display:flex;align-items:center;gap:8px;justify-content:flex-end;min-width:0">
        <span class="v" id="dir" title="点击复制路径" style="cursor:pointer;text-decoration:underline;text-decoration-color:rgba(255,255,255,.25)">-</span>
        <button class="btn" id="btnDir" style="padding:4px 10px;font-size:12px;flex-shrink:0">打开</button>
      </span>
    </div>
    <div class="kv"><span class="k">最近同步</span><span class="v" id="lastSync">-</span></div>
    <div class="kv"><span class="k">最近战斗上报</span><span class="v" id="battleTime">暂无记录</span></div>
    <div class="kv"><span class="k">战斗 ID</span><span class="v" id="battleArena">—</span></div>
    <div class="kv"><span class="k">上报回执</span><span class="v" id="battleReceipt">—</span></div>
    <div class="row-desc">服务器接收后每 5 分钟归档一次。归档后在网站点击「刷新云端」。</div>
    <div class="kv" style="align-items:center">
      <span class="k">待获取结算</span>
      <span class="v" id="unsettled">—</span>
    </div>
    <div class="row-desc" id="unsettledHint"></div>
    <div class="kv"><span class="k">录像对账</span><span class="v" id="auditState">—</span></div>
    <details id="auditDetails" hidden>
      <summary>查看近 30 天未匹配的录像（UTC+08:00）</summary>
      <div class="row-desc" id="auditGaps" style="white-space:pre-line;max-height:180px;overflow:auto"></div>
    </details>
    <div class="kv" style="align-items:center">
      <span class="k">待上传</span>
      <span style="display:flex;align-items:center;gap:8px;justify-content:flex-end">
        <span class="v" id="pending">-</span>
        <button class="btn primary" id="btnSync" style="padding:4px 10px;font-size:12px;flex-shrink:0">立即检查上报</button>
      </span>
    </div>
    <div class="kv"><span class="k">云端凭证</span><span class="v" id="tokenState">-</span></div>
    <div id="deviceArea" hidden>
      <div id="deviceNote" class="row-desc"></div>
      <div id="devicePair">
        <p>登录游戏后自动核对档案并申请上报令牌。仅在核对失败时，可使用官网「账号管理 → 设备管理与备用授权」。</p>
        <div class="actions"><input id="deviceCode" type="password" autocomplete="off" placeholder="粘贴 5 分钟授权码" maxlength="48" />
          <button class="btn primary" id="pairDevice">授权此设备</button></div>
      </div>
      <button class="btn" id="forgetDevice" hidden>结束会话并忘记配对</button>
    </div>
    <div class="row-desc" id="syncResult" role="status"></div>
    <div id="historyBox" hidden>
      <div class="row-desc">检查上报只同步档案和失败队列。历史补传会读取本账号的月度流水。</div>
      <div class="actions">
        <label><input id="fullHistory" type="checkbox" /> 包含完整结算（含其他玩家资料）</label>
        <button class="btn" id="btnHistory">补传历史战绩</button>
      </div>
      <div class="row-desc" id="historyStatus" aria-live="polite"></div>
    </div>
  </div>

  <div class="card">
    <h2>基础开关</h2>
    <div class="row">
      <div>
        <div>本地导出</div>
        <div class="row-desc">导出 dossier、battles/YYYY-MM.jsonl、raw/ 与 AGENTS.md</div>
      </div>
      <label class="switch"><input type="checkbox" id="localExport" /><span class="slider"></span></label>
    </div>
    <div class="row">
      <div>
        <div>云端上报</div>
        <div class="row-desc">默认关闭。换电脑后用同一游戏账号进入车库，在本机开启上报。显示「自动上报 · 只写」即可上传，查看云端战绩请另用已绑定邮箱登录官网。</div>
      </div>
      <label class="switch"><input type="checkbox" id="cloudUpload" /><span class="slider"></span></label>
    </div>
    <div class="row"><div><div>战术回放 · 预发布</div><div class="row-desc">需开启本地导出。记录双方可见位置、血量、射击、瞄准和性能数据。战后保存到本账号 tactical 目录。</div></div><label class="switch"><input type="checkbox" id="tacticalReplay" /><span class="slider"></span></label></div>
    <div class="row"><div><div>自愿提交详细战斗 JSON</div><div class="row-desc">需开启战术回放和云端上报。后台允许时，战后将新对局的详细 JSON（含战斗编号、车辆实体编号、双方可见位置和战斗事件）关联账号发送至履迹私有存储，用于诊断。可随时关闭后续提交。</div></div><label class="switch"><input type="checkbox" id="shareDiagnostics" /><span class="slider"></span></label></div>
    <div class="row"><div><div>仅保留最近 30 天回放</div><div class="row-desc">自动清理超过 30 天的预发布回放，保留普通战绩及旧 diagnostics。默认长期保留。</div></div><label class="switch"><input type="checkbox" id="expireReplay" /><span class="slider"></span></label></div>
    <div class="row"><div><div>开发者选项 · 车库车辆诊断</div><div class="row-desc">下次进入车库后分批扫描车辆参数，仅保存至本机。</div></div><label class="switch"><input type="checkbox" id="vehicleDiagnostics" /><span class="slider"></span></label></div>
    <div class="row">
      <div><div>地图共建</div><div class="row-desc">自愿参与，需开启云端上报。车库内核对版本、地图编号与摘要，仅补传缺失的小地图 DDS 到私有存储。</div></div>
      <label class="switch"><input type="checkbox" id="mapContribution" /><span class="slider"></span></label>
    </div>
    <div class="row">
      <div>
        <div>AGENTS.md 脱敏</div>
        <div class="row-desc">生成 AI 分析简报时隐藏玩家昵称、账号 ID 与军团名</div>
      </div>
      <label class="switch"><input type="checkbox" id="anonymizeMarkdown" /><span class="slider"></span></label>
    </div>
  </div>

  <div class="card">
    <h2>对外可见性（仅游戏客户端可放宽）</h2>
    <div class="seg" id="visGroup">
      <button data-v="private">私密</button>
      <button data-v="summary">仅汇总</button>
      <button data-v="public">公开</button>
    </div>
    <div class="row-desc" style="margin-top:8px">说明：网页端只能收紧为私密；设为「仅汇总 / 公开」仅限在此本地插件设置中修改。</div>
  </div>

  <div class="card">
    <h2>绑定邮箱账号</h2>
    <div class="row" style="border-top:none;padding-top:2px">
      <div>
        <div id="boundEmailText">未绑定邮箱账号</div>
        <div class="row-desc" id="boundEmailDesc">可通过「打开查询网站」绑定邮箱，用于网页登录与切换多个游戏账号</div>
      </div>
      <button class="btn danger" id="btnUnbind" style="display:none">解绑</button>
    </div>
  </div>

  <div class="card">
    <h2>快捷操作</h2>
    <div class="actions">
      <button class="btn" id="btnMd">重生成 AGENTS.md</button>
      <button class="btn" id="btnCopyLogin" title="60 秒有效，仅限本人其他设备使用，切勿转发他人">复制登录链接</button>
      <button class="btn" id="btnWeb">履迹网站 · 一键登录</button>
      <a class="btn" href="https://wot.ly.run/offline.html" target="_blank" rel="noopener noreferrer">下载离线版</a>
    </div>
    <div class="toast" id="toast">就绪。</div>
  </div>
</div>

<div class="pop" id="pop">✓ 已复制</div>
<script>
const TOKEN = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);
let currentDir = "";
let popTimer = null;

function showPop(msg, isErr) {
  const el = $("pop");
  el.textContent = msg;
  el.style.color = isErr ? "var(--danger)" : "var(--ok)";
  el.style.borderColor = isErr ? "rgba(239,83,80,.55)" : "rgba(56,193,114,.55)";
  el.classList.add("show");
  clearTimeout(popTimer);
  popTimer = setTimeout(() => el.classList.remove("show"), 2000);
}

function toast(msg, cls) {
  const el = $("toast");
  el.textContent = msg;
  el.className = "toast " + (cls || "");
  if (cls === "ok" || cls === "err") showPop(msg, cls === "err");
}

async function api(path, body) {
  const r = await fetch(path + "?t=" + encodeURIComponent(TOKEN), {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  return r.json();
}

let historyAccount, historyVisibility, historyTimer;
function render(s) {
  historyAccount = s.accountId;
  historyVisibility = s.visibility;
  $("historyBox").hidden = !s.cloudUpload;
  $("historyStatus").textContent = (s.history || {}).message || "";
  $("btnHistory").disabled = !s.hasToken || !!(s.history || {}).running;
  clearTimeout(historyTimer);
  if ((s.history || {}).running) historyTimer = setTimeout(refresh, 3000);
  $("ver").textContent = "v" + (s.version || "-");
  $("acct").textContent = (s.playerName || "-") + "（" + (s.accountId || "-") + "）";
  $("dir").textContent = s.accountDir || "-";
  currentDir = s.accountDir || "";
  renderSync(s);
  $("localExport").checked = !!s.localExport;
  $("tacticalReplay").checked = !!s.tacticalReplay;
  $("shareDiagnostics").checked = !!s.shareDiagnostics;
  $("expireReplay").checked = !!s.expireReplay;
  $("vehicleDiagnostics").checked = !!s.vehicleDiagnostics;
  $("shareDiagnostics").disabled = !(s.localExport && s.tacticalReplay && s.cloudUpload);
  $("mapContribution").checked = !!s.mapContribution;
  $("cloudUpload").checked = !!s.cloudUpload;
  $("anonymizeMarkdown").checked = !!s.anonymizeMarkdown;
  $("btnSync").style.display = s.cloudUpload ? "inline-block" : "none";
  if (s.boundToEmail) {
    $("boundEmailText").textContent = s.boundEmail || "已绑定邮箱账号";
    $("boundEmailDesc").textContent = "已关联网页平台账号，可在左侧切换或在此处直接解绑";
    $("btnUnbind").style.display = "inline-block";
  } else {
    $("boundEmailText").textContent = "未绑定邮箱账号";
    $("boundEmailDesc").textContent = "可通过「打开查询网站」绑定邮箱，用于网页登录与切换多个游戏账号";
    $("btnUnbind").style.display = "none";
  }
  document.querySelectorAll("#visGroup button").forEach((b) => {
    b.classList.toggle("active", b.dataset.v === s.visibility);
  });
}

function renderSync(s) {
  $("tokenState").textContent = ({primary:"原设备",upload:"自动上报 · 只写",temporary:"临时设备",remember:"已记住的设备"})[s.sessionMode] || (s.hasToken?"已连接":"未连接");
  $("deviceArea").hidden=!s.cloudUpload;
  $("devicePair").hidden=!!s.hasToken || !s.sessionMessage;
  $("forgetDevice").hidden=!s.grantId;
  $("deviceNote").textContent=s.sessionUntil ? "会话最晚到期 "+new Date(s.sessionUntil).toLocaleString()+(s.grantId ? " · 仅上报 · 设备编号 "+s.grantId : "") : (s.sessionMessage||"正在等待车库档案，登录后自动申请只写令牌。");
  const paired=!!s.grantId;
  $("fullHistory").dataset.requireRaw=s.sessionMode==="upload"?"1":"0";
  $("forgetDevice").textContent=s.sessionMode==="upload"?"结束本次上报并关闭同步":"结束会话并忘记配对";
  $("btnCopyLogin").disabled=paired;
  $("btnWeb").textContent=paired?"打开履迹网站":"履迹网站 · 一键登录";
  $("btnUnbind").disabled=paired;
  $("mapContribution").disabled=paired;
  document.querySelectorAll("#visGroup button").forEach(b=>b.disabled=paired);

  $("lastSync").textContent = s.lastSyncAt || "从未同步";
  $("pending").textContent = (s.pendingCount || 0) + " 场";
  const ids = s.pendingResults || [];
  $("unsettled").textContent = ids.length + " 场";
  $("unsettledHint").textContent = s.resultQueueError ? "待结算队列读写异常，请检查本机目录。" :
    (ids.length ? "回到车库后自动重试 · 战斗 ID " + ids.slice(0, 4).join("、") + (ids.length > 4 ? " 等" : "") : "");
  const audit = s.replayAudit;
  const gaps = (audit && audit.gaps) || [];
  $("auditState").textContent = !audit ? "等待检查" : audit.running ? "正在核对…" :
    "本次补录 " + audit.imported + " 场 · 近 30 天疑似缺失 " + gaps.length + " 场";
  $("auditDetails").hidden = !gaps.length;
  $("auditGaps").textContent = "录像缺少结算，按开战时间估算，可能与待获取结算重合。\\n" + gaps.join("\\n");
  const r = s.lastBattleUpload || {};
  $("battleTime").textContent = r.at || "暂无记录";
  $("battleArena").textContent = r.arena || "—";
  $("battleReceipt").textContent = r.message ? (r.ok ? "成功 · " : "失败 · ") + r.message : "—";
}
async function pollSync() {
  if (document.hidden) return;
  try {
    const s = await api("/api/status");
    if (s.ok && s.accountId === historyAccount) renderSync(s);
    else if (s.ok) render(s);
  } catch (_) { /* 游戏退出后设置服务会停止 */ }
}
setInterval(pollSync, 10000);
document.addEventListener("visibilitychange", pollSync);

async function refresh() {
  const d = await api("/api/status");
  if (d.ok) render(d);
  else toast(d.message || "获取状态失败", "err");
}

["localExport", "cloudUpload", "mapContribution", "tacticalReplay", "shareDiagnostics", "expireReplay", "vehicleDiagnostics", "anonymizeMarkdown"].forEach((id) => {
  $(id).addEventListener("change", async () => {
    const d = await api("/api/update", { [id]: $(id).checked });
    if (d.ok) { render(d); toast(d.message || "已保存", "ok"); }
    else toast(d.message || "保存失败", "err");
  });
});

document.querySelectorAll("#visGroup button").forEach((b) => {
  b.addEventListener("click", async () => {
    const d = await api("/api/update", { visibility: b.dataset.v });
    if (d.ok) { render(d); toast(d.message || "可见性已更新", "ok"); }
    else toast(d.message || "更新失败", "err");
  });
});

$("btnHistory").addEventListener("click", async () => {
  const full = $("fullHistory").checked;
  if(!full && $("fullHistory").dataset.requireRaw==="1"){
    toast("自动上报设备需要完整结算进行核对。请选择包含完整结算，或在原电脑补传摘要。","err");
    return;
  }
  const scope = full ? "单场摘要和完整结算（含队友及对手信息）" : "单场摘要";
  if (!confirm("确认补传账号 " + historyAccount + " 的" + scope + "？当前设置为 " + historyVisibility + "。public 允许其他登录用户读取已上传的完整结算。")) return;
  $("btnHistory").disabled = true;
  try {
    const d = await api("/api/action", {action:"upload_history", accountId:historyAccount, visibility:historyVisibility, full});
    toast(d.message, d.ok ? "ok" : "err");
  } finally { await refresh(); }
});

async function deviceAction(action){
  const code=$("deviceCode").value.trim();
  $("deviceCode").value="";
  $("pairDevice").disabled=true;
  try{
    const r=await api("/api/action",{action,code,accountId:historyAccount});
    toast(r.message,r.ok?"ok":"err");
    await refresh();
  }finally{$("pairDevice").disabled=false}
}
$("pairDevice").onclick=()=>deviceAction("pair_device");
$("forgetDevice").onclick=()=>deviceAction("forget_device");
$("btnSync").addEventListener("click", async () => {
  $("btnSync").disabled = true;
  $("syncResult").textContent = "正在检查并上报数据，请稍候...";
  toast($("syncResult").textContent);
  try {
    const d = await api("/api/action", { action: "check_sync" });
    $("syncResult").textContent = d.message || "完成";
    toast($("syncResult").textContent, d.ok ? "ok" : "err");
    await refresh();
  } catch (e) {
    $("syncResult").textContent = "无法连接本地插件，请从游戏内重新打开设置。";
  } finally {
    $("btnSync").disabled = false;
  }
});

$("btnDir").addEventListener("click", async () => {
  const d = await api("/api/action", { action: "open_dir" });
  toast(d.message || "已尝试打开目录", d.ok ? "ok" : "err");
});

$("dir").addEventListener("click", async () => {
  if (!currentDir) return;
  let copied = false;
  try {
    await navigator.clipboard.writeText(currentDir);
    copied = true;
  } catch (e) {
    try {
      const ta = document.createElement("textarea");
      ta.value = currentDir;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      copied = document.execCommand("copy");
      document.body.removeChild(ta);
    } catch (e2) {}
  }
  if (copied) {
    const dirEl = $("dir");
    const oldColor = dirEl.style.color;
    dirEl.style.color = "var(--ok)";
    setTimeout(() => { dirEl.style.color = oldColor; }, 1200);
    toast("✓ 已复制目录路径", "ok");
  } else {
    toast("复制失败，请手动选中复制", "err");
  }
});

$("btnMd").addEventListener("click", async () => {
  const d = await api("/api/action", { action: "regen_md" });
  toast(d.message || "已提交重新生成", d.ok ? "ok" : "err");
});

$("btnCopyLogin").addEventListener("click", async () => {
  const button = $("btnCopyLogin");
  button.disabled = true;
  try {
    const d = await api("/api/action", { action: "copy_login" });
    if (!d.ok || !d.url) return toast(d.message || "生成登录链接失败", "err");
    await navigator.clipboard.writeText(d.url);
    toast("登录链接已复制，60 秒内仅可使用一次。请勿转发他人。", "ok");
  } catch (e) { toast("复制失败，请检查同步和剪贴板权限后重试", "err"); }
  finally { button.disabled = false; }
});

$("btnWeb").addEventListener("click", async () => {
  const tab = window.open("about:blank", "_blank");
  if (!tab) return toast("请允许打开新窗口后重试", "err");
  tab.opener = null;
  try {
    const d = await api("/api/action", { action: "open_web" });
    if (!d.ok || !d.url) throw new Error(d.message || "打开失败");
    tab.location.replace(d.url);
    toast(d.message || "已打开查询网站", "ok");
  } catch (e) { tab.close(); toast(e.message || "打开失败", "err"); }
});

$("btnUnbind").addEventListener("click", async () => {
  if (!confirm("确定要解绑当前游戏账号与网页邮箱账号的关联吗？")) return;
  const d = await api("/api/action", { action: "unbind" });
  toast(d.message || "操作完成", d.ok ? "ok" : "err");
  await refresh();
});

refresh();
</script>
</body>
</html>
"""


class LocalSettingsServer(object):
    def __init__(self, get_status_fn, update_fn, action_fn, logger=None):
        self.get_status_fn = get_status_fn
        self.update_fn = update_fn
        self.action_fn = action_fn
        self.logger = logger
        self.token = uuid.uuid4().hex
        self._server = None
        self._thread = None
        self.port = None

    def _log(self, msg):
        if self.logger:
            self.logger(to_unicode(msg))

    def start(self):
        if self._server is not None:
            return self.url()
        owner = self

        class _Handler(http_server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                pass

            def _send(self, code, content_type, body_bytes):
                self.send_response(code)
                self.send_header('Content-Type', content_type)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('Content-Length', str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)

            def _send_json(self, code, obj):
                data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self._send(code, 'application/json; charset=utf-8', data)

            def _auth_ok(self, qs):
                return (qs.get('t') or [''])[0] == owner.token

            def do_GET(self):  # noqa: N802
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                if not self._auth_ok(qs):
                    self._send_json(403, {'ok': False, 'message': 'Forbidden'})
                    return
                if parsed.path in ('/', '/index.html'):
                    self._send(200, 'text/html; charset=utf-8', SETTINGS_HTML.encode('utf-8'))
                    return
                if parsed.path == '/api/status':
                    try:
                        st = owner.get_status_fn()
                        st['ok'] = True
                        st['version'] = __version__
                        self._send_json(200, st)
                    except Exception as exc:
                        self._send_json(500, {'ok': False, 'message': to_unicode(exc)})
                    return
                self._send_json(404, {'ok': False, 'message': 'Not found'})

            def do_POST(self):  # noqa: N802
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                if not self._auth_ok(qs):
                    self._send_json(403, {'ok': False, 'message': 'Forbidden'})
                    return
                try:
                    length = int(self.headers.get('Content-Length', '0') or 0)
                    raw = self.rfile.read(length) if length > 0 else b'{}'
                    body = json.loads(raw.decode('utf-8'))
                except Exception:
                    self._send_json(400, {'ok': False, 'message': 'Bad JSON'})
                    return
                try:
                    if parsed.path == '/api/update':
                        res = owner.update_fn(body)
                        self._send_json(200, res)
                        return
                    if parsed.path == '/api/action':
                        res = owner.action_fn(body)
                        self._send_json(200, res)
                        return
                except Exception as exc:
                    self._send_json(500, {'ok': False, 'message': to_unicode(exc)})
                    return
                self._send_json(404, {'ok': False, 'message': 'Not found'})

        self._server = _ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever)
        self._thread.daemon = True
        self._thread.start()
        self._log('settings server started on 127.0.0.1:{0}'.format(self.port))
        return self.url()

    def url(self):
        if self.port is None:
            return None
        return 'http://127.0.0.1:{0}/?t={1}'.format(self.port, self.token)

    def stop(self):
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
            self._thread = None
            self.port = None
