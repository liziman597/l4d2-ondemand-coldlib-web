/* L4D2 冷库 Web 控制台 — 顶部概览条（磁盘 + 当前挂载）
 * 只负责显示；数据来自 get_disk_status / disk_status 事件。
 */
(function () {
  "use strict";
  const L4D2 = window.L4D2;
  const ID = "web-disk-bar";

  function esc(v) {
    return L4D2.esc(v);
  }

  L4D2.mountDiskBar = function () {
    if (document.getElementById(ID)) return;
    const header = document.getElementById("app-header");
    if (!header) return;
    const bar = document.createElement("div");
    bar.id = ID;
    bar.className = "disk-monitor-bar";
    bar.innerHTML = `
      <div class="disk-metric">
        <strong>云硬盘(冷库):</strong>
        <div class="disk-bar-track"><div class="disk-bar-fill" id="wb-lib-fill"></div></div>
        <span class="mono" id="wb-lib-txt">--</span>
      </div>
      <div class="disk-metric">
        <strong>系统盘(/):</strong>
        <div class="disk-bar-track"><div class="disk-bar-fill" id="wb-root-fill"></div></div>
        <span class="mono" id="wb-root-txt">--</span>
      </div>
      <div class="disk-guard-box" id="wb-helper-box">
        <span><span class="helper-dot" id="wb-helper-dot"></span>守护进程 <span id="wb-helper-txt">未知</span></span>
      </div>
      <div class="disk-guard-box">
        <span>冷库战役 <strong id="wb-camp-cnt">0</strong> · 当前挂载
          <span class="mounted-label" id="wb-mounted-name">官方图</span>
          <span class="mounted-key" id="wb-mounted-key"></span>
        </span>
      </div>
      <div class="disk-guard-box">
        <label for="wb-min-gb">防爆盘保留(GB):</label>
        <input id="wb-min-gb" class="disk-guard-input" type="number" step="0.5" min="0.5" max="50" />
        <button type="button" class="btn btn-sm btn-neutral" id="wb-save-gb">保存</button>
      </div>
    `;
    header.insertAdjacentElement("afterend", bar);

    document.getElementById("wb-save-gb").addEventListener("click", async () => {
      const value = parseFloat(document.getElementById("wb-min-gb").value || "3.0");
      const res = await L4D2.rpc("set_min_free_gb", value);
      if (res && res.disk) L4D2.renderDiskBar(res.disk);
    });
  };

  L4D2.renderDiskBar = function (data) {
    if (!data) return;
    L4D2.mountDiskBar();
    const bar = document.getElementById(ID);
    if (!bar) return;
    L4D2.state.disk = data;

    const libFill = document.getElementById("wb-lib-fill");
    const libPct = Number(data.lib_pct || 0);
    if (libFill) {
      libFill.style.width = Math.min(100, libPct) + "%";
      libFill.className =
        "disk-bar-fill" +
        (data.low_space || libPct >= 90 ? " danger" : libPct >= 78 ? " warn" : "");
    }
    const libTxt = document.getElementById("wb-lib-txt");
    if (libTxt) {
      libTxt.textContent = `剩 ${L4D2.fmtGB(data.lib_free)} / ${L4D2.fmtGB(data.lib_total)} (${libPct}%)`;
    }

    const rootFill = document.getElementById("wb-root-fill");
    const rootPct = Number(data.root_pct || 0);
    if (rootFill) {
      rootFill.style.width = Math.min(100, rootPct) + "%";
      rootFill.className =
        "disk-bar-fill" + (rootPct >= 90 ? " danger" : rootPct >= 78 ? " warn" : "");
    }
    const rootTxt = document.getElementById("wb-root-txt");
    if (rootTxt) {
      rootTxt.textContent = `剩 ${L4D2.fmtGB(data.root_free)} / ${L4D2.fmtGB(data.root_total)} (${rootPct}%)`;
    }

    const campCnt = document.getElementById("wb-camp-cnt");
    if (campCnt) campCnt.textContent = String(data.campaign_count || 0);

    // 需求 3：当前挂载同时显示战役中文名 + 目录 key
    const mountedName = document.getElementById("wb-mounted-name");
    const mountedKey = document.getElementById("wb-mounted-key");
    if (mountedName) {
      const key = data.mounted_key || "";
      const name = data.mounted_display || "";
      mountedName.textContent = key ? name || key : "官方图（未挂载三方图）";
    }
    if (mountedKey) {
      mountedKey.textContent = data.mounted_key ? `(${data.mounted_key})` : "";
    }

    const dot = document.getElementById("wb-helper-dot");
    const helperTxt = document.getElementById("wb-helper-txt");
    const helperBox = document.getElementById("wb-helper-box");
    if (dot && helperTxt) {
      const helper = data.helper || {};
      const online = Boolean(data.helper_online);
      dot.className = "helper-dot " + (online ? "online" : "offline");
      const age = Number(helper.age_seconds);
      if (online) {
        helperTxt.textContent = `在线（心跳 ${age} 秒前）`;
      } else if (!helper.found) {
        helperTxt.textContent = "离线（没有心跳文件）";
      } else if (age >= 0) {
        helperTxt.textContent = age >= 120 ? `离线（心跳 ${Math.floor(age / 60)} 分钟前）` : `离线（心跳 ${age} 秒前）`;
      } else {
        helperTxt.textContent = "离线";
      }
      const detail = [
        helper.reason || "",
        helper.path ? `心跳文件：${helper.path}` : "",
        online ? "" : "启动：screen -dmS l4d2_helper python3 junction_helper.py --follow-srcds",
      ]
        .filter(Boolean)
        .join("\n");
      if (helperBox) helperBox.title = detail;
      if (helperBox && !helperBox.dataset.bound) {
        helperBox.dataset.bound = "1";
        helperBox.style.cursor = "pointer";
        helperBox.addEventListener("click", () => {
          const text = helperBox.title || "暂无详情";
          L4D2.toast(text);
        });
      }
    }

    const input = document.getElementById("wb-min-gb");
    if (input && document.activeElement !== input) {
      input.value = String(data.min_free_gb !== undefined && data.min_free_gb !== null ? data.min_free_gb : 3.0);
    }

    const badge = document.getElementById("wb-ingest-badge");
    if (badge) {
      const count = Number(data.pending_addons_count || 0);
      badge.textContent = String(count);
      badge.style.display = count > 0 ? "inline-flex" : "none";
    }
    const tabCount = document.getElementById("tab-cold-count");
    if (tabCount) tabCount.textContent = `(${data.campaign_count || 0})`;
  };

  L4D2.hooks.rpcResult.push((method, data) => {
    if (method === "get_disk_status" && data && data.lib_total) L4D2.renderDiskBar(data);
  });

  L4D2.hooks.event.push((name, payload) => {
    if (name === "disk_status") L4D2.renderDiskBar(payload);
  });

  L4D2.ready(() => L4D2.mountDiskBar());
})();
