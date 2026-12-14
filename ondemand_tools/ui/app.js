/* ==========================================================================
   L4D2 On-Demand Cold Map Loader - Vanilla JS Frontend Controller
   Includes full-featured L4D2 Steam Workshop Browser (images, videos, ratings,
   official tag filters, sorting, pagination, BBCode detail & lightbox).
   ========================================================================== */

(function () {
  "use strict";

  const I18N = {
    zh: {
      title: "L4D2 三方图按需加载 / 创意工坊订阅管理",
      subtitle: "Steam 扫码/多账号切换 · 工坊浏览预览与下载 · 客户端只读 · 零空间软连接图库",
      nav_manager: "订阅与按需管理",
      nav_workshop: "创意工坊浏览",
      badge_idle: "就绪",
      badge_running: "执行中...",
      lbl_srv: "服务端目录",
      lbl_client: "客户端目录",
      lbl_lib: "按需地图库",
      lbl_steamcmd: "SteamCMD 目录",
      ph_srv: "选择 L4D2 服务端 left4dead2 目录...",
      ph_client: "选择客户端 left4dead2 目录...",
      ph_lib: "选择按需软连接地图库目录...",
      ph_steamcmd: "可选：选择 steamcmd.exe 所在目录...",
      btn_browse: "浏览",
      lbl_acc: "Steam 账号",
      btn_qr_login: "扫码登录",
      btn_logout: "退出/注销",
      mode_ondemand: "按需加载模式 (秒启, 投票时挂载)",
      mode_full: "未开启按需模式",
      btn_check: "读取订阅 / 检测更新",
      btn_download: "下载 / 更新",
      btn_index: "重建索引",
      btn_stop: "中止任务",
      btn_enable: "开启按需加载模式",
      btn_disable: "关闭按需加载模式",
      btn_report: "查看同步报告",
      search_ph: "关键词 / 工坊 ID / 链接...",
      btn_search: "搜索创意工坊",
      sub_title: "Steam 创意工坊订阅列表",
      stat_total: "共",
      stat_missing: "未下载",
      stat_update: "可更新",
      stat_checked: "已勾选",
      btn_sel_all: "全选",
      btn_sel_pending: "仅选未下载/需更新",
      btn_sel_none: "取消全选",
      btn_unsub_selected: "取消订阅选中",
      btn_del_manual: "删除选中手动项",
      sub_filter_ph: "筛选地图名称或工坊 ID...",
      flt_st_all: "全部状态",
      flt_st_ok: "已下载",
      flt_st_update: "可更新",
      flt_st_missing: "未下载",
      flt_st_checked: "已勾选",
      flt_src_all: "全部来源",
      flt_src_client: "客户端工坊",
      flt_src_cache: "离线缓存",
      flt_src_manual: "手动添加",
      flt_src_sub: "仅账号订阅",
      flt_match_fmt: "显示 {m} / {t} 项",
      flt_empty_title: "没有符合筛选条件的地图",
      flt_empty_desc: "尝试清空关键词或重置状态、来源筛选条件",
      no_unsub_sel: "请先在列表中勾选至少一个要取消订阅的地图。",
      confirm_unsub_sel: "确定要从 Steam 账号取消订阅已勾选的 {n} 个创意工坊地图吗？\n\n取消订阅后将自动删除本地已下载的对应地图文件（手动添加列表中的地图将保留）。",
      ws_unsub_clean_ok: "已取消订阅 {n} 项并清理本地文件（释放 {size}）。",
      sub_auth_qr_unsub: "立即扫码登录并取消订阅",
      col_idx: "#",
      col_chk: "选",
      col_wid: "工坊 ID",
      col_title: "地图名称",
      col_size: "大小",
      col_status: "状态",
      col_source: "来源",
      empty_title: "暂无地图订阅数据",
      empty_desc: "点击上方「读取订阅 / 检测更新」加载账号订阅，或切换到「创意工坊浏览」搜索并添加地图",
      log_title: "运行日志",
      btn_copy_log: "复制",
      btn_clear: "清空日志",
      btn_collapse: "折叠",
      btn_expand: "展开",
      no_acc: "未登录 / 未检测到本地 Steam 账号",
      no_selection: "请先在列表中勾选至少一个需要下载或更新的地图。",
      no_manual_sel: "请先在列表中勾选要删除的「手动添加」条目。",
      del_manual_ok: "已从 workshop_sources.txt 删除 {n} 个手动条目。",
      need_paths: "请先设置「服务端目录」和「按需地图库」路径。",
      need_lib: "请先设置「按需地图库」路径。",
      confirm_title: "确认操作",
      confirm_enable: "将从客户端目录与缓存建立软连接到按需地图库（不改变客户端 addons 文件夹），并将服务端 addons\\workshop 切换为按需挂载。\n\n请确保已关闭 srcds.exe，确认继续？",
      confirm_disable: "将关闭服务端按需加载模式并清理服务端 workshop 挂载点（不会改变客户端 addons 文件夹）。\n\n请确保已关闭 srcds.exe，确认继续？",
      need_admin_title: "需要管理员权限",
      need_admin_symlink: "创建软连接需要管理员权限（或在 Windows 设置中开启「开发人员模式」）。\n\n是否立即以管理员身份重启本工具？",
      no_report: "尚未生成 _sync_report.txt，请先执行一次「重建索引」。",
      report_title: "同步与战役分组报告",
      btn_open_external: "用记事本打开",
      btn_close: "关闭",
      btn_cancel: "取消",
      btn_confirm: "确认继续",
      done_ok: "[完成] 任务执行成功（退出码 0）。",
      done_err: "[异常] 任务结束，退出码：{rc}。",
      stopped: "[已中止] 用户手动停止了当前任务。",
      st_missing: "未下载",
      st_update: "可更新",
      st_ok: "已下载",
      st_downloading: "下载中",
      src_manual: "手动添加",
      src_sub: "订阅",
      src_client: "客户端工坊",
      src_cache: "离线缓存",
      qr_title: "Steam 手机 App 扫码登录",
      qr_hint: "请使用手机 Steam App 扫描下方二维码确认登录",
      qr_loading: "正在向 Steam 获取登录二维码...",
      qr_waiting: "等待手机 Steam App 扫码并确认...",
      qr_ok: "登录成功！账号：{name}",
      qr_err: "扫码登录失败：{err}",
      logout_done: "已注销当前工具内 Steam 会话：{name}",
      logout_local: "当前为本机 Steam 客户端账号（请在 Steam 客户端切换），工具已取消默认选中。",
      search_empty: "未搜索到匹配的 L4D2 创意工坊条目。",
      search_added: "已添加 {n} 个创意工坊条目到手动列表。",
      copied_ok: "已复制到剪贴板。",
      addons_installed: "已自动将 addons 安装/更新到服务端目录（{n} 个文件）。",
      // Workshop browser strings
      ws_search_ph: "搜索 Left 4 Dead 2 创意工坊（关键词 / 物品 ID / 链接）...",
      ws_btn_search: "搜索",
      ws_batch_sub: "订阅已选",
      ws_batch_add: "加入手动列表",
      ws_open_steam: "在 Steam 上查看",
      ws_filters_title: "筛选条件",
      ws_reset_filters: "重置",
      ws_opt_title: "选项",
      ws_opt_zh_tags: "标签中文化",
      ws_opt_id_mode: "物品 ID 搜索模式",
      ws_opt_only_maps: "仅看战役 / 地图",
      ws_sort_trend: "最热门",
      ws_sort_toprated: "最高评分",
      ws_sort_subs: "最多订阅",
      ws_sort_updated: "最新更新",
      ws_sort_recent: "最新发布",
      ws_days_1: "今天",
      ws_days_7: "本周",
      ws_days_90: "三个月",
      ws_days_180: "六个月",
      ws_days_365: "一年",
      ws_days_all: "全部时间",
      ws_empty_desc: "尝试更换关键词、放宽左侧标签筛选条件或调整时间范围",
      ws_prev: "上一页",
      ws_next: "下一页",
      ws_page_lbl: "页码",
      ws_total_fmt: "共 {n} 项",
      ws_votes_fmt: "{n} 个评价",
      ws_not_rated: "评价不足",
      ws_author_prefix: "创作者: ",
      ws_added_badge: "✓ 已在列表",
      ws_sub_badge: "★ 已订阅",
      ws_card_sub: "+ 订阅",
      ws_card_subbed: "✓ 已订阅",
      ws_card_busy: "处理中...",
      ws_detail_loading: "正在加载创意工坊详情与高清媒体画廊...",
      ws_detail_sub: "+ 订阅（同步至 Steam 账号）",
      ws_detail_subbed: "✓ 已订阅（点击取消订阅）",
      ws_detail_add: "+ 添加到按需列表",
      ws_detail_added: "✓ 已在列表 (点击移出)",
      ws_detail_dl: "立即下载",
      ws_open_steam_item: "在 Steam 创意工坊查看原页",
      ws_creator: "创作者",
      ws_stat_views: "不重复访客",
      ws_stat_subs: "当前订阅者",
      ws_stat_favs: "当前收藏数",
      ws_kv_size: "文件大小",
      ws_kv_created: "发布于",
      ws_kv_updated: "最后更新",
      ws_tags_lbl: "标签（点击可筛选）",
      ws_req_items: "必需物品 / 关联分卷",
      ws_sub_all_req: "全部订阅",
      ws_add_all_req: "全部加入列表",
      ws_desc_title: "作品简介",
      ws_no_desc: "作者未填写作品介绍。",
      ws_watch_ext: "在浏览器观看视频 ↗",
      ws_dl_started: "已开始下载：{title}（请在管理页日志查看进度）",
      ws_sub_ok: "已成功订阅 {n} 个创意工坊物品！",
      ws_unsub_ok: "已取消订阅 {n} 个创意工坊物品。",
      ws_sub_err: "订阅操作失败：{err}",
      sub_auth_title: "需要 Steam 云端订阅授权",
      sub_auth_desc: "主页当前显示的账号仅从本机 Steam 客户端文件夹只读扫描（用于检测本地已有订阅），工具无法直接读取本机 Steam 的受保护登录凭据。\n\n使用手机 Steam App 扫码授权一次后，工具会自动保存登录状态，之后即可在创意工坊直接一键订阅 / 取消订阅。",
      sub_auth_client: "在 Steam 客户端打开",
      sub_auth_qr: "立即扫码登录并订阅",
      acc_tag_qr: "已登录",
      acc_tag_local: "本机只读",
      ws_auth_ok: "✓ {name} · 可订阅",
      ws_auth_need: "扫码授权订阅",
    },
    en: {
      title: "L4D2 On-Demand Map Library & Workshop Manager",
      subtitle: "Steam QR / Multi-Account · Workshop Gallery & Download · Read-Only Client · Zero-Space Symlinks",
      nav_manager: "Subscriptions & Library",
      nav_workshop: "Workshop Browser",
      badge_idle: "Ready",
      badge_running: "Running...",
      lbl_srv: "Server Dir",
      lbl_client: "Client Dir",
      lbl_lib: "Map Library",
      lbl_steamcmd: "SteamCMD Dir",
      ph_srv: "Select L4D2 server left4dead2 folder...",
      ph_client: "Select client left4dead2 folder...",
      ph_lib: "Select on-demand symlink map library...",
      ph_steamcmd: "Optional: folder containing steamcmd.exe...",
      btn_browse: "Browse",
      lbl_acc: "Steam Account",
      btn_qr_login: "QR Login",
      btn_logout: "Logout",
      mode_ondemand: "On-Demand Mode (Instant Boot, Mount on Vote)",
      mode_full: "On-Demand Mode Disabled",
      btn_check: "Load Subscriptions / Check Updates",
      btn_download: "Download / Update",
      btn_index: "Rebuild Index",
      btn_stop: "Stop Task",
      btn_enable: "Enable On-Demand Mode",
      btn_disable: "Disable On-Demand Mode",
      btn_report: "View Sync Report",
      search_ph: "Keyword / Workshop ID / URL...",
      btn_search: "Search Workshop",
      sub_title: "Steam Workshop Subscriptions",
      stat_total: "Total",
      stat_missing: "Missing",
      stat_update: "Update",
      stat_checked: "Checked",
      btn_sel_all: "Select All",
      btn_sel_pending: "Select Pending",
      btn_sel_none: "Clear",
      btn_unsub_selected: "Unsubscribe Selected",
      btn_del_manual: "Delete Manual",
      sub_filter_ph: "Filter map name or Workshop ID...",
      flt_st_all: "All Status",
      flt_st_ok: "Downloaded",
      flt_st_update: "Update",
      flt_st_missing: "Missing",
      flt_st_checked: "Checked",
      flt_src_all: "All Sources",
      flt_src_client: "Client Workshop",
      flt_src_cache: "Offline Cache",
      flt_src_manual: "Manual",
      flt_src_sub: "Subscribed Only",
      flt_match_fmt: "Showing {m} / {t}",
      flt_empty_title: "No Matching Maps",
      flt_empty_desc: "Try clearing the filter keyword or resetting status/source filters.",
      no_unsub_sel: "Please check at least one map in the list to unsubscribe.",
      confirm_unsub_sel: "Unsubscribe {n} checked Workshop item(s) from your Steam account?\n\nDownloaded local files for these items will be automatically deleted (manually added items are kept).",
      ws_unsub_clean_ok: "Unsubscribed {n} item(s) and freed {size} locally.",
      sub_auth_qr_unsub: "QR Login & Unsubscribe",
      col_idx: "#",
      col_chk: "Sel",
      col_wid: "Workshop ID",
      col_title: "Map Title",
      col_size: "Size",
      col_status: "Status",
      col_source: "Source",
      empty_title: "No Workshop Maps Loaded",
      empty_desc: "Click \"Load Subscriptions / Check Updates\" or switch to \"Workshop Browser\" to discover and add maps.",
      log_title: "Console Output",
      btn_copy_log: "Copy",
      btn_clear: "Clear Log",
      btn_collapse: "Collapse",
      btn_expand: "Expand",
      no_acc: "Not signed in / No local Steam account",
      no_selection: "Please check at least one map to download or update.",
      no_manual_sel: "Please check at least one manually added item to delete.",
      del_manual_ok: "Removed {n} manual item(s) from workshop_sources.txt.",
      need_paths: "Please configure Server Dir and Map Library first.",
      need_lib: "Please configure Map Library path first.",
      confirm_title: "Confirm Action",
      confirm_enable: "This will index maps via zero-space symlinks (without modifying client addons) and switch server addons\\workshop to on-demand mounting.\n\nMake sure srcds.exe is closed. Continue?",
      confirm_disable: "This will disable on-demand mode and clear the server workshop mount (client addons will not be touched).\n\nMake sure srcds.exe is closed. Continue?",
      need_admin_title: "Administrator Privileges Required",
      need_admin_symlink: "Creating symlinks requires Administrator privileges (or Windows Developer Mode).\n\nRestart this tool as Administrator now?",
      no_report: "_sync_report.txt not found yet. Please run Rebuild Index first.",
      report_title: "Sync & Campaign Grouping Report",
      btn_open_external: "Open in Editor",
      btn_close: "Close",
      btn_cancel: "Cancel",
      btn_confirm: "Continue",
      done_ok: "[DONE] Task finished successfully (exit code 0).",
      done_err: "[ERROR] Task exited with code {rc}.",
      stopped: "[STOPPED] Task cancelled by user.",
      st_missing: "Missing",
      st_update: "Update",
      st_ok: "Downloaded",
      st_downloading: "Downloading",
      src_manual: "Manual",
      src_sub: "Subscribed",
      src_client: "Client Workshop",
      src_cache: "Offline Cache",
      qr_title: "Steam Mobile App QR Login",
      qr_hint: "Scan the QR code below with the Steam Mobile App to sign in",
      qr_loading: "Requesting QR code from Steam...",
      qr_waiting: "Waiting for Steam Mobile App confirmation...",
      qr_ok: "Signed in as: {name}",
      qr_err: "QR login failed: {err}",
      logout_done: "Signed out of saved Steam session: {name}",
      logout_local: "Local Steam client account selected (switch via Steam client). Cleared default selection.",
      search_empty: "No matching L4D2 Workshop items found.",
      search_added: "Added {n} Workshop item(s) to manual list.",
      copied_ok: "Copied to clipboard.",
      addons_installed: "Installed/updated addons into server directory ({n} files).",
      // Workshop browser strings
      ws_search_ph: "Search Left 4 Dead 2 Workshop (keyword / item ID / URL)...",
      ws_btn_search: "Search",
      ws_batch_sub: "Subscribe Selected",
      ws_batch_add: "Add to Manual List",
      ws_open_steam: "View on Steam",
      ws_filters_title: "Filters",
      ws_reset_filters: "Reset",
      ws_opt_title: "Options",
      ws_opt_zh_tags: "Chinese Tags",
      ws_opt_id_mode: "Item ID Search Mode",
      ws_opt_only_maps: "Campaigns / Maps Only",
      ws_sort_trend: "Most Popular",
      ws_sort_toprated: "Top Rated",
      ws_sort_subs: "Most Subscribed",
      ws_sort_updated: "Last Updated",
      ws_sort_recent: "Most Recent",
      ws_days_1: "Today",
      ws_days_7: "One Week",
      ws_days_90: "Three Months",
      ws_days_180: "Six Months",
      ws_days_365: "One Year",
      ws_days_all: "All Time",
      ws_empty_desc: "Try adjusting your search keywords, tag filters, or timeframe.",
      ws_prev: "Previous",
      ws_next: "Next",
      ws_page_lbl: "Page",
      ws_total_fmt: "{n} items",
      ws_votes_fmt: "{n} ratings",
      ws_not_rated: "Not enough ratings",
      ws_author_prefix: "By ",
      ws_added_badge: "✓ In List",
      ws_sub_badge: "★ Subscribed",
      ws_card_sub: "+ Subscribe",
      ws_card_subbed: "✓ Subscribed",
      ws_card_busy: "Working...",
      ws_detail_loading: "Loading Workshop details & media gallery...",
      ws_detail_sub: "+ Subscribe (Sync to Steam)",
      ws_detail_subbed: "✓ Subscribed (Click to Unsubscribe)",
      ws_detail_add: "+ Add to Map List",
      ws_detail_added: "✓ In List (Click to Remove)",
      ws_detail_dl: "Download Now",
      ws_open_steam_item: "Open on Steam Workshop",
      ws_creator: "Creator",
      ws_stat_views: "Unique Visitors",
      ws_stat_subs: "Subscribers",
      ws_stat_favs: "Favorites",
      ws_kv_size: "File Size",
      ws_kv_created: "Posted",
      ws_kv_updated: "Updated",
      ws_tags_lbl: "Tags (click to filter)",
      ws_req_items: "Required Items / Parts",
      ws_sub_all_req: "Subscribe All",
      ws_add_all_req: "Add All",
      ws_desc_title: "Description",
      ws_no_desc: "No description provided.",
      ws_watch_ext: "Watch in Browser ↗",
      ws_dl_started: "Started download: {title} (check log in Manager tab)",
      ws_sub_ok: "Subscribed to {n} Workshop item(s)!",
      ws_unsub_ok: "Unsubscribed from {n} Workshop item(s).",
      ws_sub_err: "Subscription failed: {err}",
      sub_auth_title: "Steam Cloud Subscription Auth Required",
      sub_auth_desc: "The account shown on the main tab is read-only from your local Steam folder (used to detect local subscriptions). For security, this tool cannot extract credentials from the local Steam client.\n\nSign in once with Steam Mobile App QR code and your session will be remembered for one-click Workshop subscribing.",
      sub_auth_client: "Open in Steam Client",
      sub_auth_qr: "QR Login & Subscribe",
      acc_tag_qr: "Signed In",
      acc_tag_local: "Local Only",
      ws_auth_ok: "✓ {name} · Ready",
      ws_auth_need: "QR Auth to Subscribe",
    },
  };

  const state = {
    view: "manager",
    lang: "zh",
    theme: "light",
    logCollapsed: false,
    running: false,
    coldMode: false,
    isMaximized: false,
    accounts: [],
    activeAccountId: "",
    items: [],
    manualWids: new Set(),
    subscribedWids: new Set(),
    subscribingWids: new Set(),
    pendingSubRequest: null,
    checkedWids: new Set(),
    downloadingWids: new Set(),
    subFilterQuery: "",
    subFilterStatus: "all",
    subFilterSource: "all",
    sortCol: "",
    sortDesc: false,
    confirmResolver: null,
    // Workshop browser state
    tagGroups: [],
    tagZhLookup: {},
    wsLoadedOnce: false,
    wsLoading: false,
    wsReqSeq: 0,
    wsDetailReqSeq: 0,
    wsQuery: "",
    wsSort: "trend",
    wsDays: 7,
    wsPage: 1,
    wsTotalPages: 1,
    wsTotalCount: 0,
    wsBrowseUrl: "https://steamcommunity.com/app/550/workshop/",
    wsZhTags: true,
    wsIdMode: false,
    wsSelectedTags: new Set(["Campaigns"]),
    wsCollapsedGroups: new Set(["survivors", "infected", "weapons", "items"]),
    wsItems: [],
    wsSelectedWids: new Set(),
    wsDetail: null,
    wsMediaIdx: 0,
  };

  const $ = (id) => document.getElementById(id);

  function tr(key, vars) {
    const dict = I18N[state.lang] || I18N.zh;
    let s = dict[key] ?? key;
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        s = s.replace(`{${k}}`, String(v));
      }
    }
    return s;
  }

  function api() {
    return window.pywebview && window.pywebview.api;
  }

  function formatSize(bytes) {
    if (!bytes || bytes <= 0) return "-";
    const mb = bytes / 1048576;
    return mb >= 1024 ? `${(mb / 1024).toFixed(2)} GB` : `${mb.toFixed(1)} MB`;
  }

  function formatNumber(n) {
    return Number(n || 0).toLocaleString();
  }

  function formatDate(ts) {
    if (!ts || ts <= 0) return "-";
    const d = new Date(ts * 1000);
    const pad = (x) => String(x).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function translateTag(tagId) {
    if (state.wsZhTags && state.tagZhLookup[tagId]) {
      return state.tagZhLookup[tagId];
    }
    return tagId;
  }

  function renderStarsHtml(rating) {
    const r = Math.max(0, Math.min(5, Math.round(Number(rating) || 0)));
    let out = "";
    for (let i = 1; i <= 5; i++) {
      out += `<span class="${i <= r ? "ws-star-on" : "ws-star-off"}">★</span>`;
    }
    return out;
  }

  function isWidInLocalList(wid) {
    const w = String(wid);
    return state.manualWids.has(w) || state.items.some((it) => String(it.wid) === w);
  }

  function copyText(text) {
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => showToast(tr("copied_ok"), "ok")).catch(() => fallbackCopy(text));
    } else {
      fallbackCopy(text);
    }
  }

  function fallbackCopy(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    showToast(tr("copied_ok"), "ok");
  }

  function showToast(msg, type = "ok") {
    const stack = $("toast-stack");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      el.style.transition = "all 0.2s ease";
      setTimeout(() => el.remove(), 220);
    }, 3200);
  }

  // =========================================================================
  // Safe Steam BBCode -> HTML Renderer
  // =========================================================================

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderBBCode(raw) {
    const text = String(raw || "").trim();
    if (!text) return `<span style="color:var(--text-muted);">${escapeHtml(tr("ws_no_desc"))}</span>`;

    let html = escapeHtml(text);
    html = html.replace(/\[hr\]\[\/hr\]|\[hr\]/gi, '<hr style="border:none;border-top:1px solid var(--divider);margin:10px 0;"/>');
    html = html.replace(/\[h[1-3]\]([\s\S]*?)\[\/h[1-3]\]/gi, "<h4>$1</h4>");
    html = html.replace(/\[b\]([\s\S]*?)\[\/b\]/gi, "<strong>$1</strong>");
    html = html.replace(/\[i\]([\s\S]*?)\[\/i\]/gi, "<em>$1</em>");
    html = html.replace(/\[u\]([\s\S]*?)\[\/u\]/gi, "<u>$1</u>");
    html = html.replace(/\[strike\]([\s\S]*?)\[\/strike\]/gi, "<del>$1</del>");
    html = html.replace(/\[quote(?:=[^\]]+)?\]([\s\S]*?)\[\/quote\]/gi, "<blockquote>$1</blockquote>");
    html = html.replace(/\[code\]([\s\S]*?)\[\/code\]/gi, '<pre class="mono" style="background:var(--surface-card);padding:8px 10px;border-radius:7px;overflow-x:auto;">$1</pre>');
    html = html.replace(/\[img\](https?:\/\/[^\[\s]+)\[\/img\]/gi, '<img src="$1" loading="lazy" alt="Image"/>');
    html = html.replace(/\[url=(https?:\/\/[^\]]+)\]([\s\S]*?)\[\/url\]/gi, '<a data-ext-url="$1">$2</a>');
    html = html.replace(/\[url\](https?:\/\/[^\[]+)\[\/url\]/gi, '<a data-ext-url="$1">$1</a>');
    html = html.replace(/\[olist\]|\[\/olist\]|\[list\]|\[\/list\]/gi, "");
    html = html.replace(/\[\*\]/g, "• ");
    // Strip any leftover unknown tags cleanly
    html = html.replace(/\[\/?(?:spoiler|noparse|table|tr|th|td|previewyoutube=[^\]]+)\]/gi, "");
    // Bare image URLs on their own lines (e.g. steamusercontent / akamai avif/png/jpg)
    html = html.replace(
      /(^|\s)(https?:\/\/[^\s<"]+\.(?:png|jpe?g|gif|webp|avif)(?:\?[^\s<"]*)?)/gi,
      '$1<img src="$2" loading="lazy" alt="Preview"/>'
    );
    html = html.replace(/\r?\n/g, "<br/>");
    return html;
  }

  // =========================================================================
  // Modals, Lightbox & Confirm Dialog
  // =========================================================================

  let modalZCounter = 120;

  function openModal(id) {
    const m = $(id);
    if (!m) return;
    modalZCounter += 2;
    m.style.zIndex = String(modalZCounter);
    m.classList.add("open");
    m.setAttribute("aria-hidden", "false");
  }

  function closeModal(id) {
    const m = $(id);
    if (!m) return;
    m.classList.remove("open");
    m.setAttribute("aria-hidden", "true");
    if (id === "modal-qr" && api()) {
      api().cancel_qr_login();
    }
    if (id === "modal-ws-detail") {
      // Stop any playing video iframe cleanly
      $("ws-stage").innerHTML = "";
    }
  }

  function openLightbox(url) {
    if (!url) return;
    $("lightbox-img").src = url;
    const lb = $("modal-lightbox");
    lb.classList.add("open");
    lb.setAttribute("aria-hidden", "false");
  }

  function closeLightbox() {
    const lb = $("modal-lightbox");
    lb.classList.remove("open");
    lb.setAttribute("aria-hidden", "true");
    $("lightbox-img").src = "";
  }

  function showConfirm(message, titleKey = "confirm_title") {
    return new Promise((resolve) => {
      state.confirmResolver = resolve;
      $("confirm-title").textContent = tr(titleKey);
      $("confirm-message").textContent = message;
      openModal("modal-confirm");
    });
  }

  function resolveConfirm(ans) {
    closeModal("modal-confirm");
    if (state.confirmResolver) {
      const fn = state.confirmResolver;
      state.confirmResolver = null;
      fn(ans);
    }
  }

  // =========================================================================
  // View Switcher (Manager <-> Workshop Browser)
  // =========================================================================

  function switchView(view) {
    state.view = view === "workshop" ? "workshop" : "manager";
    $("tab-manager").classList.toggle("active", state.view === "manager");
    $("tab-workshop").classList.toggle("active", state.view === "workshop");
    $("view-manager").classList.toggle("hidden", state.view !== "manager");
    $("view-workshop").classList.toggle("hidden", state.view !== "workshop");

    if (state.view === "workshop" && !state.wsLoadedOnce) {
      fetchWorkshopBrowse(1);
    }
  }

  // =========================================================================
  // Theme, Language & Visual Sync
  // =========================================================================

  function applyTheme(theme, persist = false) {
    state.theme = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", state.theme);
    $("theme-light").classList.toggle("active", state.theme === "light");
    $("theme-dark").classList.toggle("active", state.theme === "dark");
    if (persist && api()) {
      api().save_ui_prefs(state.theme, state.lang, state.logCollapsed);
    }
  }

  function applyLang(lang, persist = false) {
    state.lang = lang === "en" ? "en" : "zh";
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    $("lang-zh").classList.toggle("active", state.lang === "zh");
    $("lang-en").classList.toggle("active", state.lang === "en");

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = tr(k);
    });
    document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
      const k = el.getAttribute("data-i18n-ph");
      if (k) el.setAttribute("placeholder", tr(k));
    });

    updateRunningUI();
    updateModeUI();
    renderAccounts();
    renderTable();
    updateLogCollapseUI();
    renderTagSidebar();
    renderWorkshopGrid();
    updateWorkshopTotalBadge();
    if (state.wsDetail && $("modal-ws-detail").classList.contains("open")) {
      renderWorkshopDetailModal(state.wsDetail);
    }
    if (persist && api()) {
      api().save_ui_prefs(state.theme, state.lang, state.logCollapsed);
    }
  }

  function updateRunningUI() {
    const badge = $("status-badge");
    badge.classList.toggle("running", state.running);
    $("status-badge-text").textContent = tr(state.running ? "badge_running" : "badge_idle");

    ["btn-check", "btn-download", "btn-index", "btn-enable", "btn-disable"].forEach((id) => {
      const el = $(id);
      if (el) el.disabled = state.running;
    });
    $("btn-stop").disabled = !state.running;
  }

  function updateModeUI() {
    const pill = $("mode-pill");
    pill.classList.toggle("enabled", state.coldMode);
    $("mode-pill-text").textContent = tr(state.coldMode ? "mode_ondemand" : "mode_full");
  }

  function updateLogCollapseUI() {
    const card = $("terminal-card");
    card.classList.toggle("collapsed", state.logCollapsed);
    $("btn-toggle-log").textContent = tr(state.logCollapsed ? "btn_expand" : "btn_collapse");
  }

  function syncPathInputs(cfg) {
    if (!cfg) return;
    const map = [
      ["inp-srv", cfg.left4dead2_dir || ""],
      ["inp-client", cfg.client_left4dead2_dir || ""],
      ["inp-lib", cfg.library_root || ""],
      ["inp-steamcmd", cfg.steamcmd_exe || ""],
    ];
    for (const [id, val] of map) {
      const el = $(id);
      el.value = val;
      el.title = val;
    }
  }

  function renderAccounts() {
    const sel = $("sel-account");
    sel.innerHTML = "";
    if (!state.accounts || state.accounts.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = tr("no_acc");
      sel.appendChild(opt);
      updateWorkshopAuthPill();
      return;
    }
    for (const acc of state.accounts) {
      const opt = document.createElement("option");
      const aid = String(acc.account_id || acc.steamid64 || "");
      const name = acc.persona_name || acc.account_name || aid;
      const isQr = acc.source === "qr";
      opt.value = aid;
      opt.textContent = isQr
        ? `✓ ${name} (${aid}) · ${tr("acc_tag_qr")}`
        : `${name} (${aid}) · ${tr("acc_tag_local")}`;
      if (aid === state.activeAccountId) opt.selected = true;
      sel.appendChild(opt);
    }
    if (!state.activeAccountId && state.accounts.length > 0) {
      state.activeAccountId = String(state.accounts[0].account_id || "");
    }
    updateWorkshopAuthPill();
  }

  function updateWorkshopAuthPill() {
    const pill = $("ws-auth-pill");
    if (!pill) return;
    const active = (state.accounts || []).find(
      (a) => String(a.account_id || a.steamid64 || "") === String(state.activeAccountId)
    );
    if (active && active.source === "qr") {
      const name = active.persona_name || active.account_name || active.account_id;
      pill.className = "btn btn-sm btn-success-soft";
      pill.textContent = tr("ws_auth_ok", { name });
    } else {
      pill.className = "btn btn-sm btn-accent-soft";
      pill.textContent = tr("ws_auth_need");
    }
  }

  // =========================================================================
  // Subscription Table Rendering & Sorting
  // =========================================================================

  function translateSource(item) {
    const raw = String(item.local_source || "");
    const isManual = Boolean(item.manual) || raw.includes("手动");
    if (state.lang === "en") {
      if (raw === "手动添加") return { text: tr("src_manual"), manual: true };
      if (raw === "仅账号订阅") return { text: tr("src_sub"), manual: false };
      if (raw === "客户端工坊") return { text: isManual ? `${tr("src_client")} · ${tr("src_manual")}` : tr("src_client"), manual: isManual };
      if (raw === "离线缓存") return { text: isManual ? `${tr("src_cache")} · ${tr("src_manual")}` : tr("src_cache"), manual: isManual };
      return { text: raw || tr("src_sub"), manual: isManual };
    }
    if (raw === "仅账号订阅") return { text: tr("src_sub"), manual: false };
    if (isManual && raw && !raw.includes("手动")) {
      return { text: `${raw} · 手动`, manual: true };
    }
    return { text: raw || tr("src_sub"), manual: isManual };
  }

  function hasActiveSubFilter() {
    return Boolean(
      state.subFilterQuery.trim() ||
      state.subFilterStatus !== "all" ||
      state.subFilterSource !== "all"
    );
  }

  function getFilteredSubItems() {
    const q = state.subFilterQuery.trim().toLowerCase();
    const stFlt = state.subFilterStatus;
    const srcFlt = state.subFilterSource;

    return state.items.filter((it) => {
      const wid = String(it.wid);
      if (q) {
        const title = String(it.title || "").toLowerCase();
        if (!title.includes(q) && !wid.includes(q)) return false;
      }
      if (stFlt !== "all") {
        if (stFlt === "checked") {
          if (!state.checkedWids.has(wid)) return false;
        } else if ((it.status || "ok") !== stFlt) {
          return false;
        }
      }
      if (srcFlt !== "all") {
        const rawSrc = String(it.local_source || "");
        const isManual = Boolean(it.manual) || rawSrc.includes("手动");
        if (srcFlt === "client" && rawSrc !== "客户端工坊") return false;
        if (srcFlt === "cache" && rawSrc !== "离线缓存") return false;
        if (srcFlt === "manual" && !isManual) return false;
        if (srcFlt === "sub_only" && rawSrc !== "仅账号订阅") return false;
      }
      return true;
    });
  }

  function renderTable() {
    const tbody = $("sub-tbody");
    const empty = $("empty-state");
    tbody.innerHTML = "";

    let cntMissing = 0;
    let cntUpdate = 0;
    for (const it of state.items) {
      if (it.status === "missing") cntMissing++;
      else if (it.status === "update") cntUpdate++;
    }

    const filtered = getFilteredSubItems();
    const activeFilter = hasActiveSubFilter();

    $("btn-clear-sub-filter").classList.toggle("hidden", !state.subFilterQuery.trim());
    $("btn-reset-sub-filter").classList.toggle("hidden", !activeFilter);
    const matchHint = $("sub-filter-count");
    if (activeFilter && state.items.length > 0) {
      matchHint.textContent = tr("flt_match_fmt", { m: filtered.length, t: state.items.length });
      matchHint.classList.remove("hidden");
    } else {
      matchHint.classList.add("hidden");
    }

    if (!filtered.length) {
      empty.classList.remove("hidden");
      $("empty-state-title").textContent = tr(activeFilter && state.items.length ? "flt_empty_title" : "empty_title");
      $("empty-state-desc").textContent = tr(activeFilter && state.items.length ? "flt_empty_desc" : "empty_desc");
    } else {
      empty.classList.add("hidden");
      const frag = document.createDocumentFragment();
      filtered.forEach((it, index) => {
        const wid = String(it.wid);
        const isChecked = state.checkedWids.has(wid);
        const isDownloading = state.downloadingWids.has(wid);
        const st = isDownloading ? "downloading" : (it.status || "ok");

        const trEl = document.createElement("tr");
        if (isChecked) trEl.className = "checked";
        trEl.dataset.wid = wid;

        const stText =
          st === "downloading" ? tr("st_downloading")
            : st === "missing" ? tr("st_missing")
            : st === "update" ? tr("st_update")
            : tr("st_ok");

        const srcInfo = translateSource(it);

        const tdIdx = document.createElement("td");
        tdIdx.className = "col-center col-idx-cell mono";
        tdIdx.textContent = String(index + 1);

        const tdChk = document.createElement("td");
        tdChk.className = "col-center";
        const box = document.createElement("span");
        box.className = `chk-box${isChecked ? " on" : ""}`;
        box.innerHTML = isChecked
          ? '<svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="2 6.5 4.8 9.2 10 3.2"></polyline></svg>'
          : "";
        tdChk.appendChild(box);

        const tdWid = document.createElement("td");
        tdWid.className = "col-center col-wid-cell mono";
        tdWid.textContent = wid;

        const tdTitle = document.createElement("td");
        tdTitle.className = "col-title-cell";
        tdTitle.textContent = it.title || wid;
        tdTitle.title = it.title || wid;

        const tdSize = document.createElement("td");
        tdSize.className = "col-right col-size-cell mono";
        tdSize.textContent = formatSize(it.size);

        const tdStatus = document.createElement("td");
        tdStatus.className = "col-center";
        const stBadge = document.createElement("span");
        stBadge.className = `badge-status ${st}`;
        stBadge.textContent = stText;
        tdStatus.appendChild(stBadge);

        const tdSource = document.createElement("td");
        tdSource.className = "col-center";
        const srcBadge = document.createElement("span");
        srcBadge.className = `badge-source${srcInfo.manual ? " manual" : ""}`;
        srcBadge.textContent = srcInfo.text;
        tdSource.appendChild(srcBadge);

        trEl.append(tdIdx, tdChk, tdWid, tdTitle, tdSize, tdStatus, tdSource);
        frag.appendChild(trEl);
      });
      tbody.appendChild(frag);
    }

    $("stat-total").textContent = String(state.items.length);
    $("stat-missing").textContent = String(cntMissing);
    $("stat-update").textContent = String(cntUpdate);
    $("stat-checked").textContent = String(state.checkedWids.size);

    ["idx", "chk", "wid", "title", "size", "status", "source"].forEach((col) => {
      const ind = $(`sort-${col}`);
      if (!ind) return;
      ind.textContent = state.sortCol === col ? (state.sortDesc ? "↓" : "↑") : "";
    });
  }

  function sortByColumn(col) {
    if (!state.items.length) return;
    if (state.sortCol === col) {
      state.sortDesc = !state.sortDesc;
    } else {
      state.sortCol = col;
      state.sortDesc = false;
    }
    const dir = state.sortDesc ? -1 : 1;
    if (col === "idx") {
      state.items.reverse();
    } else if (col === "chk") {
      state.items.sort((a, b) => ((state.checkedWids.has(String(b.wid)) ? 1 : 0) - (state.checkedWids.has(String(a.wid)) ? 1 : 0)) * dir);
    } else if (col === "wid") {
      state.items.sort((a, b) => (Number(a.wid) - Number(b.wid)) * dir);
    } else if (col === "title") {
      state.items.sort((a, b) => String(a.title || "").localeCompare(String(b.title || ""), undefined, { sensitivity: "base" }) * dir);
    } else if (col === "size") {
      state.items.sort((a, b) => ((Number(a.size) || 0) - (Number(b.size) || 0)) * dir);
    } else if (col === "status") {
      const order = { missing: 0, update: 1, ok: 2 };
      state.items.sort((a, b) => ((order[a.status] ?? 9) - (order[b.status] ?? 9)) * dir);
    } else if (col === "source") {
      state.items.sort((a, b) => String(a.local_source || "").localeCompare(String(b.local_source || "")) * dir);
    }
    renderTable();
  }

  // =========================================================================
  // Workshop Browser: Sidebar, Sorting, Cards, Pagination & Rich Detail Modal
  // =========================================================================

  function renderTagSidebar() {
    const host = $("ws-tag-groups-container");
    if (!host) return;
    host.innerHTML = "";
    $("ws-opt-only-maps").checked = state.wsSelectedTags.has("Campaigns");
    $("ws-opt-zh-tags").checked = state.wsZhTags;
    $("ws-opt-id-mode").checked = state.wsIdMode;

    for (const grp of state.tagGroups) {
      const sec = document.createElement("div");
      const isCollapsed = state.wsCollapsedGroups.has(grp.key);
      sec.className = `ws-filter-section${isCollapsed ? " collapsed" : ""}`;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ws-filter-heading";
      const grpTitle = state.wsZhTags ? `${grp.zh} · ${grp.en}` : grp.en;
      btn.innerHTML = `<span>${escapeHtml(grpTitle)}</span><span>${isCollapsed ? "▸" : "▾"}</span>`;
      btn.addEventListener("click", () => {
        if (state.wsCollapsedGroups.has(grp.key)) state.wsCollapsedGroups.delete(grp.key);
        else state.wsCollapsedGroups.add(grp.key);
        renderTagSidebar();
      });

      const list = document.createElement("div");
      list.className = "ws-filter-list";
      for (const tag of grp.tags) {
        const checked = state.wsSelectedTags.has(tag.id);
        const lbl = document.createElement("label");
        lbl.className = `ws-check-item${checked ? " active" : ""}`;
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = checked;
        cb.addEventListener("change", () => {
          if (cb.checked) state.wsSelectedTags.add(tag.id);
          else state.wsSelectedTags.delete(tag.id);
          renderTagSidebar();
          fetchWorkshopBrowse(1);
        });
        const span = document.createElement("span");
        span.textContent = state.wsZhTags ? tag.zh : tag.en;
        lbl.append(cb, span);
        list.appendChild(lbl);
      }

      sec.append(btn, list);
      host.appendChild(sec);
    }
  }

  function updateWorkshopTotalBadge() {
    $("ws-total-chip").textContent = tr("ws_total_fmt", { n: formatNumber(state.wsTotalCount) });
    const showDays = state.wsSort === "trend" || state.wsSort === "toprated";
    $("ws-days-wrap").classList.toggle("hidden", !showDays);
    const hasSel = state.wsSelectedWids.size > 0;
    $("ws-btn-batch-sub").classList.toggle("hidden", !hasSel);
    $("ws-btn-batch-add").classList.toggle("hidden", !hasSel);
    $("ws-sel-count-sub").textContent = String(state.wsSelectedWids.size);
    $("ws-sel-count").textContent = String(state.wsSelectedWids.size);
    $("ws-prev-page").disabled = state.wsLoading || state.wsPage <= 1;
    $("ws-next-page").disabled = state.wsLoading || state.wsPage >= state.wsTotalPages;
    $("ws-page-input").value = String(state.wsPage);
    $("ws-total-pages").textContent = String(state.wsTotalPages);
  }

  function renderWorkshopSkeletons() {
    const grid = $("ws-grid");
    $("ws-empty").classList.add("hidden");
    grid.innerHTML = "";
    const frag = document.createDocumentFragment();
    for (let i = 0; i < 12; i++) {
      const card = document.createElement("div");
      card.className = "ws-skeleton-card";
      card.innerHTML =
        '<div class="ws-skel-box" style="aspect-ratio:16/10;"></div>' +
        '<div style="padding:10px;display:flex;flex-direction:column;gap:7px;">' +
        '<div class="ws-skel-box" style="height:10px;width:48%;border-radius:4px;"></div>' +
        '<div class="ws-skel-box" style="height:13px;width:88%;border-radius:4px;"></div>' +
        '<div class="ws-skel-box" style="height:10px;width:62%;border-radius:4px;"></div>' +
        "</div>";
      frag.appendChild(card);
    }
    grid.appendChild(frag);
  }

  function renderWorkshopGrid() {
    if (state.wsLoading) {
      renderWorkshopSkeletons();
      return;
    }
    const grid = $("ws-grid");
    const empty = $("ws-empty");
    grid.innerHTML = "";

    if (!state.wsItems.length) {
      empty.classList.remove("hidden");
      updateWorkshopTotalBadge();
      return;
    }
    empty.classList.add("hidden");

    const frag = document.createDocumentFragment();
    for (const item of state.wsItems) {
      const wid = String(item.wid);
      const isSelected = state.wsSelectedWids.has(wid);
      const isSubbed = state.subscribedWids.has(wid);
      const isSubBusy = state.subscribingWids.has(wid);
      const inList = isWidInLocalList(wid);

      const card = document.createElement("article");
      card.className = `ws-card${isSelected ? " selected" : ""}`;
      card.dataset.wid = wid;

      const tagsHtml = (item.tags || []).slice(0, 3)
        .map((t) => `<span class="ws-overlay-tag">${escapeHtml(translateTag(t))}</span>`)
        .join("");

      const votesText = item.total_votes > 0
        ? tr("ws_votes_fmt", { n: formatNumber(item.total_votes) })
        : tr("ws_not_rated");

      const previewSrc = item.preview_url
        ? (item.preview_url.includes("?") ? item.preview_url : `${item.preview_url}?imw=512&imh=320&ima=fit&impolicy=Letterbox&imcolor=%23000000&letterbox=true`)
        : "";

      const leftBadgeHtml = isSubbed
        ? `<span class="ws-sub-pill">${escapeHtml(tr("ws_sub_badge"))}</span>`
        : (inList ? `<span class="ws-added-pill">${escapeHtml(tr("ws_added_badge"))}</span>` : "<span></span>");

      const subBtnText = isSubBusy
        ? tr("ws_card_busy")
        : (isSubbed ? tr("ws_card_subbed") : tr("ws_card_sub"));

      card.innerHTML = `
        <div class="ws-card-thumb">
          ${previewSrc ? `<img src="${escapeHtml(previewSrc)}" loading="lazy" alt="" />` : ""}
          <div class="ws-card-top-badges">
            ${leftBadgeHtml}
            <button type="button" class="ws-card-sel-btn" data-toggle-wid="${escapeHtml(wid)}" title="Select">
              ${isSelected ? "✓" : "+"}
            </button>
          </div>
          <div class="ws-card-overlay">
            <div class="ws-overlay-tags">${tagsHtml}</div>
            <div class="ws-overlay-meta">
              <span class="tabular">${escapeHtml(votesText)}</span>
              <span>🔍</span>
            </div>
          </div>
        </div>
        <div class="ws-card-info">
          <div class="ws-stars-row">
            <div class="ws-stars">${renderStarsHtml(item.star_rating)}</div>
            <span class="ws-votes-mini tabular">${item.total_votes > 0 ? formatNumber(item.total_votes) : ""}</span>
          </div>
          <div class="ws-card-title" title="${escapeHtml(item.title)}">${escapeHtml(item.title)}</div>
          <div class="ws-card-foot">
            <span class="ws-card-author" title="${escapeHtml(item.author)}">${escapeHtml(tr("ws_author_prefix") + (item.author || "-"))}</span>
            <span class="mono" style="flex-shrink:0;">${escapeHtml(formatSize(item.size))}</span>
          </div>
          <div class="ws-card-sub-bar">
            <button type="button" class="ws-card-sub-btn${isSubbed ? " subscribed" : ""}" data-sub-wid="${escapeHtml(wid)}" ${isSubBusy ? "disabled" : ""}>
              ${escapeHtml(subBtnText)}
            </button>
          </div>
        </div>
      `;

      const selBtn = card.querySelector("[data-toggle-wid]");
      selBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (state.wsSelectedWids.has(wid)) state.wsSelectedWids.delete(wid);
        else state.wsSelectedWids.add(wid);
        renderWorkshopGrid();
      });

      const subBtn = card.querySelector("[data-sub-wid]");
      subBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        requestWorkshopSubscribe([wid], isSubbed);
      });

      card.addEventListener("click", () => openWorkshopDetail(wid));
      frag.appendChild(card);
    }
    grid.appendChild(frag);
    updateWorkshopTotalBadge();
  }

  function fetchWorkshopBrowse(page = 1) {
    if (!api()) return;
    state.wsLoadedOnce = true;
    state.wsLoading = true;
    state.wsPage = Math.max(1, Number(page) || 1);
    state.wsQuery = $("ws-search-input").value.trim();
    $("ws-clear-search").classList.toggle("hidden", !state.wsQuery);
    state.wsReqSeq += 1;

    renderWorkshopSkeletons();
    updateWorkshopTotalBadge();
    $("ws-grid-scroll").scrollTop = 0;

    api().browse_workshop({
      req_id: state.wsReqSeq,
      query: state.wsQuery,
      sort: state.wsSort,
      days: state.wsDays,
      tags: Array.from(state.wsSelectedTags),
      page: state.wsPage,
      id_mode: state.wsIdMode,
    });
  }

  function openWorkshopDetail(wid) {
    if (!api()) return;
    state.wsDetailReqSeq += 1;
    state.wsDetail = null;
    state.wsMediaIdx = 0;

    const previewItem = state.wsItems.find((x) => String(x.wid) === String(wid));
    $("ws-detail-title").textContent = previewItem ? previewItem.title : `Workshop #${wid}`;
    $("ws-detail-wid-copy").textContent = `ID: ${wid}`;
    $("ws-detail-loading").classList.remove("hidden");
    $("ws-detail-content").classList.add("hidden");
    openModal("modal-ws-detail");

    api().get_workshop_detail(String(wid), state.wsDetailReqSeq);
  }

  function renderStageMedia(detail, idx, autoPlayVideo = false) {
    const media = detail.media || [];
    const stage = $("ws-stage");
    stage.innerHTML = "";
    if (!media.length) {
      stage.innerHTML = '<div style="color:#9A958C;font-size:12.5px;">No Preview Media</div>';
      return;
    }

    const safeIdx = ((idx % media.length) + media.length) % media.length;
    state.wsMediaIdx = safeIdx;
    const item = media[safeIdx];

    if (item.type === "video") {
      if (autoPlayVideo) {
        const ifr = document.createElement("iframe");
        ifr.src = item.embed_url;
        ifr.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen";
        ifr.allowFullscreen = true;
        stage.appendChild(ifr);
      } else {
        const cover = document.createElement("div");
        cover.className = "ws-video-cover";
        cover.innerHTML = `<img src="${escapeHtml(item.thumb)}" alt="Video Thumbnail" /><div class="ws-video-play-btn"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><polygon points="8 5 19 12 8 19 8 5"></polygon></svg></div>`;
        cover.addEventListener("click", () => renderStageMedia(detail, safeIdx, true));
        stage.appendChild(cover);
      }

      const extBtn = document.createElement("button");
      extBtn.type = "button";
      extBtn.className = "ws-stage-ext-video";
      extBtn.textContent = tr("ws_watch_ext");
      extBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (api()) api().open_external_url(item.watch_url);
      });
      stage.appendChild(extBtn);
    } else {
      const img = document.createElement("img");
      img.src = item.url;
      img.alt = detail.title || "";
      img.addEventListener("click", () => openLightbox(item.url));
      stage.appendChild(img);
    }

    if (media.length > 1) {
      const prev = document.createElement("button");
      prev.type = "button";
      prev.className = "ws-stage-nav prev";
      prev.textContent = "‹";
      prev.addEventListener("click", (ev) => {
        ev.stopPropagation();
        renderStageMedia(detail, safeIdx - 1, false);
        highlightActiveThumb();
      });

      const next = document.createElement("button");
      next.type = "button";
      next.className = "ws-stage-nav next";
      next.textContent = "›";
      next.addEventListener("click", (ev) => {
        ev.stopPropagation();
        renderStageMedia(detail, safeIdx + 1, false);
        highlightActiveThumb();
      });

      const counter = document.createElement("span");
      counter.className = "ws-stage-counter mono";
      counter.textContent = `${safeIdx + 1} / ${media.length}`;

      stage.append(prev, next, counter);
    }
  }

  function highlightActiveThumb() {
    document.querySelectorAll("#ws-thumbs-strip .ws-thumb-item").forEach((el, i) => {
      el.classList.toggle("active", i === state.wsMediaIdx);
    });
  }

  function updateDetailAddButton(detail) {
    const wid = String(detail.wid);
    const subBtn = $("ws-detail-btn-sub");
    const isSubbed = state.subscribedWids.has(wid);
    const isSubBusy = state.subscribingWids.has(wid);
    subBtn.disabled = isSubBusy;
    if (isSubBusy) {
      subBtn.className = "btn btn-neutral btn-subscribe-hero";
      subBtn.textContent = tr("ws_card_busy");
    } else if (isSubbed) {
      subBtn.className = "btn btn-neutral btn-subscribe-hero";
      subBtn.textContent = tr("ws_detail_subbed");
    } else {
      subBtn.className = "btn btn-success-soft btn-subscribe-hero";
      subBtn.textContent = tr("ws_detail_sub");
    }

    const btn = $("ws-detail-btn-add");
    const inList = isWidInLocalList(detail.wid);
    btn.className = inList ? "btn btn-success-soft" : "btn btn-primary";
    btn.textContent = tr(inList ? "ws_detail_added" : "ws_detail_add");
  }

  function requestWorkshopSubscribe(wids, unsubscribe = false) {
    if (!api()) return;
    const clean = (wids || []).map(String).filter((w) => /^\d+$/.test(w));
    if (!clean.length) return;
    clean.forEach((w) => state.subscribingWids.add(w));
    renderWorkshopGrid();
    if (state.wsDetail && $("modal-ws-detail").classList.contains("open")) {
      updateDetailAddButton(state.wsDetail);
    }
    const accId = state.activeAccountId || $("sel-account").value || "";
    api().subscribe_workshop(accId, clean, Boolean(unsubscribe));
  }

  function renderWorkshopDetailModal(detail) {
    state.wsDetail = detail;
    $("ws-detail-loading").classList.add("hidden");
    $("ws-detail-content").classList.remove("hidden");

    $("ws-detail-title").textContent = detail.title || detail.wid;
    $("ws-detail-wid-copy").textContent = `ID: ${detail.wid}`;

    // Gallery
    renderStageMedia(detail, state.wsMediaIdx, false);
    const strip = $("ws-thumbs-strip");
    strip.innerHTML = "";
    const media = detail.media || [];
    media.forEach((m, idx) => {
      const th = document.createElement("div");
      th.className = `ws-thumb-item${idx === state.wsMediaIdx ? " active" : ""}`;
      th.innerHTML = `<img src="${escapeHtml(m.thumb || m.url)}" loading="lazy" alt="" />${m.type === "video" ? '<div class="ws-thumb-play">▶</div>' : ""}`;
      th.addEventListener("click", () => {
        renderStageMedia(detail, idx, false);
        highlightActiveThumb();
      });
      strip.appendChild(th);
    });

    // Rating
    $("ws-detail-stars").innerHTML = renderStarsHtml(detail.star_rating);
    $("ws-detail-votes").textContent = detail.total_votes > 0
      ? tr("ws_votes_fmt", { n: formatNumber(detail.total_votes) })
      : (detail.ratings_text || tr("ws_not_rated"));

    // Action button
    updateDetailAddButton(detail);

    // Creator
    const av = $("ws-detail-avatar");
    const authorName = detail.author || detail.creator || "-";
    $("ws-detail-author").textContent = authorName;
    if (detail.author_avatar) {
      av.innerHTML = `<img src="${escapeHtml(detail.author_avatar)}" alt="" />`;
    } else {
      av.textContent = String(authorName).slice(0, 1).toUpperCase();
    }

    // Stats & Dates
    $("ws-stat-views").textContent = formatNumber(detail.views);
    $("ws-stat-subs").textContent = formatNumber(detail.subscriptions);
    $("ws-stat-favs").textContent = formatNumber(detail.favorited);
    $("ws-kv-size").textContent = formatSize(detail.size);
    $("ws-kv-created").textContent = formatDate(detail.time_created);
    $("ws-kv-updated").textContent = formatDate(detail.time_updated);

    // Clickable Tag Chips
    const tagsEl = $("ws-detail-tags");
    tagsEl.innerHTML = "";
    (detail.tags || []).forEach((t) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "ws-tag-chip";
      chip.textContent = translateTag(t);
      chip.addEventListener("click", () => {
        state.wsSelectedTags = new Set([t]);
        closeModal("modal-ws-detail");
        renderTagSidebar();
        fetchWorkshopBrowse(1);
      });
      tagsEl.appendChild(chip);
    });

    // Required items
    const reqBox = $("ws-detail-req-box");
    const reqList = $("ws-detail-req-list");
    const reqItems = detail.required_items || [];
    if (reqItems.length > 0) {
      reqBox.classList.remove("hidden");
      reqList.innerHTML = "";
      reqItems.forEach((ri) => {
        const row = document.createElement("div");
        row.className = "ws-req-item";
        row.innerHTML = `<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">• ${escapeHtml(ri.title)}</span><span class="mono" style="color:var(--text-muted);font-size:11px;">${escapeHtml(ri.wid)}</span>`;
        row.style.cursor = "pointer";
        row.addEventListener("click", () => openWorkshopDetail(ri.wid));
        reqList.appendChild(row);
      });
    } else {
      reqBox.classList.add("hidden");
    }

    // Description BBCode
    const descEl = $("ws-detail-desc");
    descEl.innerHTML = renderBBCode(detail.description);
    descEl.querySelectorAll("a[data-ext-url]").forEach((a) => {
      a.addEventListener("click", (ev) => {
        ev.preventDefault();
        if (api()) api().open_external_url(a.getAttribute("data-ext-url"));
      });
    });
    descEl.querySelectorAll("img").forEach((img) => {
      img.style.cursor = "zoom-in";
      img.addEventListener("click", () => openLightbox(img.src));
    });
  }

  async function addWorkshopItemsToList(itemsToAdd) {
    if (!api() || !itemsToAdd.length) return;
    const res = await api().add_manual_items(itemsToAdd);
    const existing = new Set(state.items.map((it) => String(it.wid)));
    for (const r of itemsToAdd) {
      const wid = String(r.wid);
      state.manualWids.add(wid);
      if (!existing.has(wid)) {
        state.items.unshift({
          wid,
          title: r.title || wid,
          size: r.size || 0,
          time_updated: r.time_updated || 0,
          status: "missing",
          reason: "未下载",
          local_source: "手动添加",
          subscribed: false,
          manual: true,
        });
        state.checkedWids.add(wid);
      }
    }
    renderTable();
    renderWorkshopGrid();
    const added = res ? res.added : itemsToAdd.length;
    const msg = tr("search_added", { n: added });
    appendLogs([`[完成] ${msg}`]);
    showToast(msg, "ok");
  }

  // =========================================================================
  // Terminal Log Stream with Soft Semantic Highlighting
  // =========================================================================

  function classifyLogLine(line) {
    const t = line.trim();
    if (!t) return "log-info";
    if (t.startsWith("> ")) return "log-cmd";
    if (/\[(错误|异常|ERR|ERROR|权限不足)\]|失败|failed/i.test(t)) return "log-err";
    if (/\[(警告|WARN|已中止|STOPPED)\]|可更新|有更新/i.test(t)) return "log-warn";
    if (/\[(完成|DONE|插件|账号)\]|成功|已最新|OK\b/i.test(t)) return "log-ok";
    return "log-info";
  }

  function appendLogs(lines) {
    const out = $("terminal-output");
    const frag = document.createDocumentFragment();
    const list = Array.isArray(lines) ? lines : [String(lines)];
    for (const raw of list) {
      const parts = String(raw).split(/\r?\n/);
      for (let i = 0; i < parts.length; i++) {
        const text = parts[i];
        if (i === parts.length - 1 && text === "") continue;
        const span = document.createElement("span");
        span.className = `log-line ${classifyLogLine(text)}`;
        span.textContent = text;
        frag.appendChild(span);
      }
    }
    out.appendChild(frag);
    while (out.childNodes.length > 2500) {
      out.removeChild(out.firstChild);
    }
    out.scrollTop = out.scrollHeight;
  }

  // =========================================================================
  // Backend Event Dispatcher (pushed via window.evaluate_js)
  // =========================================================================

  window.__onBackendEvent = async function (eventName, payload) {
    switch (eventName) {
      case "win_state": {
        updateMaxIcon(Boolean(payload.maximized));
        break;
      }
      case "log":
        appendLogs(payload.lines || []);
        break;
      case "task_state":
        state.running = Boolean(payload.running);
        if (typeof payload.cold_mode === "boolean") {
          state.coldMode = payload.cold_mode;
          updateModeUI();
        }
        if (!state.running && state.downloadingWids.size > 0) {
          state.downloadingWids.clear();
          renderTable();
        }
        updateRunningUI();
        break;
      case "subscriptions":
        state.items = Array.isArray(payload.items) ? payload.items : [];
        state.checkedWids = new Set(
          state.items
            .filter((it) => it.status === "missing" || it.status === "update")
            .map((it) => String(it.wid))
        );
        state.downloadingWids.clear();
        renderTable();
        if (state.wsItems.length) renderWorkshopGrid();
        break;
      case "task_done": {
        state.running = false;
        state.downloadingWids.clear();
        if (typeof payload.cold_mode === "boolean") {
          state.coldMode = payload.cold_mode;
          updateModeUI();
        }
        updateRunningUI();
        renderTable();
        if (payload.was_stopped) {
          appendLogs([tr("stopped")]);
          showToast(tr("stopped"), "warn");
        } else if (payload.rc === 0) {
          appendLogs([tr("done_ok")]);
          if (payload.kind === "download") {
            const accId = $("sel-account").value || "";
            api().check_subscriptions(accId);
          }
        } else if (payload.rc === 2) {
          appendLogs([tr("done_err", { rc: payload.rc })]);
          const ok = await showConfirm(tr("need_admin_symlink"), "need_admin_title");
          if (ok) api().relaunch_as_admin();
        } else {
          appendLogs([tr("done_err", { rc: payload.rc })]);
          showToast(tr("done_err", { rc: payload.rc }), "err");
        }
        break;
      }
      case "qr_ready":
      case "qr_refresh": {
        const img = $("qr-img");
        img.src = payload.data_uri;
        img.classList.remove("hidden");
        $("qr-spinner").classList.add("hidden");
        const st = $("qr-status");
        st.className = "qr-status";
        st.textContent = tr("qr_waiting");
        break;
      }
      case "qr_success": {
        const st = $("qr-status");
        st.className = "qr-status ok";
        st.textContent = tr("qr_ok", { name: payload.display_name || "" });
        if (Array.isArray(payload.accounts)) {
          state.accounts = payload.accounts;
          state.activeAccountId = String(payload.active_account_id || "");
          renderAccounts();
        }
        if (Array.isArray(payload.subscribed_wids)) {
          state.subscribedWids = new Set(payload.subscribed_wids.map(String));
          renderWorkshopGrid();
        }
        showToast(tr("qr_ok", { name: payload.display_name || "" }), "ok");
        setTimeout(() => {
          closeModal("modal-qr");
          if (state.pendingSubRequest) {
            const req = state.pendingSubRequest;
            state.pendingSubRequest = null;
            requestWorkshopSubscribe(req.wids, req.unsubscribe);
          }
        }, 700);
        break;
      }
      case "qr_error": {
        $("qr-spinner").classList.add("hidden");
        const st = $("qr-status");
        st.className = "qr-status err";
        st.textContent = tr("qr_err", { err: payload.error || "" });
        break;
      }
      case "ws_browse_done": {
        if (payload.req_id && payload.req_id !== state.wsReqSeq) return;
        state.wsLoading = false;
        state.wsItems = Array.isArray(payload.items) ? payload.items : [];
        state.wsPage = Number(payload.current_page) || 1;
        state.wsTotalPages = Math.max(1, Number(payload.total_pages) || 1);
        state.wsTotalCount = Number(payload.total_count) || state.wsItems.length;
        if (payload.browse_url) state.wsBrowseUrl = payload.browse_url;
        renderWorkshopGrid();
        break;
      }
      case "ws_browse_error": {
        if (payload.req_id && payload.req_id !== state.wsReqSeq) return;
        state.wsLoading = false;
        state.wsItems = [];
        renderWorkshopGrid();
        showToast(payload.error || "Workshop fetch failed", "err");
        appendLogs([`[Workshop Error] ${payload.error || ""}`]);
        break;
      }
      case "ws_detail_done": {
        if (payload.req_id && payload.req_id !== state.wsDetailReqSeq) return;
        renderWorkshopDetailModal(payload);
        break;
      }
      case "ws_detail_error": {
        if (payload.req_id && payload.req_id !== state.wsDetailReqSeq) return;
        closeModal("modal-ws-detail");
        showToast(payload.error || "Failed to load detail", "err");
        break;
      }
      case "ws_subscribe_done": {
        const allTouched = [
          ...(payload.wids || []),
          ...(payload.succeeded || []),
          ...((payload.failed || []).map((f) => f.wid)),
        ].map(String);
        allTouched.forEach((w) => state.subscribingWids.delete(w));

        if (payload.need_qr_login) {
          state.pendingSubRequest = {
            wids: (payload.wids || []).map(String),
            unsubscribe: Boolean(payload.unsubscribe),
          };
          $("btn-sub-qr-now").textContent = tr(payload.unsubscribe ? "sub_auth_qr_unsub" : "sub_auth_qr");
          renderWorkshopGrid();
          if (state.wsDetail && $("modal-ws-detail").classList.contains("open")) {
            updateDetailAddButton(state.wsDetail);
          }
          openModal("modal-sub-auth");
          break;
        }

        if (Array.isArray(payload.subscribed_wids)) {
          state.subscribedWids = new Set(payload.subscribed_wids.map(String));
        }
        const okList = Array.isArray(payload.succeeded) ? payload.succeeded : [];
        if (okList.length > 0) {
          const okSet = new Set(okList.map(String));
          okList.forEach((w) => {
            if (payload.unsubscribe) state.subscribedWids.delete(String(w));
            else state.subscribedWids.add(String(w));
          });
          if (payload.unsubscribe) {
            const delSet = new Set((payload.deleted_wids || []).map(String));
            state.items = state.items.filter((it) => {
              const wid = String(it.wid);
              if (delSet.has(wid)) return false;
              if (okSet.has(wid) && it.local_source === "仅账号订阅") return false;
              return true;
            });
            state.items.forEach((it) => {
              if (okSet.has(String(it.wid))) {
                it.subscribed = false;
              }
            });
            okList.forEach((w) => state.checkedWids.delete(String(w)));
            renderTable();
          }
          if (payload.unsubscribe && Number(payload.deleted_files || 0) > 0) {
            showToast(tr("ws_unsub_clean_ok", { n: okList.length, size: formatSize(payload.freed_bytes || 0) }), "ok");
          } else {
            showToast(tr(payload.unsubscribe ? "ws_unsub_ok" : "ws_sub_ok", { n: okList.length }), "ok");
          }
        } else {
          const err = payload.error || ((payload.failed && payload.failed[0] && payload.failed[0].error) || "Unknown error");
          showToast(tr("ws_sub_err", { err }), "err");
        }
        renderWorkshopGrid();
        if (state.wsDetail && $("modal-ws-detail").classList.contains("open")) {
          updateDetailAddButton(state.wsDetail);
        }
        break;
      }
    }
  };

  // =========================================================================
  // Path Persistence Helper
  // =========================================================================

  let saveTimer = null;

  async function persistPathsNow() {
    if (!api()) return;
    const res = await api().save_paths(
      $("inp-srv").value.trim(),
      $("inp-client").value.trim(),
      $("inp-lib").value.trim(),
      $("inp-steamcmd").value.trim()
    );
    if (!res) return;
    syncPathInputs(res.cfg);
    state.coldMode = Boolean(res.cold_mode);
    updateModeUI();
    if (Array.isArray(res.accounts)) {
      state.accounts = res.accounts;
      state.activeAccountId = String(res.active_account_id || state.activeAccountId || "");
      renderAccounts();
    }
    if (res.addons_copied && res.addons_copied > 0) {
      showToast(tr("addons_installed", { n: res.addons_copied }), "ok");
    }
  }

  function scheduleSavePaths() {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(persistPathsNow, 260);
  }

  // =========================================================================
  // Event Wiring
  // =========================================================================

  function bindEvents() {
    // View Switcher Tabs
    $("tab-manager").addEventListener("click", () => switchView("manager"));
    $("tab-workshop").addEventListener("click", () => switchView("workshop"));

    // Native Win32 Frameless Window Drag (entire top bar except interactive buttons/inputs)
    const isHeaderInteractive = (target) =>
      Boolean(target && target.closest("button, a, input, select, textarea, label"));

    $("app-header").addEventListener("mousedown", (ev) => {
      if (ev.button !== 0 || ev.detail > 1) return;
      if (isHeaderInteractive(ev.target)) return;
      ev.preventDefault();
      if (api()) api().win_start_drag();
    });

    // Window controls
    $("btn-win-min").addEventListener("click", () => api() && api().win_minimize());
    $("btn-win-max").addEventListener("click", async () => {
      if (!api()) return;
      const res = await api().win_toggle_maximize();
      if (res) updateMaxIcon(Boolean(res.maximized));
    });
    $("app-header").addEventListener("dblclick", async (ev) => {
      if (isHeaderInteractive(ev.target)) return;
      if (!api()) return;
      const res = await api().win_toggle_maximize();
      if (res) updateMaxIcon(Boolean(res.maximized));
    });
    $("btn-win-close").addEventListener("click", async () => {
      await persistPathsNow();
      if (api()) api().win_close();
    });

    // Theme & Language toggles
    $("lang-zh").addEventListener("click", () => applyLang("zh", true));
    $("lang-en").addEventListener("click", () => applyLang("en", true));
    $("theme-light").addEventListener("click", () => applyTheme("light", true));
    $("theme-dark").addEventListener("click", () => applyTheme("dark", true));

    // Path inputs & native browse dialogs
    ["inp-srv", "inp-client", "inp-lib", "inp-steamcmd"].forEach((id) => {
      const el = $(id);
      el.addEventListener("blur", persistPathsNow);
      el.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          el.blur();
          persistPathsNow();
        }
      });
      el.addEventListener("input", () => {
        el.title = el.value;
        scheduleSavePaths();
      });
    });

    document.querySelectorAll("[data-browse]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!api()) return;
        const kind = btn.getAttribute("data-browse");
        const res = await api().browse_path(kind);
        if (!res || res.cancelled) return;
        syncPathInputs(res.cfg);
        state.coldMode = Boolean(res.cold_mode);
        updateModeUI();
        if (Array.isArray(res.accounts)) {
          state.accounts = res.accounts;
          state.activeAccountId = String(res.active_account_id || state.activeAccountId || "");
          renderAccounts();
        }
        if (res.addons_copied && res.addons_copied > 0) {
          showToast(tr("addons_installed", { n: res.addons_copied }), "ok");
        }
      });
    });

    // Steam Account controls
    $("sel-account").addEventListener("change", async () => {
      state.activeAccountId = $("sel-account").value;
      updateWorkshopAuthPill();
      if (api()) {
        const res = await api().select_account(state.activeAccountId);
        if (res && Array.isArray(res.subscribed_wids)) {
          state.subscribedWids = new Set(res.subscribed_wids.map(String));
          if (state.wsItems.length) renderWorkshopGrid();
        }
      }
    });

    const openQrModalFlow = () => {
      if (!api()) return;
      $("qr-img").classList.add("hidden");
      $("qr-spinner").classList.remove("hidden");
      const st = $("qr-status");
      st.className = "qr-status";
      st.textContent = tr("qr_loading");
      openModal("modal-qr");
      api().start_qr_login();
    };

    $("btn-qr-login").addEventListener("click", openQrModalFlow);
    $("ws-auth-pill").addEventListener("click", openQrModalFlow);

    $("btn-logout").addEventListener("click", async () => {
      if (!api()) return;
      const aid = $("sel-account").value || "";
      const res = await api().logout_account(aid);
      if (!res) return;
      if (Array.isArray(res.accounts)) {
        state.accounts = res.accounts;
        state.activeAccountId = String(res.active_account_id || "");
        renderAccounts();
      }
      if (res.kind === "qr") {
        const msg = tr("logout_done", { name: res.name || aid });
        appendLogs([`[账号] ${msg}`]);
        showToast(msg, "ok");
      } else if (res.kind === "local") {
        const msg = tr("logout_local");
        appendLogs([`[账号] ${msg}`]);
        showToast(msg, "warn");
      }
    });

    // Primary task buttons
    $("btn-check").addEventListener("click", async () => {
      await persistPathsNow();
      if (!$("inp-lib").value.trim()) {
        showToast(tr("need_lib"), "warn");
        return;
      }
      const res = await api().check_subscriptions($("sel-account").value || "");
      if (res && !res.ok && res.error_key) showToast(tr(res.error_key), "warn");
    });

    $("btn-download").addEventListener("click", async () => {
      await persistPathsNow();
      if (!$("inp-lib").value.trim()) {
        showToast(tr("need_lib"), "warn");
        return;
      }
      const selected = state.items
        .map((it) => String(it.wid))
        .filter((wid) => state.checkedWids.has(wid));
      if (!selected.length) {
        showToast(tr("no_selection"), "warn");
        return;
      }
      state.downloadingWids = new Set(selected);
      renderTable();
      const res = await api().download_selected(selected);
      if (res && !res.ok) {
        state.downloadingWids.clear();
        renderTable();
        if (res.error_key) showToast(tr(res.error_key), "warn");
      }
    });

    $("btn-index").addEventListener("click", async () => {
      await persistPathsNow();
      if (!$("inp-srv").value.trim() || !$("inp-lib").value.trim()) {
        showToast(tr("need_paths"), "warn");
        return;
      }
      const res = await api().rebuild_index();
      if (res && !res.ok && res.error_key) showToast(tr(res.error_key), "warn");
    });

    $("btn-stop").addEventListener("click", () => api() && api().stop_task());

    $("btn-enable").addEventListener("click", async () => {
      await persistPathsNow();
      if (!$("inp-srv").value.trim() || !$("inp-lib").value.trim()) {
        showToast(tr("need_paths"), "warn");
        return;
      }
      const ok = await showConfirm(tr("confirm_enable"));
      if (ok) api().enable_cold_mode();
    });

    $("btn-disable").addEventListener("click", async () => {
      await persistPathsNow();
      if (!$("inp-srv").value.trim() || !$("inp-lib").value.trim()) {
        showToast(tr("need_paths"), "warn");
        return;
      }
      const ok = await showConfirm(tr("confirm_disable"));
      if (ok) api().disable_cold_mode();
    });

    $("btn-report").addEventListener("click", async () => {
      await persistPathsNow();
      if (!$("inp-lib").value.trim()) {
        showToast(tr("need_lib"), "warn");
        return;
      }
      const res = await api().get_sync_report();
      if (!res || !res.exists) {
        showToast(tr("no_report"), "warn");
        return;
      }
      $("report-content").textContent = res.content || "";
      openModal("modal-report");
    });

    $("btn-report-open-ext").addEventListener("click", () => api() && api().open_sync_report_external());

    // Quick Search from Manager Tab -> Opens Workshop Browser Tab directly
    const jumpToWorkshopSearch = () => {
      const q = $("inp-search").value.trim();
      $("ws-search-input").value = q;
      switchView("workshop");
      fetchWorkshopBrowse(1);
    };
    $("btn-search").addEventListener("click", jumpToWorkshopSearch);
    $("inp-search").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") jumpToWorkshopSearch();
    });

    // Workshop Browser Controls
    $("ws-btn-go").addEventListener("click", () => fetchWorkshopBrowse(1));
    $("ws-search-input").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") fetchWorkshopBrowse(1);
    });
    $("ws-search-input").addEventListener("input", () => {
      $("ws-clear-search").classList.toggle("hidden", !$("ws-search-input").value.trim());
    });
    $("ws-clear-search").addEventListener("click", () => {
      $("ws-search-input").value = "";
      $("ws-clear-search").classList.add("hidden");
      fetchWorkshopBrowse(1);
    });

    $("ws-btn-open-steam").addEventListener("click", () => {
      if (api()) api().open_external_url(state.wsBrowseUrl || "https://steamcommunity.com/app/550/workshop/");
    });

    $("ws-btn-batch-sub").addEventListener("click", () => {
      const wids = Array.from(state.wsSelectedWids);
      if (!wids.length) return;
      requestWorkshopSubscribe(wids, false);
      state.wsSelectedWids.clear();
      renderWorkshopGrid();
    });

    $("ws-btn-batch-add").addEventListener("click", async () => {
      const chosen = state.wsItems.filter((it) => state.wsSelectedWids.has(String(it.wid)));
      if (!chosen.length) return;
      await addWorkshopItemsToList(chosen);
      state.wsSelectedWids.clear();
      renderWorkshopGrid();
    });

    $("ws-opt-zh-tags").addEventListener("change", (ev) => {
      state.wsZhTags = ev.target.checked;
      renderTagSidebar();
      renderWorkshopGrid();
      if (state.wsDetail && $("modal-ws-detail").classList.contains("open")) {
        renderWorkshopDetailModal(state.wsDetail);
      }
    });

    $("ws-opt-id-mode").addEventListener("change", (ev) => {
      state.wsIdMode = ev.target.checked;
    });

    $("ws-opt-only-maps").addEventListener("change", (ev) => {
      if (ev.target.checked) state.wsSelectedTags.add("Campaigns");
      else state.wsSelectedTags.delete("Campaigns");
      renderTagSidebar();
      fetchWorkshopBrowse(1);
    });

    $("ws-btn-reset-filters").addEventListener("click", () => {
      state.wsSelectedTags.clear();
      state.wsIdMode = false;
      $("ws-search-input").value = "";
      $("ws-clear-search").classList.add("hidden");
      renderTagSidebar();
      fetchWorkshopBrowse(1);
    });

    document.querySelectorAll("[data-ws-sort]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.wsSort = btn.getAttribute("data-ws-sort");
        document.querySelectorAll("[data-ws-sort]").forEach((b) => {
          b.classList.toggle("active", b === btn);
        });
        updateWorkshopTotalBadge();
        fetchWorkshopBrowse(1);
      });
    });

    $("ws-days-select").addEventListener("change", (ev) => {
      state.wsDays = Number(ev.target.value);
      fetchWorkshopBrowse(1);
    });

    $("ws-prev-page").addEventListener("click", () => {
      if (state.wsPage > 1) fetchWorkshopBrowse(state.wsPage - 1);
    });
    $("ws-next-page").addEventListener("click", () => {
      if (state.wsPage < state.wsTotalPages) fetchWorkshopBrowse(state.wsPage + 1);
    });
    $("ws-page-input").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        const p = Math.max(1, Math.min(state.wsTotalPages, parseInt($("ws-page-input").value, 10) || 1));
        fetchWorkshopBrowse(p);
      }
    });

    // Workshop Detail Modal Actions
    $("ws-detail-wid-copy").addEventListener("click", () => {
      if (state.wsDetail) copyText(String(state.wsDetail.wid));
    });

    $("ws-detail-btn-steam").addEventListener("click", () => {
      if (state.wsDetail && api()) api().open_external_url(state.wsDetail.steam_url);
    });

    $("ws-detail-btn-sub").addEventListener("click", () => {
      if (!state.wsDetail) return;
      const wid = String(state.wsDetail.wid);
      const isSubbed = state.subscribedWids.has(wid);
      requestWorkshopSubscribe([wid], isSubbed);
    });

    $("ws-detail-btn-add").addEventListener("click", async () => {
      if (!state.wsDetail || !api()) return;
      const wid = String(state.wsDetail.wid);
      if (isWidInLocalList(wid) && state.manualWids.has(wid)) {
        await api().delete_manual_items([wid]);
        state.manualWids.delete(wid);
        state.items = state.items.filter((it) => !(String(it.wid) === wid && it.local_source === "手动添加"));
        state.checkedWids.delete(wid);
        renderTable();
        renderWorkshopGrid();
        updateDetailAddButton(state.wsDetail);
        showToast(tr("del_manual_ok", { n: 1 }), "ok");
      } else {
        await addWorkshopItemsToList([state.wsDetail]);
        updateDetailAddButton(state.wsDetail);
      }
    });

    $("ws-detail-btn-dl").addEventListener("click", async () => {
      if (!state.wsDetail || !api()) return;
      await persistPathsNow();
      if (!$("inp-lib").value.trim()) {
        showToast(tr("need_lib"), "warn");
        return;
      }
      const d = state.wsDetail;
      if (!isWidInLocalList(d.wid)) {
        await addWorkshopItemsToList([d]);
      }
      const res = await api().download_selected([String(d.wid)]);
      if (res && res.ok) {
        showToast(tr("ws_dl_started", { title: d.title || d.wid }), "ok");
        closeModal("modal-ws-detail");
        switchView("manager");
      } else if (res && res.error_key) {
        showToast(tr(res.error_key), "warn");
      }
    });

    $("ws-btn-sub-req").addEventListener("click", () => {
      if (!state.wsDetail || !state.wsDetail.required_items) return;
      const wids = state.wsDetail.required_items.map((x) => String(x.wid));
      requestWorkshopSubscribe(wids, false);
    });

    $("ws-btn-add-req").addEventListener("click", async () => {
      if (!state.wsDetail || !state.wsDetail.required_items) return;
      await addWorkshopItemsToList(state.wsDetail.required_items);
    });

    // Subscribe auth modal buttons
    $("btn-sub-qr-now").addEventListener("click", () => {
      closeModal("modal-sub-auth");
      openQrModalFlow();
    });

    $("btn-sub-open-client").addEventListener("click", () => {
      closeModal("modal-sub-auth");
      const req = state.pendingSubRequest;
      state.pendingSubRequest = null;
      if (req && req.wids && req.wids.length && api()) {
        api().open_steam_client_item(req.wids[0]);
      }
    });

    // Lightbox close
    $("lightbox-close").addEventListener("click", closeLightbox);
    $("modal-lightbox").addEventListener("click", (ev) => {
      if (ev.target === $("modal-lightbox")) closeLightbox();
    });

    // Subscription Table row click, header sort & bulk selection
    $("sub-tbody").addEventListener("click", (ev) => {
      const row = ev.target.closest("tr[data-wid]");
      if (!row) return;
      const wid = row.dataset.wid;
      if (state.checkedWids.has(wid)) state.checkedWids.delete(wid);
      else state.checkedWids.add(wid);
      renderTable();
    });

    document.querySelectorAll("thead th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => sortByColumn(th.getAttribute("data-sort")));
    });

    // Subscription Table Inline Filter Bar
    $("inp-sub-filter").addEventListener("input", (ev) => {
      state.subFilterQuery = ev.target.value;
      renderTable();
    });
    $("btn-clear-sub-filter").addEventListener("click", () => {
      state.subFilterQuery = "";
      $("inp-sub-filter").value = "";
      renderTable();
    });
    $("sel-filter-status").addEventListener("change", (ev) => {
      state.subFilterStatus = ev.target.value;
      renderTable();
    });
    $("sel-filter-source").addEventListener("change", (ev) => {
      state.subFilterSource = ev.target.value;
      renderTable();
    });
    $("btn-reset-sub-filter").addEventListener("click", () => {
      state.subFilterQuery = "";
      state.subFilterStatus = "all";
      state.subFilterSource = "all";
      $("inp-sub-filter").value = "";
      $("sel-filter-status").value = "all";
      $("sel-filter-source").value = "all";
      renderTable();
    });

    $("btn-sel-all").addEventListener("click", () => {
      const visible = getFilteredSubItems();
      visible.forEach((it) => state.checkedWids.add(String(it.wid)));
      renderTable();
    });

    $("btn-sel-pending").addEventListener("click", () => {
      const visible = getFilteredSubItems();
      state.checkedWids = new Set(
        visible.filter((it) => it.status === "missing" || it.status === "update").map((it) => String(it.wid))
      );
      renderTable();
    });

    $("btn-sel-none").addEventListener("click", () => {
      if (hasActiveSubFilter()) {
        getFilteredSubItems().forEach((it) => state.checkedWids.delete(String(it.wid)));
      } else {
        state.checkedWids.clear();
      }
      renderTable();
    });

    $("btn-unsub-selected").addEventListener("click", async () => {
      const targets = state.items
        .map((it) => String(it.wid))
        .filter((wid) => state.checkedWids.has(wid));
      if (!targets.length) {
        showToast(tr("no_unsub_sel"), "warn");
        return;
      }
      const ok = await showConfirm(tr("confirm_unsub_sel", { n: targets.length }));
      if (!ok) return;
      requestWorkshopSubscribe(targets, true);
    });

    $("btn-del-manual").addEventListener("click", async () => {
      const targets = state.items
        .filter(
          (it) =>
            state.checkedWids.has(String(it.wid)) &&
            (Boolean(it.manual) || String(it.local_source || "").includes("手动"))
        )
        .map((it) => String(it.wid));
      if (!targets.length) {
        showToast(tr("no_manual_sel"), "warn");
        return;
      }
      const res = await api().delete_manual_items(targets);
      const tset = new Set(targets);
      targets.forEach((w) => state.manualWids.delete(w));
      state.items = state.items.filter((it) => !(tset.has(String(it.wid)) && it.local_source === "手动添加"));
      state.items.forEach((it) => {
        if (tset.has(String(it.wid))) it.manual = false;
      });
      targets.forEach((w) => state.checkedWids.delete(w));
      renderTable();
      if (state.wsItems.length) renderWorkshopGrid();
      const removed = res ? res.removed : targets.length;
      const msg = tr("del_manual_ok", { n: removed });
      appendLogs([`[完成] ${msg}`]);
      showToast(msg, "ok");
    });

    // Terminal controls
    $("btn-clear-log").addEventListener("click", () => {
      $("terminal-output").innerHTML = "";
    });
    $("btn-copy-log").addEventListener("click", () => copyText($("terminal-output").innerText || ""));
    $("btn-toggle-log").addEventListener("click", () => {
      state.logCollapsed = !state.logCollapsed;
      updateLogCollapseUI();
      if (api()) api().save_ui_prefs(state.theme, state.lang, state.logCollapsed);
    });

    // Modal closing
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close-modal")));
    });
    document.querySelectorAll(".modal-overlay").forEach((overlay) => {
      overlay.addEventListener("click", (ev) => {
        if (ev.target === overlay && overlay.id !== "modal-confirm") {
          closeModal(overlay.id);
        }
      });
    });

    $("btn-confirm-ok").addEventListener("click", () => resolveConfirm(true));
    $("btn-confirm-cancel").addEventListener("click", () => resolveConfirm(false));
    $("btn-confirm-x").addEventListener("click", () => resolveConfirm(false));

    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if ($("modal-lightbox").classList.contains("open")) {
          closeLightbox();
        } else if ($("modal-confirm").classList.contains("open")) {
          resolveConfirm(false);
        } else {
          const openIds = ["modal-qr", "modal-sub-auth", "modal-ws-detail", "modal-report"].filter(
            (id) => $(id) && $(id).classList.contains("open")
          );
          if (openIds.length) {
            openIds.sort((a, b) => (parseInt($(b).style.zIndex || "0", 10) - parseInt($(a).style.zIndex || "0", 10)));
            closeModal(openIds[0]);
          }
        }
      } else if ($("modal-ws-detail").classList.contains("open") && state.wsDetail) {
        if (ev.key === "ArrowLeft") {
          renderStageMedia(state.wsDetail, state.wsMediaIdx - 1, false);
          highlightActiveThumb();
        } else if (ev.key === "ArrowRight") {
          renderStageMedia(state.wsDetail, state.wsMediaIdx + 1, false);
          highlightActiveThumb();
        }
      }
    });
  }

  function updateMaxIcon(isMax) {
    state.isMaximized = isMax;
    const svg = $("icon-max");
    if (!svg) return;
    if (isMax) {
      svg.innerHTML = '<rect x="1.8" y="3.4" width="6.8" height="6.8" rx="1"></rect><path d="M3.6 3.4V2.2a1 1 0 0 1 1-1h5.2a1 1 0 0 1 1 1v5.2a1 1 0 0 1-1 1H8.6"></path>';
    } else {
      svg.innerHTML = '<rect x="2" y="2" width="8" height="8" rx="1.2"></rect>';
    }
  }

  // =========================================================================
  // Bootstrap on pywebviewready
  // =========================================================================

  async function initApp() {
    if (!api()) return;
    const data = await api().get_initial_state();
    if (!data) return;
    state.coldMode = Boolean(data.cold_mode);
    state.running = Boolean(data.running);
    state.accounts = Array.isArray(data.accounts) ? data.accounts : [];
    state.activeAccountId = String(data.active_account_id || "");
    state.logCollapsed = Boolean(data.ui_cfg && data.ui_cfg.log_collapsed);
    state.tagGroups = Array.isArray(data.tag_groups) ? data.tag_groups : [];
    state.manualWids = new Set((data.manual_wids || []).map(String));
    state.subscribedWids = new Set((data.subscribed_wids || []).map(String));

    state.tagZhLookup = {};
    for (const grp of state.tagGroups) {
      for (const t of grp.tags || []) {
        state.tagZhLookup[t.id] = t.zh;
      }
    }

    syncPathInputs(data.cfg || {});
    applyTheme((data.ui_cfg && data.ui_cfg.theme) || "light", false);
    applyLang((data.ui_cfg && data.ui_cfg.lang) || "zh", false);
    updateMaxIcon(Boolean(data.is_maximized));
    renderTagSidebar();
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    if (window.pywebview && window.pywebview.api) {
      initApp();
    } else {
      window.addEventListener("pywebviewready", initApp, { once: true });
    }
  });
})();
