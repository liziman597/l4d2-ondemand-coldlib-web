/* L4D2 冷库 Web 控制台 — 核心层
 * 职责：RPC 代理、SSE 事件总线、格式化工具、模块注册钩子。
 * 不含任何业务 UI，加功能时不要改这个文件。
 */
(function () {
  "use strict";

  const L4D2 = (window.L4D2 = window.L4D2 || {});

  L4D2.state = {
    role: document.body && document.body.dataset.guest === "1" ? "guest" : "admin",
    campaigns: [],
    checked: new Set(),
    filterText: "",
    onlyMulti: false,
    sortField: "display",
    sortDir: "asc",
    opLogLines: [],
    disk: null,
    serverInfo: null,
    serverInfoTimer: null,
  };

  /* 模块挂载点：各功能模块把自己的回调注册进来，core 只负责按顺序调用 */
  L4D2.hooks = {
    initialState: [],
    rpcResult: [],
    event: [],
    browsePath: [],
    taskDone: [],
  };

  L4D2.isGuest = () => L4D2.state.role === "guest";

  /* ---------- 格式化 ---------- */
  L4D2.fmtGB = (bytes) => (Number(bytes || 0) / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  L4D2.fmtMB = (bytes) => (Number(bytes || 0) / (1024 * 1024)).toFixed(1) + " MB";
  L4D2.esc = (s) =>
    String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  L4D2.fmtDuration = (seconds) => {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${h}小时${m}分`;
    if (m > 0) return `${m}分${s}秒`;
    return `${s}秒`;
  };
  L4D2.fmtTime = (ts) => {
    if (!ts) return "-";
    const d = new Date(Number(ts) * 1000);
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };

  /* ---------- 提示 ---------- */
  let toastTimer = null;
  L4D2.toast = (message) => {
    if (!message) return;
    let el = document.getElementById("l4d2-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "l4d2-toast";
      el.className = "l4d2-toast";
      document.body.appendChild(el);
    }
    el.textContent = String(message);
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 4200);
  };

  /* ---------- RPC ---------- */
  L4D2.rpc = async function (method, ...args) {
    let resp;
    try {
      resp = await fetch("/api/rpc", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method, args }),
      });
    } catch (err) {
      L4D2.toast("请求后端失败：" + err);
      return null;
    }

    if (resp.status === 401) {
      window.location.href = "/login";
      return null;
    }

    let data = null;
    try {
      data = await resp.json();
    } catch (err) {
      data = null;
    }

    if (resp.status === 403) {
      L4D2.toast("游客模式：该操作不可用");
      return null;
    }
    if (!resp.ok) {
      L4D2.toast((data && data.error) || `请求失败 (${resp.status})`);
      return null;
    }

    if (method === "get_initial_state" && data) {
      L4D2.state.role = data.role || "admin";
      if (data.cold_campaigns && Array.isArray(data.cold_campaigns.campaigns)) {
        L4D2.state.campaigns = data.cold_campaigns.campaigns;
      }
      if (data.op_logs && Array.isArray(data.op_logs.lines)) {
        L4D2.state.opLogLines = data.op_logs.lines;
      }
      if (data.disk) L4D2.state.disk = data.disk;
      if (data.server_info) L4D2.state.serverInfo = data.server_info;
      L4D2.hooks.initialState.forEach((fn) => {
        try {
          fn(data);
        } catch (err) {
          console.error("[L4D2] initialState hook 失败", err);
        }
      });
    }

    if (data && data.ok === false && data.error && !data.error_key) {
      L4D2.toast(data.error);
    }

    if (
      data &&
      data.url &&
      (method === "open_external_url" ||
        method === "open_steam_client_item" ||
        method === "open_sync_report_external")
    ) {
      window.open(data.url, "_blank", "noopener");
    }

    L4D2.hooks.rpcResult.forEach((fn) => {
      try {
        fn(method, data);
      } catch (err) {
        console.error("[L4D2] rpcResult hook 失败", err);
      }
    });
    return data;
  };

  /* ---------- pywebview 兼容层 ---------- */
  const apiProxy = new Proxy(
    {},
    {
      get(_target, prop) {
        const method = String(prop);
        return (...args) => {
          if (method === "browse_path") {
            const hook = L4D2.hooks.browsePath[0];
            if (!hook) return Promise.resolve({ cancelled: true });
            return Promise.resolve(hook(args[0])).then(() => ({ cancelled: true, web_browse: true }));
          }
          return L4D2.rpc(method, ...args);
        };
      },
    }
  );
  window.pywebview = { api: apiProxy };

  /* ---------- SSE ---------- */
  L4D2.connectSSE = function () {
    if (L4D2.isGuest()) return null;
    let es;
    const connect = () => {
      es = new EventSource("/api/events");
      es.onmessage = (ev) => {
        let msg;
        try {
          msg = JSON.parse(ev.data);
        } catch (err) {
          return;
        }
        L4D2.hooks.event.forEach((fn) => {
          try {
            fn(msg.event, msg.payload);
          } catch (err) {
            console.error("[L4D2] event hook 失败", err);
          }
        });
        if (msg.event === "task_done") {
          L4D2.hooks.taskDone.forEach((fn) => {
            try {
              fn(msg.payload);
            } catch (err) {
              console.error("[L4D2] taskDone hook 失败", err);
            }
          });
        }
        if (typeof window.__onBackendEvent === "function") window.__onBackendEvent(msg.event, msg.payload);
      };
      es.onerror = () => {
        try {
          es.close();
        } catch (err) {}
        setTimeout(connect, 3000);
      };
    };
    connect();
    return es;
  };

  /* ---------- 启动 ---------- */
  L4D2.ready = (fn) => {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn, { once: true });
    } else {
      fn();
    }
  };

  L4D2.boot = function () {
    L4D2.connectSSE();
    if (!L4D2.isGuest()) {
      setInterval(async () => {
        if (document.hidden) return;
        const d = await L4D2.rpc("get_disk_status");
        if (d && d.lib_total) L4D2.state.disk = d;
      }, 15000);
    }
    setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 10);
  };

  L4D2.ready(() => L4D2.boot());
})();
