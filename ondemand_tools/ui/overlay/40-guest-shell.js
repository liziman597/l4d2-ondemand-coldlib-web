/* L4D2 冷库 Web 控制台 — 游客端外壳
 * 游客页是独立页面（ui/guest.html），不加载开源管理界面，
 * 因此不存在"隐藏按钮不彻底"的问题：页面里根本没有增删改控件。
 * 后端仍会按 GUEST_ALLOWED 白名单再拦一次。
 */
(function () {
  "use strict";
  const L4D2 = window.L4D2;

  L4D2.ready(async () => {
    document.body.classList.add("guest-mode");
    const coldHost = document.getElementById("guest-cold-host");
    const serverHost = document.getElementById("guest-server-host");
    const sub = document.getElementById("guest-sub");

    L4D2.mountColdLibrary(coldHost, { readonly: true });
    L4D2.mountServerInfo(serverHost);

    document.querySelectorAll("[data-guest-view]").forEach((tab) => {
      tab.addEventListener("click", () => {
        const view = tab.getAttribute("data-guest-view");
        document.querySelectorAll("[data-guest-view]").forEach((t) => t.classList.toggle("active", t === tab));
        document.querySelectorAll(".guest-pane").forEach((pane) => {
          pane.classList.toggle("active", pane.id === (view === "cold" ? "guest-pane-cold" : "guest-pane-server"));
        });
        if (view === "server") L4D2.refreshServerInfo(false);
      });
    });

    const data = await L4D2.rpc("get_initial_state");
    if (data) {
      if (data.cold_campaigns && Array.isArray(data.cold_campaigns.campaigns)) {
        L4D2.state.campaigns = data.cold_campaigns.campaigns;
      }
      if (data.ui_cfg) {
        document.documentElement.setAttribute("data-theme", data.ui_cfg.theme === "dark" ? "dark" : "light");
      }
      if (sub) {
        const total = (data.cold_campaigns && data.cold_campaigns.total_bytes) || 0;
        const mounted = (data.cold_campaigns && data.cold_campaigns.mounted_display) || "";
        sub.textContent = `已入库 ${(data.cold_campaigns && (data.cold_campaigns.campaigns || []).length) || 0} 张战役 · 占用 ${L4D2.fmtGB(total)}${
          mounted ? ` · 当前挂载 ${mounted}` : ""
        }`;
      }
      if (data.server_info) L4D2.renderServerInfo(data.server_info);
    }
    L4D2.renderColdLibrary();
  });
})();
