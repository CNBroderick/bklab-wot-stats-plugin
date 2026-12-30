# -*- coding: utf-8 -*-
# Generated from web/src/pages/tactical-player.html by scripts/sync_replay.py
from __future__ import unicode_literals
PAGE = r'''<!doctype html>
<html lang="zh-CN">
  <meta charset="utf-8" /><meta
    name="viewport"
    content="width=device-width,initial-scale=1"
  /><title>履迹 · 战术回放</title>
  <style>
    * {
      box-sizing: border-box;
    }
    body {
      background: #081319;
      color: #deecf4;
      margin: auto;
      max-width: 1440px;
      padding: 16px;
      font: 14px/1.55 system-ui;
      font-variant-numeric: tabular-nums;
    }
    header,
    .bar,
    .spread {
      display: flex;
      align-items: center;
      gap: 7px;
      flex-wrap: wrap;
    }
    header,
    .spread {
      justify-content: space-between;
    }
    header {
      margin-bottom: 12px;
    }
    b {
      color: #75f3d4;
    }
    h2 {
      margin: 0;
      letter-spacing: 2px;
    }
    button,
    select,
    .btn {
      cursor: pointer;
      font: inherit;
      color: inherit;
      background: #1b303c;
      border: 1px solid #304854;
      padding: 6px 11px;
      border-radius: 6px;
    }
    button:hover,
    .on,
    #play {
      background: #72e6c7;
      color: #08232b;
    }
    main {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 330px;
      gap: 12px;
    }
    section,
    aside {
      background: #10222c;
      border: 1px solid #223b47;
      padding: 12px;
      border-radius: 12px;
      min-width: 0;
    }
    aside {
      contain: size;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    small,
    p,
    summary {
      color: #9ebac8;
    }
    #field {
      width: 100%;
      height: min(68vh, 820px);
      min-height: 440px;
      display: block;
      touch-action: none;
      background: #091820;
      cursor: grab;
      border-radius: 8px;
      margin: 10px 0;
    }
    #field:active {
      cursor: grabbing;
    }
    input {
      accent-color: #74edcc;
    }
    #seek,
    #marks {
      width: 100%;
      display: block;
      margin: 0;
    }
    #marks {
      height: 22px;
    }
    .stats {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 6px;
    }
    .stats div,
    #status {
      background: #091a23;
      padding: 9px;
      border-radius: 7px;
    }
    .stats strong {
      display: block;
      font-size: 21px;
    }
    #feed {
      height: 0;
      flex: 1;
      min-height: 120px;
      overflow: auto;
    }
    #feed button {
      border: none;
      background: none;
      border-radius: 0;
      border-bottom: 1px solid #203b46;
      display: grid;
      width: 100%;
      grid-template-columns: 51px 1fr auto;
      gap: 7px;
      text-align: left;
      padding: 9px 4px;
    }
    #feed button.on,
    #feed button:hover {
      background: #234552;
      color: white;
    }
    #feed small {
      grid-column: 2/4;
    }
    #status {
      min-height: 74px;
    }
    #legend {
      font-size: 13px;
    }
    #clock {
      font-size: 17px;
    }
    details {
      margin: 12px 0;
    }
    summary {
      cursor: pointer;
    }
    #heat {
      background: #233947;
      height: 5px;
    }
    #heat i {
      display: block;
      background: #ffb265;
      height: 100%;
    }
    @media (max-width: 850px) {
      main {
        grid-template-columns: 100%;
      }
      body {
        padding: 6px;
      }
      #field {
        height: 55vh;
        min-height: 340px;
      }
      aside {
        height: 580px;
      }
      button,
      select,
      .btn {
        padding: 5px 7px;
      }
    }
  </style>
  <header>
    <h2><b>履迹</b>　战术回放</h2>
    <div id="nav" class="bar"></div>
    <label class="btn"
      >导入战斗与结算<input
        hidden
        id="files"
        type="file"
        multiple
        accept=".json"
    /></label>
  </header>
  <div id="error" role="alert"></div>
  <section id="intro">
    <h2>选择一场战斗</h2>
    <p>
      拖入 tactical 目录中的 battle.json，可同时加入 settlement.json 或同局 raw
      目录中的战斗编号.json。旧记录建议使用 raw 补齐双方结算。
    </p>
    <label class="btn" for="files">选择本地文件</label>
    <p>仅在浏览器解析。底图来自履迹公开地图，可替换为本地图片。</p>
  </section>
  <main hidden>
    <section>
      <div class="spread">
        <div class="bar">
          <button id="less">−</button><b id="level"></b
          ><button id="more">＋</button><button id="reset">全图</button
          ><button id="follow">跟随自车</button>
        </div>
        <div class="bar">
          <label><input type="checkbox" id="tags" checked />车名和血量</label
          ><label><input type="checkbox" id="trail" checked />轨迹</label
          ><small id="map_label"></small><button id="online">恢复底图</button
          ><label class="btn"
            >选择本地底图<input
              type="file"
              id="bg"
              accept="image/png,image/jpeg"
              hidden
          /></label>
        </div>
      </div>
      <canvas id="field"></canvas>
      <div class="spread" id="legend">
        <span
          >⬟ 自车　<b>● 友方</b>　<span style="color: #ff897d">◆ 敌方</span
          >　<span style="color: #ffd47b">✦ 交火</span></span
        ><small id="count"></small>
      </div>
      <canvas id="marks"></canvas
      ><input type="range" step=".01" min="0" id="seek" />
      <div class="spread" style="margin-top: 10px">
        <div class="bar">
          <button id="play">▶ 播放</button><button id="back">−5 秒</button
          ><button id="fwd">＋5 秒</button
          ><select id="speed">
            <option value=".5">0.5×</option>
            <option value="1">1×</option>
            <option value="2" selected>2×</option>
            <option value="4">4×</option>
            <option value="8">8×</option>
          </select>
        </div>
        <b id="clock"></b><button id="peak">跳到交火</button>
      </div>
    </section>
    <aside>
      <div class="spread">
        <strong id="title"></strong><small id="hp"></small>
      </div>
      <div class="stats" id="stats"></div>
      <div id="heat"><i></i></div>
      <div id="status"></div>
      <div class="spread">
        <b>事件时间轴</b
        ><select id="filter">
          <option>重点事件</option>
          <option>扣血</option>
          <option>输出</option>
          <option>开炮</option>
          <option>协助</option>
          <option>消耗品与弹震</option>
          <option>全部事件</option>
        </select>
      </div>
      <div id="feed"></div>
      <small id="note"></small>
    </aside>
  </main>
  <style>
    [hidden] {
      display: none !important;
    }
    #intro {
      padding: 64px 24px;
      text-align: center;
    }
    #error {
      color: #ff8479;
    }
    #roster {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
    }
    .ally {
      --team: #75ead2;
      --wash: #20463f;
    }
    .enemy {
      --team: #ff9189;
      --wash: #493136;
    }
    h3 {
      color: var(--team);
      margin: 8px 0;
    }
    .row {
      font-size: 13px;
      display: grid;
      grid-template-columns: minmax(0, 1fr) 94px 38px 48px 46px 36px;
      gap: 4px;
      text-align: right;
      width: 100%;
      padding: 7px 6px;
      border: 0;
      border-radius: 0;
      border-bottom: 1px solid #2c414b;
      background: linear-gradient(
        90deg,
        var(--wash) var(--fill, 0%),
        #0c1b24 var(--fill, 0%)
      );
    }
    .row span:first-child {
      text-align: left;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      color: var(--team);
    }
    .row:hover,
    .picked {
      outline: 1px solid var(--team);
      color: white;
      background: #203a47;
    }
    .lost {
      opacity: 0.62;
    }
    .headings {
      color: #9ebac8;
    }
    #teams {
      margin-top: 12px;
    }
    #teams p {
      margin: 4px 0;
    }
    #teams label {
      cursor: pointer;
    }
    @media (max-width: 1040px) {
      .row {
        grid-template-columns: minmax(0, 1fr) 78px 28px 33px 33px 25px;
        font-size: 12px;
      }
    }
    @media (max-width: 800px) {
      #roster {
        gap: 5px;
      }
      .row {
        grid-template-columns: 1fr 1fr;
        gap: 2px;
        padding: 6px 3px;
      }
      .row span:first-child {
        grid-column: 1/3;
      }
      .row span:nth-child(2),
      .row span:nth-child(4) {
        text-align: left;
      }
      .row:not(.headings) span:nth-child(4):before {
        content: "伤 ";
      }
      .row:not(.headings) span:nth-child(5):before {
        content: "助 ";
      }
      .row:not(.headings) span:nth-child(6):before {
        content: "杀 ";
      }
    }
  </style>
  <section id="teams" hidden>
    <div class="spread">
      <b>双方战况</b
      ><label><input type="checkbox" id="final" /> 查看全局结算</label>
    </div>
    <p>
      默认随时间显示已观测伤害与击毁。半透明为最后已知状态，—
      表示没有记录。点击车名定位。协助显示结算中的点亮、断履与弹震合计。观测输出超过结算时标为待核。
    </p>
    <div id="roster"></div>
  </section>
  <script type="application/json" id="embedded">
    null
  </script>
  <script type="application/json" id="result">
    null
  </script>
  <script>
    const D = [],
      $ = (id) => document.getElementById(id),
      c = $("field"),
      ctx = c.getContext("2d"),
      mint = "#6de4c8",
      red = "#ff8479",
      gold = "#ffd079",
      white = "#f2faff",
      blue = "#82c6ff",
      clamp = (x, a, b) => Math.min(b, Math.max(a, x)),
      fmt = (t) =>
        Math.floor(t / 60) + ":" + ("0" + Math.floor(t % 60)).slice(-2),
      col = (k) =>
        k === "扣血" || k === "阵亡"
          ? red
          : k === "输出"
            ? gold
            : k === "协助"
              ? mint
              : blue;
    let g,
      t = 0,
      run = false,
      zoom = 1,
      cx = 0,
      cz = 0,
      follow = false,
      W,
      H,
      K,
      focus,
      labels = [],
      hits = [],
      feed = [],
      current = -2,
      last = 0,
      which = 0,
      images = [],
      pressed = new Map(),
      anchor = null;
    const name = (i) => g.names[i] || "",
      color = (i) =>
        i === g.me ? white : g.teams[i] === g.teams[g.me] ? mint : red,
      point = (x, z) => [W / 2 + (x - cx) * K, H / 2 - (z - cz) * K];
    function index(a, v) {
      let l = 0,
        h = a.length;
      while (l < h) {
        let m = (l + h) >> 1;
        if (a[m][0] <= v) l = m + 1;
        else h = m;
      }
      return l - 1;
    }
    function reset() {
      zoom = 1;
      cx = (g.bounds[0][0] + g.bounds[1][0]) / 2;
      cz = (g.bounds[0][1] + g.bounds[1][1]) / 2;
      follow = false;
      focus = null;
      draw();
    }
    function resize() {
      W = c.clientWidth;
      H = c.clientHeight;
      let q = Math.min(devicePixelRatio, 2);
      c.width = W * q;
      c.height = H * q;
      ctx.setTransform(q, 0, 0, q, 0, 0);
      draw();
    }
    function scale(z, x = W / 2, y = H / 2) {
      let k = clamp(z, 1, 12) / zoom;
      if (!follow) {
        cx += ((x - W / 2) * (1 - 1 / k)) / K;
        cz -= ((y - H / 2) * (1 - 1 / k)) / K;
      }
      zoom *= k;
      draw();
    }
    function jump(v) {
      t = clamp(v, 0, g.end);
      draw();
    }
    function toggle() {
      if (t >= g.end) t = 0;
      run = !run;
      last = performance.now();
      draw();
    }
    function init(j) {
      $("intro").hidden = true;
      document.querySelector("main").hidden = false;
      $("teams").hidden = false;
      $("final").checked = false;
      $("final").disabled = !Object.keys(D[j].final).length;
      cells.clear();
      which = j;
      g = D[j];
      run = false;
      t = 0;
      current = -2;
      $("nav").replaceChildren();
      D.forEach((d, i) => {
        let b = document.createElement("button");
        b.textContent = d.title;
        b.className = j === i ? "on" : "";
        b.onclick = () => init(i);
        $("nav").append(b);
      });
      $("title").textContent = g.title;
      $("note").textContent = g.summaryText;
      $("seek").max = g.end;
      $("filter").value = "重点事件";
      $("heat").style.visibility = g.heat.length ? "visible" : "hidden";
      reset();
      list();
      resize();
      let bar = $("marks");
      bar.width = 1200;
      bar.height = 26;
      let pen = bar.getContext("2d");
      for (let e of g.events)
        if (["输出", "扣血", "协助", "阵亡"].includes(e.kind)) {
          pen.fillStyle = col(e.kind);
          pen.fillRect(
            (e.sec / g.end) * 1200,
            e.kind === "扣血" ? 0 : 12,
            4,
            14,
          );
        }
    }
    function list() {
      if (!g) return;
      current = -2;
      let f = $("filter").value;
      feed = g.events.filter(
        (e) =>
          f === "全部事件" ||
          e.kind === f ||
          (f === "重点事件" &&
            [
              "扣血",
              "输出",
              "协助",
              "阵亡",
              "击毁",
              "消耗品状态",
              "弹震开始",
              "弹震解除",
            ].includes(e.kind)) ||
          (f === "消耗品与弹震" && /弹震|消耗品/.test(e.kind)),
      );
      $("feed").replaceChildren();
      for (let e of feed) {
        let b = document.createElement("button");
        for (let [i, text] of [
          fmt(e.sec),
          e.kind + " " + (e.other === g.me ? "" : name(e.other)),
          e.damage || "",
        ].entries()) {
          let s = document.createElement("span");
          s.textContent = text;
          if (i !== 0) s.style.color = col(e.kind);
          b.append(s);
        }
        if (e.detail.manual) {
          let s = document.createElement("small");
          s.textContent = e.detail.manual.split("。")[0];
          b.append(s);
        }
        b.onclick = () => {
          run = false;
          focus = null;
          jump(e.sec + 0.005);
          mark(feed.indexOf(e));
        };
        $("feed").append(b);
      }
      draw();
    }
    function mark(i) {
      if (current === i) return;
      let el = $("feed");
      el.children[current]?.classList.remove("on");
      current = i;
      let b = el.children[i];
      if (b) {
        b.classList.add("on");
        el.scrollTop +=
          b.getBoundingClientRect().top -
          el.getBoundingClientRect().top -
          el.clientHeight * 0.35;
      } else el.scrollTop = 0;
    }
    function line(x, y, u, v, clr, w = 1) {
      ctx.strokeStyle = clr;
      ctx.lineWidth = w;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(u, v);
      ctx.stroke();
    }
    function circle(x, y, r, clr) {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.strokeStyle = clr;
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    const hpText = (i, n) => (n ?? "—") + " / " + (g.maxHp[i] ?? "—");
    const maps = {"01_karelia":["卡累利阿","bec47ea033ee3a9655fa79ef06da038a13a0ba84a4f1c6b7dd1c830917313259"],"02_malinovka":["马利诺夫卡","0c423af445e732bbde7c1f5fca2a9d90233efda8cb3988c7a1d9f82b158966d6"],"03_campania_big":["坎帕尼亚","fe6ae343378fdbc736c4b8813a3e341c863a5c09d235c90636e4df10ba148ba8"],"04_himmelsdorf":["锡默尔斯多夫","2c3696526c0140c4bea889e19c5aa983cb3a7119851c77127cb35b67ef01e7ad"],"05_prohorovka":["普罗霍洛夫卡","7f5db675dda0dabca40cde4b6bb8e2a786dfe8d4cedf9e525f64cd11ec38180b"],"06_ensk":["安斯克","0ab0185b38940f1510df0cbcb5998738771352eec648e1eb86b1ed96ed038a38"],"06_ensk_big":["安斯克地区","ba6eb693a209614e28eb43d12498453fb40694df18d452afa297b3f67462900b"],"07_lakeville":["拉斯威利","af96048ec226f43cba0cbba2f5979b05798902b7aff306788c2b69c2d90ef081"],"08_ruinberg":["鲁别克","eca52ecf15646c22afaf1bcb8574826156bd5a87bae06498eef1b93fabf71cad"],"08_ruinberg_sm24":["劳尔贝格","16e11a29a51caff884b0c29b7e481951c535618aeed4b9beef40e34f8e508f41"],"101_dday":["诺曼底","3bd485f82fcb56708add73c561dec1f0c20ca4148db14f665ada9e7c206a96ee"],"101_dday_sm24":["奥马哈海滩","d8d3eea7bf57a49c0843808e3b5ebf637d111e96f547e76e215b0f236719dbac"],"105_germany":["文化之都","351c2937e3a9abf816c1175ffde69c84cd90307ae06406267bb7378c0e1f057c"],"105_germany_sm24":["法伦施塔特","34017b91b471b289dc3250f353c6842c83dc7f63ff29baf9f6435b5ae6d0d0a7"],"108_normandy_nom":["奥得河","e475cbb933ddb898900fb921a10f4df26eb61fd8d1e922a4f10a3f541aad91b7"],"10_hills":["湖边的角逐","ef6e4bf5f8826f9c076a097f94902c07634adabab9d23ed47a103f88f4ece236"],"112_eiffel_tower_ctf":["浪漫之城","128fbec62d5a43a8120326237a40b2a7ac82a5dc1c0317063d9df87275bfb53c"],"114_czech":["布拉格","590c3a5f28aaa34d2089aca0a577677cd9eb3d584d6f9282245704985873edb8"],"115_sweden":["冰川之地","779365158766f9d0902bd2f4f2032892e6976c76845ae3934d4767606f701f21"],"115_sweden_comp7_nb":["冰川之地: 夜间","779365158766f9d0902bd2f4f2032892e6976c76845ae3934d4767606f701f21"],"11_murovanka":["穆勒万卡","337dc4419ac94e0c7f4f15f43837efe018b9a01e92bd8e74a8c2c6222e90b99d"],"120_graf_zeppelin":["努德斯卡尔","398ece5ff908229b0056ab2cd2061328703f1a1a0ceff2853f9d116e1159fc5f"],"120_graf_zeppelin_ls26_2":["120_graf_zeppelin_ls26_2","b3594775a917ccfbc83d0e6c69ec612b0f4bdae8f93e694fa1ddd0ae1634b449"],"120_graf_zeppelin_scc":["努德斯卡尔","354acd0975eaa9a50b56ec18d9102c96ac129402ac63ba1abb624601a54d5548"],"121_lost_paradise_v":["牡蛎湾","bf7cec0aff6e049e2b1b1681548e29d323d0d858dc1a00cca83d5290ab178aa6"],"127_japort":["避风港","f958edb715da2811dba192aab55dc0aed857a5c7d0f194f66b7119c0770b89cf"],"128_last_frontier_v":["前哨","14c7ba838a4f588b7ce274b40d1d4df273002ee2dd3b88644eff5e63a9fc1afa"],"128_last_frontier_v_comp7_nb":["前哨: 夜间","14c7ba838a4f588b7ce274b40d1d4df273002ee2dd3b88644eff5e63a9fc1afa"],"13_erlenberg":["埃勒斯堡","e56af7dff07e77847e2bfd8e1281b26b6bf0c5eeb3d132f8e9f1c9830e1c7b57"],"14_siegfried_line":["齐格菲防线","d89af7d8ec654d00d47081b06858d6fce92a8bd7118f9c9ddf86a58b6cf028da"],"14_siegfried_line_ls26_1":["14_siegfried_line_ls26_1","c7f94328fab66c8b97c5f03e61854040dcdb6039eac7031f5f2a7403643a2840"],"14_siegfried_line_nom":["西部防线","f302777694f83b9822fedde01a12fc184974692d4e105921161baffe0e8eb5c5"],"17_munchen":["慕尼黑","6d77800d431a29443bed577fe62e4d0bde37c07be10f8679a61b6525b2016fe8"],"18_cliff":["海岸争霸","a1a2e564b532388ec1a2a9a6d211bd3494759f121b627673a5df9abd2cc3786f"],"19_monastery":["小镇争夺战","c86047c4e984f4d24f48a0ba3be0e8fb2f2c2ffb3c71041378ee305ecfd69ac7"],"208_bf_epic_normandy":["诺曼底","c0f63111b5b871e9c05294e71824fffe6fcaa75a812bd59bd098078972085d32"],"209_wg_epic_suburbia":["发电厂","e2cfb33033f0ba8b936565c529c29c068bd3e73b2262986cdf7600884ec6105e"],"210_bf_epic_desert":["海市蜃楼","326b3d636760b8b64f4a4cc695f153a94e9af905e7fb6034ff5efa4c40419c7f"],"212_epic_random_valley":["尼德堡","a93b5e9e074ed14a38be26ef5eaf1a9327be0580b2d30078d6385fe192311282"],"212_epic_random_valley_sm25":["尼德堡","e07e262aeaaca774ac0a54e0d4305815ec6a9669b4ae02670886cb50ebf834b1"],"217_er_alaska":["克朗代克","f9cc89442a993d2c75c14bda47f0d29369aa7ed43281bebe57beeeec03101678"],"227_gift_defend":["礼物工厂","7eab182f4031450ca2fd83fe6533d1b0a2f06e4034622172d67101a3638f48f7"],"229_last_gift_standing_improved":["纸质空间","291ce338c1ae4c6803aa9056c00c9fa5ebbce0b23402427b8b4769e492ca374a"],"23_westfeld":["韦斯特菲尔德","94a418696c133700d4c8dce97a3ea2f305dee0308f06d1f3d58d95f280890743"],"250_br_battle_city2-1":["梦境之地","bd89380f0bd1614176875d743821e57338458d7cf48e0392a3c64cb51595f387"],"251_br_battle_city3":["阿尔扎吉 4.04","d1f287b697eebf60e6c2fd2e4c532344143e83de3fa9d72b9baa24a22db9f9fe"],"252_br_battle_city4":["菲努菲尔","9aa46953b89bf8cd1be3109d1e106e5dd4dcb5a1d222c61c7ec10f227d0a9830"],"28_desert":["荒漠小镇","2a7dc37181960ed949d4cd0ad046bf1b64e9ec72bbf891a12c3f28b35b1cfbb7"],"28_desert_comp7_nb":["荒漠小镇: 夜间","2a7dc37181960ed949d4cd0ad046bf1b64e9ec72bbf891a12c3f28b35b1cfbb7"],"29_el_hallouf":["埃里-哈罗夫","15d9170783d1f0fab16bd5b3ef587e68f8b4cbd387c347bd76382d243d7096c3"],"31_airfield":["阿拉曼机场","67df7c939fb7a75d3949ef04b0665996be63ba24c1a0420a72d98b43bd3f3e19"],"33_fjord":["北欧峡湾","720b3d3cf4cc39781b13f004438dc4dfdf381d5c0d75be86f4eff1996998c298"],"34_redshire":["斯特拉特福","e20551108a8593f58d8a334c66d0a127434f108fd8912f95ed0b8ae1f457dafa"],"35_steppes":["荒蛮之地","85854ee887081fca6dc909033a0313067ddfa0ae91019207d05c6722c9e390c0"],"35_steppes_comp7_nb":["荒蛮之地: 夜间","85854ee887081fca6dc909033a0313067ddfa0ae91019207d05c6722c9e390c0"],"36_fishing_bay":["费舍尔湾","0681f65f80fa92ee138aa07a1731bac85c9fcf869c6aacd29d937403d97723ad"],"37_caucasus":["胜利之门","dbcc60c0259c68e6db33d4eeb9f75fec86b9d8981a5cac7af0d575f83145c255"],"38_mannerheim_line":["极地冰原","8393451b955fefeac54c73bbd399992ef08ad302ac906b99edf2521d8f0aecbf"],"44_north_america":["里夫奥克斯","bd698ad883a31a95d066bfe07715f1349e93e107948a124a61f38486f1d31fc5"],"45_north_america":["州际公路","b006003e0c81a558fdd40ed5da040faf277893ea2766edb7a5b7ef0ea682a393"],"47_canada_a":["寂静海岸","02c9ce7a121525014914c9576337b0be01240a5016115357b17241bb553db464"],"59_asia_great_wall":["钢铁壁垒","737485cd7246518c751c290dd0a31182f2ee6468d42d4886a09d2caf7f9674f9"],"60_asia_miao":["乌蒙雄山","3630adf36dae6af31358fde483e3560742df1b1cb699801f11a0cad5d426f101"],"63_tundra":["喀秋莎","7e8e6bddf724bc19b2ab4b51b88bbd61e74a37568744096247959d3e79a0d320"],"95_lost_city_ctf":["魅影小镇","aa71c7ee370353f55e49c137b8cfe8a42a68974acb48058b8a47f3d6b0dcc6b4"],"99_poland":["斯杜季昂奇","909bbeb1b10c72181fe4496701aed456970aa13aea3d1c561a922205dfe8f597"],"h33_battle_royale_2021":["h33_battle_royale_2021","b3d7b34226afdcccf0661e87a908f5c967d231bf508711c5bf189bfde7c16077"],"hangar_v4":["hangar_v4","b3d7b34226afdcccf0661e87a908f5c967d231bf508711c5bf189bfde7c16077"],"hangar_v4_advent_2027":["hangar_v4_advent_2027","b3d7b34226afdcccf0661e87a908f5c967d231bf508711c5bf189bfde7c16077"],"hangar_v4_last_stand":["hangar_v4_last_stand","b3d7b34226afdcccf0661e87a908f5c967d231bf508711c5bf189bfde7c16077"]};
    let source, settlement;
    function prepare(d, s) {
      if (
        !d?.review ||
        !d.scene?.length ||
        !d.pose?.length ||
        !d.teams ||
        !d.vehicleNames ||
        !d.bounds ||
        typeof d.arenaUniqueID !== "string"
      )
        throw Error("请选择包含场景的 battle.json");
      if (
        !d.scene.every(
          ([ts, pts]) =>
            Number.isFinite(ts) &&
            Array.isArray(pts) &&
            pts.length <= 128 &&
            pts.every(
              (p) =>
                Array.isArray(p) && [p[0], p[1], p[3]].every(Number.isFinite),
            ),
        ) ||
        !d.pose.every((p) => Array.isArray(p) && Number.isFinite(p[0]))
      )
        throw Error("位置快照格式错误");
      const start = d.review.start,
        me = d.selfEntity,
        key = d.map,
        m = Object.hasOwn(maps, key) ? maps[key] : null;
      if (
        !Number.isFinite(start) ||
        ![0, 1].every((j) => d.bounds[1][j] > d.bounds[0][j])
      )
        throw Error("缺少有效的战场边界");
      if (s && String(s.arenaUniqueID) !== d.arenaUniqueID)
        throw Error("结算与回放的战斗编号不一致");
      let final = {},
        winner,
        duration;
      if (s?.vehicles) {
        if (s.vehicles[me]?.[0]?.typeCompDescr !== d.vehicle)
          throw Error("战车不匹配");
        for (const [id, rows] of Object.entries(s.vehicles))
          if (rows.length === 1) final[id] = rows[0];
        winner = s.common?.winnerTeam;
        duration = s.common?.duration;
      } else if (s?.status === "matched") {
        final = s.roster || {};
        winner = s.winnerTeam;
        duration = s.duration;
      }
      const maxHp = { ...d.vehicleMaxHp };
      for (const [id, v] of Object.entries(final))
        if (v.maxHealth > 0) maxHp[id] = v.maxHealth;
      maxHp[me] ??= d.pose[0][8];
      const scenes = d.scene.map(([ts, points]) => [
        ts - start,
        points.map((p) => [+p[0], p[1], p[3], p[4], p[7]]),
      ]);
      const pose = d.pose.map((p) => [
        p[0] - start,
        p[1],
        p[3],
        p[4],
        p[7],
        p[11] || 0,
      ]);
      const heat = d.isAres ? d.samples.map((p) => [p[0] - start, p[3]]) : [];
      const has_loss = d.review.events.some((e) => e.kind === "实际扣血");
      const events = d.review.events
        .filter((e) => e.sec >= 0 && (!has_loss || e.kind !== "受击"))
        .map((e) => ({
          ...e,
          damage: Number(e.damage) || 0,
          detail: { manual: String(e.detail?.manual || "") },
          kind: ["实际扣血", "受击"].includes(e.kind) ? "扣血" : e.kind,
        }))
        .sort((a, b) => a.sec - b.sec);
      const damages = [],
        deaths = {},
        killers = {};
      for (const [ts, k, p] of d.events) {
        if (k === "onVehicleKilled") {
          deaths[p[0]] = ts - start;
          killers[p[0]] = [ts - start, p[1]];
        }
        if (
          k === "onVehicleHealthChanged" &&
          p[2] > 0 &&
          d.teams[p[0]] &&
          d.teams[p[1]] &&
          d.teams[p[0]] !== d.teams[p[1]]
        )
          damages.push([ts - start, p[1], +p[2]]);
      }
      const end = Math.max(
        1,
        scenes.at(-1)[0],
        pose.at(-1)[0],
        events.at(-1)?.sec || 0,
      );
      const tracks = Object.create(null);
      for (const [ts, points] of scenes)
        for (const p of points) (tracks[p[0]] ??= []).push([ts, p]);
      const title = (m?.[0] || key) + " · " + (d.vehicleNames[me] || "本车");
      return {
        title,
        me,
        names: d.vehicleNames,
        teams: d.teams,
        bounds: d.bounds,
        maxHp,
        scenes,
        pose,
        heat,
        events,
        damages,
        deaths,
        killers,
        end,
        tracks,
        final,
        winner,
        duration,
        map: m,
        bg: d.bg,
        summaryText:
          (s?.totals?.shots != null
            ? "结算射击 " + s.totals.shots + " 发。"
            : d.review.stats?.rounds
              ? "记录 " + d.review.stats.rounds + " 发。"
              : "") +
          (duration > end + 3
            ? "采集至 " + fmt(end) + "，全局 " + fmt(duration) + "。"
            : "") +
          (Object.keys(final).length
            ? "已匹配官方结算。"
            : "缺少全员结算，可加入同局 raw 文件。") +
          "虚线连接观测位置，不代表实际弹道。",
      };
    }
    function display(d, s) {
      const view = prepare(d, s);
      source = d;
      settlement = s;
      D[0] = view;
      images = [];
      init(0);
      build_roster();
      draw();
      load_map();
    }
    async function load_files(files) {
      try {
        if (files.length < 1 || files.length > 2)
          throw Error("每次选择一局和一份可选结算");
        const data = await Promise.all(
          Array.from(files).map(async (f) => {
            if (f.size > 48 * 1024 * 1024) throw Error("单文件超过 48 MB");
            return JSON.parse((await f.text()).replace(/^\uFEFF/, ""));
          }),
        );
        const d = data.find((x) => x?.scene),
          s = data.find((x) => x?.status || x?.vehicles);
        if ((!d && !s) || (data.length === 2 && !(d && s)))
          throw Error("请选择 battle.json 与 settlement.json 或 raw 文件");
        display(d || source, s);
        $("error").textContent = "";
      } catch (e) {
        $("error").textContent = e.message;
      }
    }
    $("files").onchange = (e) => {
      load_files(e.target.files);
      e.target.value = "";
    };
    ondragover = (e) => e.preventDefault();
    ondrop = (e) => {
      e.preventDefault();
      load_files(e.dataTransfer.files);
    };
    let serial = 0;
    function load_map(file) {
      const n = ++serial,
        im = new Image(),
        url = file ? URL.createObjectURL(file) : null;
      const auto = g?.map
        ? "https://wot.ly.run/assets/maps/" + g.map[1] + ".png"
        : null;
      $("map_label").textContent = "加载底图…";
      im.onload = () => {
        if (url) URL.revokeObjectURL(url);
        if (n !== serial) return;
        images[0] = im;
        $("map_label").textContent = file
          ? "自选底图"
          : im.src.startsWith("data:")
            ? "内置底图"
            : "在线底图";
        draw();
      };
      im.onerror = () => {
        if (url) URL.revokeObjectURL(url);
        if (n !== serial) return;
        if (
          !file &&
          !im.src.startsWith("data:") &&
          g?.bg?.startsWith("data:image/png;base64,")
        ) {
          im.src = g.bg;
          return;
        }
        $("map_label").textContent = "底图不可用，可自选图片";
      };
      if (url || auto) im.src = url || auto;
      else im.onerror();
    }
    $("bg").onchange = (e) => {
      if (e.target.files[0]) load_map(e.target.files[0]);
      e.target.value = "";
    };
    $("online").onclick = () => load_map();
    let cells = new Map();
    function node(tag, parent, text, cls = "") {
      const el = document.createElement(tag);
      el.className = cls;
      el.textContent = text;
      parent.append(el);
      return el;
    }
    function build_roster() {
      cells.clear();
      $("roster").replaceChildren();
      for (const team of [1, 2]) {
        const side = node(
          "div",
          $("roster"),
          "",
          team === g.teams[g.me] ? "ally" : "enemy",
        );
        const ids = Object.keys(g.teams)
          .map(Number)
          .filter((id) => g.teams[id] === team);
        const title = node(
          "h3",
          side,
          team +
            " 队 · " +
            (team === g.teams[g.me] ? "我方" : "敌方") +
            "　" +
            (g.winner == null
              ? "待结算"
              : g.winner === 0
                ? "平局"
                : g.winner === team
                  ? "胜"
                  : "败"),
        );
        const head = node("div", side, "", "row headings");
        for (const text of [
          "战车",
          "剩余 / 上限",
          "状态",
          "输出",
          "协助",
          "击毁",
        ])
          node("span", head, text);
        for (const id of ids) {
          const row = node("button", side, "", "row");
          node("span", row, (id === g.me ? "★ " : "") + name(id));
          const hp = node("span", row, ""),
            state = node("span", row, ""),
            out = node("span", row, ""),
            assist = node("span", row, ""),
            kills = node("span", row, "");
          cells.set(id, { row, hp, state, out, assist, kills });
          row.onclick = () => {
            focus = id;
            follow = false;
            const tr = g.tracks[id] || [],
              p = tr[index(tr, t)]?.[1];
            if (p) {
              cx = p[1];
              cz = p[2];
              zoom = Math.max(zoom, 2);
            }
            draw();
          };
        }
      }
    }
    function show_roster(cars, dead, outputs, kills) {
      const by_id = new Map(cars.map((p) => [p[0], p])),
        finish = $("final").checked;
      for (const [id, v] of cells) {
        const p = by_id.get(id),
          r = g.final[id],
          n = finish ? r?.health : dead.has(id) ? 0 : p?.[4];
        const hp = n == null ? null : Math.max(0, n);
        const status = finish
          ? r
            ? r.deathCount || hp === 0
              ? "击毁"
              : "存活"
            : "未知"
          : dead.has(id)
            ? "击毁"
            : p
              ? p[5]
                ? "失联"
                : "可见"
              : "未见";
        const out = finish ? r?.damageDealt : outputs[id],
          k = finish ? r?.kills : kills[id];
        const support =
          finish &&
          r &&
          [
            r.damageAssistedRadio,
            r.damageAssistedTrack,
            r.damageAssistedStun,
          ].every(Number.isFinite)
            ? r.damageAssistedRadio +
              r.damageAssistedTrack +
              r.damageAssistedStun
            : undefined;
        const key = [hp, status, out, k, support, finish, focus === id].join(
          "|",
        );
        if (key === v.key) continue;
        v.key = key;
        v.hp.textContent = hpText(id, hp);
        v.state.textContent = status;
        v.out.textContent =
          !finish && r?.damageDealt != null && out > r.damageDealt
            ? "待核"
            : (out ?? "—");
        v.assist.textContent = support ?? "—";
        v.kills.textContent = k ?? "—";
        v.row.style.setProperty(
          "--fill",
          (hp && g.maxHp[id] ? Math.min(100, (hp / g.maxHp[id]) * 100) : 0) +
            "%",
        );
        v.row.classList.toggle("lost", status === "失联" || status === "击毁");
        v.row.classList.toggle("picked", focus === id);
      }
    }
    $("final").onchange = draw;

    function renderLabels(vehicles) {
      let font = W < 520 ? 11 : 12;
      ctx.font = "600 " + font + "px system-ui";
      ctx.textBaseline = "middle";
      ctx.textAlign = "center";
      let boxes = vehicles.map((v) => [v.x - 10, v.y - 10, 20, 20]);
      labels = [];
      for (let v of vehicles) {
        let w = Math.max(
            ctx.measureText(name(v.id)).width + 12,
            font * 6.9 + 10,
          ),
          h = font * 2 + 12,
          spot;
        let free = (x, y) =>
          x > 1 &&
          x + w < W - 1 &&
          y > 1 &&
          y + h < H - 1 &&
          !boxes.some(
            ([a, b, c, d]) =>
              x < a + c + 2 && x + w + 2 > a && y < b + d + 2 && y + h + 2 > b,
          );
        for (let r = 16; r < 220 && !spot; r += 13)
          for (let i of [-1, 1, 0, 2, -0.5, -1.5, 0.5, 1.5]) {
            let a = (i * Math.PI) / 2,
              x = v.x + Math.cos(a) * (r + w / 2) - w / 2,
              y = v.y + Math.sin(a) * (r + h / 2) - h / 2;
            if (free(x, y)) {
              spot = [x, y];
              break;
            }
          }
        if (!spot) {
          for (let y = 3; y < H - h && !spot; y += h + 3)
            for (let x = 3; x < W - w; x += 10)
              if (free(x, y)) {
                spot = [x, y];
                break;
              }
        }
        ctx.globalAlpha = 1;
        if (!spot) continue;
        let [x, y] = spot;
        boxes.push([x, y, w, h]);
        labels.push({ ...v, a: x, b: y, w, h });
        ctx.globalAlpha = v.p[5] ? 0.42 : 1;
        line(
          v.x,
          v.y,
          clamp(v.x, x, x + w),
          clamp(v.y, y, y + h),
          color(v.id) + "ba",
          1,
        );
      }
      for (let v of labels) {
        ctx.globalAlpha = v.p[5] ? 0.5 : 1;
        ctx.fillStyle = "#061118ed";
        ctx.fillRect(v.a, v.b, v.w, v.h);
        ctx.fillStyle = color(v.id);
        ctx.font = "600 " + font + "px system-ui";
        ctx.fillText(name(v.id), v.a + v.w / 2, v.b + font / 2 + 4);
        let n = v.p[4],
          ratio = g.maxHp[v.id] ? clamp(n / g.maxHp[v.id], 0, 1) : 0;
        ctx.fillStyle = "#f4f8fb";
        ctx.font = "bold " + font + "px Consolas,monospace";
        ctx.fillText(
          hpText(v.id, n),
          v.a + v.w / 2,
          v.b + v.h - 7 - font / 2,
          v.w - 5,
        );
        ctx.fillStyle = "#344854";
        ctx.fillRect(v.a + 3, v.b + v.h - 4, v.w - 6, 3);
        ctx.fillStyle = ratio < 0.25 ? "#ffb04a" : color(v.id);
        ctx.fillRect(v.a + 3, v.b + v.h - 4, (v.w - 6) * ratio, 3);
      }
      ctx.globalAlpha = 1;
    }
    function draw() {
      if (!g || !W) return;
      if (!g.routes) {
        let routes = Object.create(null);
        for (let [ts, pts] of g.scenes)
          for (let p of pts) {
            if (p[0] === g.me) continue;
            let ar = (routes[p[0]] ??= []);
            ar.push([
              ts,
              p[1],
              p[2],
              !ar.length ||
                ts - ar.at(-1)[0] > 0.8 ||
                Math.hypot(ar.at(-1)[1] - p[1], ar.at(-1)[2] - p[2]) > 35,
              color(p[0]) === mint,
            ]);
          }
        g.routes = Object.values(routes);
      }
      let s = g.scenes,
        i = Math.max(0, index(s, t)),
        [u, ps] = s[i],
        [v, ns] = s[i + 1] || [u, []],
        mix = v > u && v - u < 0.85 ? clamp((t - u) / (v - u), 0, 1) : 0;
      let me = g.pose[Math.max(0, index(g.pose, t))],
        alive =
          t >= g.pose[0][0] &&
          t <= g.pose.at(-1)[0] + 0.08 &&
          !(g.deaths[g.me] <= t);
      if (follow && alive) {
        cx = me[1];
        cz = me[2];
      }
      let [[a, b], [d, e]] = g.bounds,
        span_world = Math.max(d - a, e - b);
      K = ((Math.min(W, H) - 34) * zoom) / span_world;
      let hw = Math.min((d - a) / 2, (W / 2 - 17) / K),
        hh = Math.min((e - b) / 2, (H / 2 - 17) / K);
      cx = clamp(cx, a + hw, d - hw);
      cz = clamp(cz, b + hh, e - hh);
      ctx.clearRect(0, 0, W, H);
      ctx.save();
      let [l, top] = point(a, e),
        size = span_world * K;
      ctx.fillStyle = "#112934";
      ctx.fillRect(l, top, size, size);
      if (images[which]) {
        ctx.globalAlpha = 0.76;
        ctx.drawImage(images[which], l, top, size, size);
        ctx.globalAlpha = 1;
      }
      ctx.save();
      ctx.beginPath();
      ctx.rect(l, top, size, size);
      ctx.clip();
      if ($("trail").checked)
        for (let traj of g.routes) {
          ctx.beginPath();
          for (let p of traj) {
            if (p[0] > t) break;
            if (p[3]) ctx.moveTo(...point(p[1], p[2]));
            else ctx.lineTo(...point(p[1], p[2]));
          }
          ctx.strokeStyle = traj[0][4] ? "#69d9ce40" : "#ff957333";
          ctx.lineWidth = 1.5;
          ctx.stroke();
        }
      ctx.restore();
      ctx.font = "11px monospace";
      ctx.textAlign = "center";
      ctx.fillStyle = "#96b4bf";
      for (let j = 0; j <= 10; j++) {
        let x = l + (size * j) / 10,
          y = top + (size * j) / 10;
        line(x, top, x, top + size, "#8cb4ca38");
        line(l, y, l + size, y, "#8cb4ca38", 1);
        if (j < 10) {
          ctx.fillText((j + 1) % 10, x + size / 20, clamp(top - 4, 12, H));
          ctx.fillText("ABCDEFGHJK"[j], clamp(l - 8, 8, W), y + size / 20);
        }
      }
      if ($("trail").checked) {
        ctx.beginPath();
        for (let j = 0; j < g.pose.length && g.pose[j][0] <= t; j += 4) {
          let p = g.pose[j];
          ctx.lineTo(...point(p[1], p[2]));
        }
        ctx.strokeStyle = "#ecfffa95";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      let cars = [];
      if (t >= u && t - u < 0.8)
        for (let p of ps) {
          if (p[0] === g.me) continue;
          let q = ns.find((x) => x[0] === p[0]) || p;
          cars.push([
            p[0],
            p[1] + (q[1] - p[1]) * mix,
            p[2] + (q[2] - p[2]) * mix,
            p[3] +
              Math.atan2(Math.sin(q[3] - p[3]), Math.cos(q[3] - p[3])) * mix,
            p[4],
          ]);
        }
      if (alive) cars.push([g.me, ...me.slice(1, 5)]);
      let dead = new Set(),
        hud = [],
        tot = [0, 0, 0],
        near = -1,
        outputs = {},
        kills = {};
      for (const [ts, attacker, damage] of g.damages) {
        if (ts > t) break;
        outputs[attacker] = (outputs[attacker] || 0) + damage;
      }
      for (const [victim, [sec, killer]] of Object.entries(g.killers)) {
        if (sec <= t) {
          dead.add(+victim);
          if (killer && g.teams[killer] && g.teams[killer] !== g.teams[victim])
            kills[killer] = (kills[killer] || 0) + 1;
        }
      }
      for (let h of g.events) {
        let dt = t - h.sec;
        if (dt < 0) break;
        let k = h.kind;
        if (k === "车辆被毁" && h.other) dead.add(h.other);
        if (k === "阵亡") dead.add(g.me);
        if (k === "输出") tot[0] += h.damage;
        if (k === "协助") tot[1] += h.damage;
        if (k === "扣血") tot[2] += h.damage;
        if (dt > 2) continue;
        let dest = k === "扣血" ? h.own : h.otherPos || h.own,
          src = k === "扣血" ? h.otherPos : h.own;
        if (
          ["输出", "扣血"].includes(k) &&
          src &&
          dest &&
          h.otherPos &&
          dt < 1
        ) {
          ctx.setLineDash([7, 4]);
          line(
            ...point(src[0], src[2]),
            ...point(dest[0], dest[2]),
            col(k),
            2.5,
          );
          ctx.setLineDash([]);
        }
        if (!dest) continue;
        let [x, y] = point(dest[0], dest[2]);
        if (k.includes("开炮") && dt < 0.6) circle(x, y, 10 + dt * 36, gold);
        if (
          [
            "输出",
            "扣血",
            "协助",
            "击毁",
            "阵亡",
            "车辆被毁",
            "消耗品状态",
            "弹震开始",
            "弹震解除",
          ].includes(k)
        )
          hud.push([
            x,
            y,
            dt,
            (k === "消耗品状态" ? h.detail.manual.split(" · ")[0] : k) +
              (h.damage ? " " + h.damage : ""),
            col(k),
          ]);
      }
      let selfHp = dead.has(g.me) ? 0 : me[4];
      outputs[g.me] = tot[0] || outputs[g.me] || 0;
      cars = cars.filter((p) => !dead.has(p[0]));
      const visible = new Set(cars.map((p) => p[0]));
      for (const [id, tr] of Object.entries(g.tracks)) {
        if (visible.has(+id) || dead.has(+id)) continue;
        const past = tr[index(tr, t)];
        if (past) cars.push([...past[1], true]);
      }
      show_roster(cars, dead, outputs, kills);
      hits = cars
        .map((p) => {
          let [x, y] = point(p[1], p[2]);
          return { x, y, id: p[0], p };
        })
        .filter((o) => o.x >= 0 && o.y >= 0 && o.x < W && o.y < H)
        .sort((a, b) => (b.id === g.me) - (a.id === g.me));
      for (let { x, y, id, p } of hits) {
        ctx.globalAlpha = p[5] ? 0.42 : 1;
        let clr = color(id);
        if (id === focus || id === g.me) circle(x, y, 13, clr);
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(p[3]);
        ctx.fillStyle = clr;
        ctx.strokeStyle = "#06151d";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(0, -11);
        ctx.lineTo(8, 8);
        ctx.lineTo(0, 5);
        ctx.lineTo(-8, 8);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        ctx.restore();
        if (id === g.me)
          line(
            x,
            y,
            x + 22 * Math.sin(me[3] + me[5]),
            y - 22 * Math.cos(me[3] + me[5]),
            white,
            2,
          );
      }
      ctx.globalAlpha = 1;
      labels = [];
      if ($("tags").checked) renderLabels(hits);
      ctx.textAlign = "center";
      ctx.font = "bold 15px system-ui";
      for (let [x, y, dt, text, clr] of hud) {
        ctx.globalAlpha = Math.min(1, (2 - dt) * 1.6);
        ctx.fillStyle = clr;
        ctx.strokeStyle = "#091820";
        ctx.lineWidth = 4;
        y = clamp(y - 55 - dt * 29, 15, H - 12);
        ctx.strokeText(text, x, y);
        ctx.fillText(text, x, y);
      }
      ctx.restore();
      $("clock").textContent = fmt(t) + " / " + fmt(g.end);
      $("seek").value = t;
      $("play").textContent = run ? "Ⅱ 暂停" : "▶ 播放";
      $("level").textContent = zoom.toFixed(1) + "×";
      $("follow").className = follow ? "on" : "";
      $("count").textContent =
        "当前可见 " +
        visible.size +
        "　最后位置 " +
        (cars.length - visible.size);
      $("hp").textContent = dead.has(g.me)
        ? hpText(g.me, 0) + " HP · 已阵亡"
        : hpText(g.me, selfHp) + " HP";
      $("stats").innerHTML = tot
        .map(
          (n, j) =>
            "<div><small>" +
            ["输出", "协助反馈", "承伤"][j] +
            '</small><strong style="color:' +
            [gold, mint, red][j] +
            '">' +
            n +
            "</strong></div>",
        )
        .join("");
      const heat = g.heat[index(g.heat, t)]?.[1] ?? 0;
      $("heat").firstChild.style.width = heat + "%";
      let sel = cars.find((x) => x[0] === focus);
      $("status").textContent = sel
        ? name(focus) +
          "　" +
          hpText(focus, sel[4]) +
          " HP　坐标 " +
          Math.round(sel[1]) +
          " / " +
          Math.round(sel[2])
        : (alive
            ? "自车 " +
              Math.round(me[1]) +
              " / " +
              Math.round(me[2]) +
              (g.heat.length ? "　热量 " + heat : "") +
              "　"
            : "自车连续采样已结束　") + (hud.at(-1)?.[3] || "点击车辆查看血量");
      for (let j = 0; j < feed.length && feed[j].sec <= t; j++) near = j;
      mark(near);
    }
    $("seek").oninput = () => jump(+$("seek").value);
    $("play").onclick = toggle;
    $("back").onclick = () => jump(t - 5);
    $("fwd").onclick = () => jump(t + 5);
    $("peak").onclick = () => {
      follow = true;
      zoom = 2.4;
      jump(
        Math.max(
          0,
          (g.events.find(
            (e) => ["扣血", "输出", "开炮"].includes(e.kind) && e.sec > t + 2,
          )?.sec ?? 2) - 2,
        ),
      );
      run = true;
      last = performance.now();
    };
    $("reset").onclick = reset;
    $("more").onclick = () => scale(zoom * 1.4);
    $("less").onclick = () => scale(zoom / 1.4);
    $("follow").onclick = () => {
      follow = !follow;
      if (follow) zoom = Math.max(zoom, 2);
      draw();
    };
    $("tags").onchange = $("trail").onchange = draw;
    $("filter").onchange = list;

    c.onwheel = (e) => {
      e.preventDefault();
      scale(zoom * Math.exp(-e.deltaY * 0.0015), e.offsetX, e.offsetY);
    };
    c.ondblclick = (e) => scale(zoom * 1.6, e.offsetX, e.offsetY);
    c.onpointerdown = (e) => {
      c.setPointerCapture(e.pointerId);
      pressed.set(e.pointerId, [e.offsetX, e.offsetY]);
      anchor = [e.offsetX, e.offsetY];
    };
    const span = () => {
      let [a, b] = [...pressed.values()];
      return Math.hypot(a[0] - b[0], a[1] - b[1]);
    };
    c.onpointermove = (e) => {
      let p = pressed.get(e.pointerId);
      if (!p) return;
      let x = e.offsetX,
        y = e.offsetY;
      follow = false;
      let n = pressed.size > 1 ? span() : 0;
      pressed.set(e.pointerId, [x, y]);
      if (n) {
        scale((zoom * span()) / n, x, y);
        anchor = null;
      } else {
        cx -= (x - p[0]) / K;
        cz += (y - p[1]) / K;
        draw();
      }
    };
    c.onpointerup = (e) => {
      pressed.delete(e.pointerId);
      let x = e.offsetX,
        y = e.offsetY;
      if (anchor && Math.hypot(x - anchor[0], y - anchor[1]) < 4) {
        focus = (
          hits.find((v) => Math.hypot(v.x - x, v.y - y) < 12) ||
          labels.find(
            (v) => x >= v.a && x < v.a + v.w && y >= v.b && y < v.b + v.h,
          )
        )?.id;
        draw();
      }
      anchor = null;
    };
    c.onpointercancel = (e) => pressed.delete(e.pointerId);
    onkeydown = (e) => {
      if (!g || /BUTTON|INPUT|SELECT/.test(e.target.tagName)) return;
      if (e.code === "Space") {
        e.preventDefault();
        toggle();
      }
      if (e.key === "ArrowRight") jump(t + 5);
      if (e.key === "ArrowLeft") jump(t - 5);
    };
    function frame(now) {
      if (run && now - last >= 30) {
        t = Math.min(
          g.end,
          t + Math.min(0.18, (now - last) / 1000) * Number($("speed").value),
        );
        last = now;
        if (t >= g.end) run = false;
        draw();
      }
      requestAnimationFrame(frame);
    }
    onresize = resize;
    const embedded = JSON.parse($("embedded").textContent);
    if (embedded)
      try {
        display(embedded, JSON.parse($("result").textContent));
      } catch (e) {
        $("error").textContent = e.message;
      }
    requestAnimationFrame(frame);
  </script>
</html>
'''
