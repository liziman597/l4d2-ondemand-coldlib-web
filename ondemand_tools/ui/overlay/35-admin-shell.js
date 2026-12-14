/* L4D2 冷库 Web 控制台 — 管理端外壳
 * 唯一一个"认识开源 ui/index.html 结构"的文件：注入导航标签与视图容器，
 * 然后把各功能模块挂进去。改功能请改对应模块，不要改这里。
 *
 * 依赖的原有结构（开源项目提供的 UI）：
 *   .nav-tabs / #tab-manager / #tab-workshop
 *   #view-manager / #view-workshop（main.view-pane，用 .hidden 切换）
 *   #app-header / #btn-index / #inp-srv / #inp-client / #inp-lib / #inp-steamcmd
 */
(function () {
  "use strict";
  const L4D2 = window.L4D2;
  const esc = L4D2.esc;

  const VIEWS = ["cold", "serverinfo", "manager", "workshop"];
  const TAB_IDS = { cold: "tab-cold", serverinfo: "tab-serverinfo", manager: "tab-manager", workshop: "tab-workshop" };
  const PANE_IDS = { cold: "view-cold", serverinfo: "view-serverinfo" };

  let injected = false;

  const ICON_COLD = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path></svg>`;
  const ICON_SERVER = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="7" rx="2"></rect><rect x="2" y="14" width="20" height="7" rx="2"></rect><line x1="6" y1="6.5" x2="6.01" y2="6.5"></line><line x1="6" y1="17.5" x2="6.01" y2="17.5"></line></svg>`;

  function activateView(view) {
    VIEWS.forEach((name) => {
      const tab = document.getElementById(TAB_IDS[name]);
      if (tab) tab.classList.toggle("active", name === view);
      const paneId = PANE_IDS[name];
      if (paneId) {
        const pane = document.getElementById(paneId);
        if (pane) {
          pane.classList.toggle("active", name === view);
          pane.classList.toggle("hidden", name !== view);
        }
      } else {
        const pane = document.getElementById("view-" + name);
        if (pane) pane.classList.toggle("hidden", name !== view);
      }
    });
    if (view === "serverinfo") L4D2.refreshServerInfo(false);
  }

  function injectUi() {
    const navTabs = document.querySelector(".nav-tabs");
    const viewManager = document.getElementById("view-manager");
    if (!navTabs || !viewManager || document.getElementById("tab-cold")) return;

    /* --- 导航标签 --- */
    const tabCold = document.createElement("button");
    tabCold.type = "button";
    tabCold.className = "nav-tab";
    tabCold.id = "tab-cold";
    tabCold.setAttribute("data-view", "cold");
    tabCold.innerHTML = `${ICON_COLD}<span>冷库地图管理 <strong id="tab-cold-count"></strong></span>`;

    const tabServer = document.createElement("button");
    tabServer.type = "button";
    tabServer.className = "nav-tab";
    tabServer.id = "tab-serverinfo";
    tabServer.setAttribute("data-view", "serverinfo");
    tabServer.innerHTML = `${ICON_SERVER}<span>服务器信息</span>`;

    navTabs.insertBefore(tabServer, navTabs.firstChild);
    navTabs.insertBefore(tabCold, navTabs.firstChild);

    /* --- 视图容器 --- */
    const coldPane = document.createElement("main");
    coldPane.className = "cold-view-pane";
    coldPane.id = "view-cold";
    coldPane.innerHTML = `
      <div class="cold-pane-host" id="cold-lib-host"></div>
      <div id="cold-oplog-host"></div>
    `;
    viewManager.insertAdjacentElement("beforebegin", coldPane);

    const serverPane = document.createElement("main");
    serverPane.className = "cold-view-pane";
    serverPane.id = "view-serverinfo";
    serverPane.innerHTML = `<div id="server-info-host"></div>`;
    viewManager.insertAdjacentElement("beforebegin", serverPane);

    L4D2.mountColdLibrary(document.getElementById("cold-lib-host"), { readonly: false });
    L4D2.mountOpLog(document.getElementById("cold-oplog-host"));
    L4D2.mountServerInfo(document.getElementById("server-info-host"));

    /* --- 交互绑定 --- */
    tabCold.addEventListener("click", () => {
      activateView("cold");
      L4D2.refreshColdLibrary(true);
    });
    tabServer.addEventListener("click", () => activateView("serverinfo"));

    ["tab-manager", "tab-workshop"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("click", () => activateView(id === "tab-manager" ? "manager" : "workshop"));
    });

    /* --- 旧入口：在「重建索引」左边加一个收纳按钮（保持原有习惯位置） --- */
    const btnIndex = document.getElementById("btn-index");
    if (btnIndex && !document.getElementById("btn-ingest-addons")) {
      const ingestBtn = document.createElement("button");
      ingestBtn.type = "button";
      ingestBtn.id = "btn-ingest-addons";
      ingestBtn.className = "btn btn-primary";
      ingestBtn.innerHTML = `<span>收纳 addons/ 新图入冷库</span><span class="pending-badge" id="wb-ingest-badge" style="display:none;">0</span>`;
      btnIndex.insertAdjacentElement("beforebegin", ingestBtn);
      ingestBtn.addEventListener("click", async () => {
        await L4D2.rpc("ingest_addons_maps");
      });
    }

    injected = true;
    activateView("cold");
    L4D2.renderColdLibrary();
    L4D2.renderOpLog();
  }

  /* ---------- 目录选择弹窗（替代桌面版的系统对话框） ---------- */
  let browseKind = "";
  let browseCur = "/";

  async function openDirPicker(kind) {
    browseKind = kind;
    let modal = document.getElementById("web-dir-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "web-dir-modal";
      modal.className = "web-dir-modal";
      modal.innerHTML = `
        <div class="web-dir-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong>选择服务器目录</strong>
            <button type="button" class="btn btn-sm" id="wdm-close">关闭</button>
          </div>
          <div class="mono" id="wdm-cur" style="font-size:12px;word-break:break-all;">/</div>
          <div class="web-dir-list" id="wdm-list"></div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button type="button" class="btn btn-primary" id="wdm-select">选定当前目录</button>
          </div>
        </div>`;
      document.body.appendChild(modal);
      modal.querySelector("#wdm-close").addEventListener("click", () => modal.classList.remove("open"));
      modal.querySelector("#wdm-select").addEventListener("click", async () => {
        modal.classList.remove("open");
        const map = { srv: "inp-srv", client: "inp-client", lib: "inp-lib", steamcmd: "inp-steamcmd" };
        const input = document.getElementById(map[browseKind]);
        if (input) {
          input.value = browseCur;
          input.dispatchEvent(new Event("change", { bubbles: true }));
        }
        const srv = document.getElementById("inp-srv").value;
        const client = document.getElementById("inp-client").value;
        const lib = document.getElementById("inp-lib").value;
        const steamcmd = document.getElementById("inp-steamcmd").value;
        await L4D2.rpc("save_paths", srv, client, lib, steamcmd);
      });
    }
    const map = { srv: "inp-srv", client: "inp-client", lib: "inp-lib", steamcmd: "inp-steamcmd" };
    const startDir = ((document.getElementById(map[kind]) || {}).value || "/root").trim() || "/root";
    modal.classList.add("open");
    await loadDir(startDir);
  }

  async function loadDir(dirPath) {
    const res = await L4D2.rpc("list_server_dirs", dirPath);
    if (!res) return;
    browseCur = res.current || "/";
    const cur = document.getElementById("wdm-cur");
    if (cur) cur.textContent = browseCur;
    const list = document.getElementById("wdm-list");
    if (!list) return;
    list.innerHTML = "";
    (res.dirs || []).forEach((d) => {
      const item = document.createElement("div");
      item.className = "web-dir-item";
      item.textContent = "📁 " + d.name;
      item.addEventListener("click", () => loadDir(d.path));
      list.appendChild(item);
    });
  }

  L4D2.hooks.browsePath.push((kind) => openDirPicker(kind));

  L4D2.hooks.initialState.push((data) => {
    if (!data || data.role === "guest") return;
    if (data.disk) L4D2.renderDiskBar(data.disk);
    injectUi();
    if (data.disk) L4D2.syncColdLibraryControls(data.disk);
  });

  /* 首次进入先建空视图，避免 initialState 之前点不到标签 */
  L4D2.ready(() => {
    if (document.getElementById("tab-manager")) injectUi();
  });
})();
