/* L4D2 冷库 Web 控制台 — 服务器信息模块
 * 数据来自后端 A2S 查询（UDP，只读）。默认 30 秒刷新一次，且仅在页面可见时刷新，
 * 对游戏服务器的开销可以忽略。
 */
(function () {
  "use strict";
  const L4D2 = window.L4D2;
  const state = L4D2.state;
  const esc = L4D2.esc;
  const REFRESH_MS = 30000;

  const refs = { root: null, timer: null, loading: false };

  function chapterText(info) {
    const total = Number(info.chapter_total || 0);
    const idx = Number(info.chapter || 0);
    if (!total || !idx) return "";
    const name = info.chapter_name ? ` · ${info.chapter_name}` : "";
    return `第 ${idx} / ${total} 关${name}`;
  }

  function playerRows(info) {
    const players = Array.isArray(info.players_list) ? info.players_list : [];
    if (!players.length) {
      const tip = info.players_error
        ? `玩家列表查询失败：${esc(info.players_error)}`
        : Number(info.players || 0) > 0
        ? "服务器没有返回玩家列表（可能限制了 A2S_PLAYER 查询）"
        : "当前没有玩家在线";
      return `<tr><td colspan="4" class="player-empty">${tip}</td></tr>`;
    }
    return players
      .map((p, i) => {
        return `<tr>
          <td class="player-rank">${i + 1}</td>
          <td>${esc(p.name)}</td>
          <td class="num">${Number(p.score || 0)}</td>
          <td class="num">${L4D2.fmtDuration(p.duration)}</td>
        </tr>`;
      })
      .join("");
  }

  L4D2.renderServerInfo = function (info) {
    if (!refs.root) return;
    state.serverInfo = info || null;
    if (!info) {
      refs.root.innerHTML = `
        <div class="info-card">
          <h3>服务器信息 <span class="info-badge">查询中…</span></h3>
          <div class="player-empty">正在向游戏端口发起 A2S 查询，通常 1 秒内返回。</div>
        </div>`;
      return;
    }
    const stamp = info.queried_at ? new Date(Number(info.queried_at) * 1000).toLocaleTimeString("zh-CN") : "-";

    if (info.ok === false) {
      const err = info.error || "未查询到服务器状态";
      const tried = (info.tried_hosts || []).join("、") || "-";
      refs.root.innerHTML = `
        <div class="info-card">
          <h3>服务器信息 <span class="info-badge err">查询失败</span></h3>
          <div class="info-error">
            读取 <span class="mono">${esc(info.configured_host || info.host || "127.0.0.1")}:${esc(info.port || "")}</span> 失败：${esc(err)}<br />
            已尝试地址：<span class="mono">${esc(tried)}</span><br />
            常见原因：srcds 未启动、端口不是这个、srcds 只绑定了别的本机地址（如 127.0.1.1）、
            或程序运行在容器里看不到宿主机的 UDP 端口。
          </div>
          <div style="margin-top:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            ${
              L4D2.isGuest()
                ? ""
                : `<button type="button" class="btn btn-sm btn-primary" data-action="probe-a2s">自动探测正确地址</button>`
            }
            <button type="button" class="btn btn-sm btn-neutral" data-action="refresh-serverinfo">重试查询</button>
            <span class="cold-toolbar-note">最后尝试：${esc(stamp)}</span>
          </div>
          <div id="a2s-probe-result"></div>
        </div>
        <div class="info-card">
          <h3>玩家列表</h3>
          <div class="player-empty">服务器未响应，暂无玩家数据。</div>
        </div>`;
      bindRefresh();
      return;
    }

    const onlineBadge = `<span class="info-badge ok"><span class="helper-dot online"></span>在线</span>`;
    const switchNote =
      info.auto_switched && !L4D2.isGuest()
        ? `<div class="info-error" style="background:#fff8e6;color:#8a5a00;border:1px solid #f3ddb0;">
             配置地址 ${esc(info.configured_host || "")} 无响应，已自动改用 ${esc(info.host || "")}。
             <button type="button" class="btn btn-sm btn-neutral" data-action="save-host" data-host="${esc(
               info.host || ""
             )}">把它设为固定地址</button>
           </div>`
        : "";
    const chapter = chapterText(info);
    const mapLine = `${esc(info.map || "-")}${
      info.campaign ? ` · ${esc(info.campaign)}` : ""
    }${chapter ? ` · ${esc(chapter)}` : ""}`;

    refs.root.innerHTML = `
      <div class="info-card">
        <h3>
          <span>服务器概览</span>
          <span style="display:flex;gap:8px;align-items:center;">
            ${onlineBadge}
            <button type="button" class="btn btn-sm btn-neutral" data-action="refresh-serverinfo">刷新</button>
          </span>
        </h3>
        ${switchNote}
        <div class="info-grid">
          <div class="info-item">
            <span class="label">服务器名称</span>
            <span class="value small">${esc(info.name || "-")}</span>
          </div>
          <div class="info-item">
            <span class="label">当前人数 / 上限</span>
            <span class="value">${Number(info.players || 0)} / ${Number(info.max_players || 0)}</span>
          </div>
          <div class="info-item">
            <span class="label">机器人</span>
            <span class="value">${Number(info.bots || 0)}</span>
          </div>
          <div class="info-item">
            <span class="label">当前地图</span>
            <span class="value small mono">${esc(info.map || "-")}</span>
          </div>
          <div class="info-item">
            <span class="label">战役 / 关卡进度</span>
            <span class="value small">${info.campaign ? esc(info.campaign) : "未知（官方图或未收录）"}${
      chapter ? `<br /><span class="mono" style="font-size:12px;color:var(--text-secondary);">${esc(chapter)}</span>` : ""
    }</span>
          </div>
          <div class="info-item">
            <span class="label">查询地址</span>
            <span class="value small mono">${esc(info.host || "")}:${esc(info.port || "")}</span>
          </div>
          <div class="info-item">
            <span class="label">游戏版本</span>
            <span class="value small mono">${esc(info.version || "-")}</span>
          </div>
          <div class="info-item">
            <span class="label">最后查询</span>
            <span class="value small">${esc(stamp)}</span>
          </div>
        </div>
      </div>
      <div class="info-card">
        <h3><span>玩家列表（${(info.players_list || []).length} 人）</span></h3>
        <table class="player-table">
          <thead><tr><th style="width:36px;">#</th><th>玩家</th><th class="num" style="width:80px;">分数</th><th class="num" style="width:110px;">在线时长</th></tr></thead>
          <tbody>${playerRows(info)}</tbody>
        </table>
      </div>`;
    bindRefresh();
  };

  function bindRefresh() {
    if (!refs.root) return;
    refs.root.querySelectorAll('[data-action="refresh-serverinfo"]').forEach((btn) => {
      btn.addEventListener("click", () => L4D2.refreshServerInfo(true));
    });
    refs.root.querySelectorAll('[data-action="probe-a2s"]').forEach((btn) => {
      btn.addEventListener("click", () => L4D2.probeA2S(btn));
    });
    refs.root.querySelectorAll('[data-action="save-host"]').forEach((btn) => {
      btn.addEventListener("click", async () => {
        const host = btn.getAttribute("data-host");
        btn.disabled = true;
        const res = await L4D2.rpc("save_query_host", host, 0);
        btn.disabled = false;
        if (res && res.ok) {
          L4D2.toast(`已固定查询地址为 ${res.host}`);
          if (res.info) L4D2.renderServerInfo(res.info);
        }
      });
    });
  }

  /* ---------- A2S 地址自动探测（只在查询失败时需要） ---------- */
  L4D2.probeA2S = async function (btn) {
    const box = document.getElementById("a2s-probe-result");
    if (box) box.innerHTML = '<div class="player-empty">正在逐个探测候选地址（每个约 1 秒）…</div>';
    if (btn) btn.disabled = true;
    const res = await L4D2.rpc("probe_a2s");
    if (btn) btn.disabled = false;
    if (!box || !res) return;

    const binds = (res.bind_addresses || []).join("、") || "（内核里没找到该 UDP 端口）";
    const rows = (res.results || [])
      .map((r) => {
        const ok = r.ok;
        const action = ok && !L4D2.isGuest()
          ? `<button type="button" class="btn btn-sm btn-primary" data-action="save-host" data-host="${esc(
              r.host
            )}">用这个地址</button>`
          : "";
        return `<tr>
          <td class="mono">${esc(r.host)}</td>
          <td>${ok ? '<span class="info-badge ok">成功</span>' : '<span class="info-badge err">失败</span>'}</td>
          <td class="mono" style="font-size:11.5px;">${esc(ok ? `${r.elapsed_ms}ms · ${r.name || ""} · ${r.map || ""}` : r.error || "")}</td>
          <td>${action}</td>
        </tr>`;
      })
      .join("");

    box.innerHTML = `
      <div class="player-empty" style="padding:8px 0 6px 0;">
        内核中绑定 UDP ${esc(res.port)} 的地址：<span class="mono">${esc(binds)}</span><br />
        当前配置：<span class="mono">${esc(res.configured_host)}</span>
      </div>
      <table class="player-table">
        <thead><tr><th>地址</th><th style="width:70px;">结果</th><th>说明</th><th style="width:110px;"></th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      ${
        res.winner
          ? `<div class="player-empty">可用地址：<span class="mono">${esc(res.winner)}</span>。点右侧按钮固定，或者直接在 config.json 里把 server_query_host 设为 auto。</div>`
          : `<div class="player-empty">所有候选地址都没响应。请在服务器上执行：<br />
              <span class="mono">ss -ulnp | grep ${esc(res.port)}</span><br />
              看 srcds 实际监听在哪个地址/是否监听 0.0.0.0。</div>`
      }`;
    bindRefresh();
  };

  L4D2.refreshServerInfo = async function (force) {
    if (refs.loading) return;
    refs.loading = true;
    try {
      const info = await L4D2.rpc("get_server_info", true, Boolean(force));
      if (info) L4D2.renderServerInfo(info);
    } finally {
      refs.loading = false;
    }
  };

  L4D2.mountServerInfo = function (root) {
    if (!root) return;
    refs.root = root;
    refs.root.classList.add("server-info-wrap");
    L4D2.renderServerInfo(state.serverInfo);
    if (!state.serverInfo) L4D2.refreshServerInfo(true);
    if (refs.timer) clearInterval(refs.timer);
    refs.timer = setInterval(() => {
      if (document.hidden) return;
      if (!refs.root || !refs.root.isConnected) return;
      if (refs.root.offsetParent === null) return; // 当前不在该标签页
      L4D2.refreshServerInfo(false);
    }, REFRESH_MS);
  };

  L4D2.hooks.rpcResult.push((method, data) => {
    if (method === "get_server_info" && data) L4D2.renderServerInfo(data);
  });
})();
