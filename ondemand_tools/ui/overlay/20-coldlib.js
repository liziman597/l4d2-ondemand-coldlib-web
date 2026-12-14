/* L4D2 冷库 Web 控制台 — 冷库战役管理模块（方案 A：紧凑主行 + 分卷抽屉 + 章节换图）
 * 一个模块 = 一个功能：检索/双触发排序/展开分卷/改名/删卷/删整张/远程换图/收纳/设置。
 * 通过 L4D2.mountColdLibrary(root, {readonly}) 挂载，管理页与游客页共用同一份代码。
 */
(function () {
  "use strict";
  const L4D2 = window.L4D2;
  const state = L4D2.state;
  const esc = L4D2.esc;

  if (!state.expandedKeys) state.expandedKeys = new Set();

  const refs = {
    root: null,
    readonly: false,
    tbody: null,
    summary: null,
    search: null,
    strip: null,
    stripText: null,
    stripTimer: null,
  };

  /* ---------- 任务状态条 ---------- */
  let stripBase = "";
  let stripElapsedTimer = null;
  let stripStartedAt = 0;

  function paintStrip() {
    if (!refs.stripText) return;
    const secs = stripStartedAt ? Math.floor((Date.now() - stripStartedAt) / 1000) : 0;
    refs.stripText.textContent = stripBase + (stripStartedAt ? `（已 ${secs} 秒）` : "");
  }

  function setTaskStatus(st, text, autoHideMs) {
    if (!refs.strip || !refs.stripText) return;
    refs.strip.dataset.state = st;
    clearTimeout(refs.stripTimer);
    clearInterval(stripElapsedTimer);
    stripElapsedTimer = null;
    stripBase = text || "";
    stripStartedAt = st === "running" ? Date.now() : 0;
    if (st === "running") stripElapsedTimer = setInterval(paintStrip, 1000);
    paintStrip();
    refs.strip.classList.toggle("visible", st !== "idle");
    if (autoHideMs) {
      refs.stripTimer = setTimeout(() => setTaskStatus("idle", ""), autoHideMs);
    }
  }

  L4D2.setTaskStatus = setTaskStatus;

  function stripHtml() {
    return `<div class="cold-task-strip" id="cold-task-strip" data-state="idle">
        <span class="strip-dot"></span>
        <span id="cold-task-text"></span>
      </div>`;
  }

  /* ---------- VPK 文件名合法性预检 ---------- */
  const INVALID_VPK_RE = /[<>:"/\\|?*';&$`!()\[\]{}~#%^]/;
  const FORBIDDEN_EXTS = [".zip", ".tgz", ".gz", ".tar", ".rar", ".7z", ".txt", ".cfg", ".smx", ".sp", ".bsp", ".exe"];

  function validateVpkStemClient(raw) {
    let name = String(raw || "").trim();
    if (!name) return { ok: false, error: "文件名不能为空" };
    if (name.toLowerCase().endsWith(".vpk")) {
      name = name.slice(0, -4).trim();
    }
    if (!name) return { ok: false, error: "文件名不能为空" };
    const low = name.toLowerCase();
    for (const ext of FORBIDDEN_EXTS) {
      if (low.endsWith(ext)) {
        return { ok: false, error: `不允许更改文件格式为 ${ext}，扩展名固定为 .vpk` };
      }
    }
    if (name.includes(".")) {
      return { ok: false, error: "在 .vpk 前不能出现点号 '.'（例如 v1.3 请写为 v1_3）" };
    }
    if (/[\x00-\x1f\x7f]/.test(name)) {
      return { ok: false, error: "文件名不能包含不可见控制字符" };
    }
    if (INVALID_VPK_RE.test(name)) {
      return { ok: false, error: "文件名包含非法字符（禁止 / \\ : * ? \" < > | ' ; & $ ` ! ( ) [ ] { } ~ # % ^）" };
    }
    if (name.startsWith("-")) {
      return { ok: false, error: "文件名不能以连字符 '-' 开头" };
    }
    if (name.length > 80) {
      return { ok: false, error: "文件名过长（请控制在 80 个字符以内）" };
    }
    return { ok: true, stem: name };
  }

  /* ---------- 换图章节选择弹窗 ---------- */
  let switchTargetCamp = null;

  function openSwitchMapModal(camp) {
    if (!camp) return;
    const chapters = Array.isArray(camp.chapters) ? camp.chapters : [];
    if (!chapters.length) {
      alert(`战役「${camp.display || camp.key}」未解析到可用章节列表，请先点「重建索引」。`);
      return;
    }
    switchTargetCamp = camp;
    let modal = document.getElementById("map-switch-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "map-switch-modal";
      modal.className = "web-dir-modal";
      modal.innerHTML = `
        <div class="web-dir-card" style="width:min(460px,92vw);">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="font-size:15px;">切换服务器地图（changelevel）</strong>
            <button type="button" class="btn btn-sm btn-ghost" id="msw-close">关闭</button>
          </div>
          <div style="font-size:13px;">
            目标战役：<strong id="msw-camp-name"></strong>
            <span class="mono" style="font-size:11.5px;color:var(--text-muted);" id="msw-camp-key"></span>
          </div>
          <div style="display:flex;flex-direction:column;gap:6px;">
            <label for="msw-chapter-sel" style="font-size:12.5px;font-weight:600;color:var(--text-secondary);">选择要切换的章节（默认第 1 章）：</label>
            <select id="msw-chapter-sel" class="msw-select"></select>
          </div>
          <div class="msw-hint">
            系统将先挂载该冷库战役目录，随后向目标服务器发送 <span class="mono">changelevel</span> 指令，已在服玩家会自动跟随过图，不会掉线。
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:4px;">
            <button type="button" class="btn btn-sm btn-neutral" id="msw-cancel">取消</button>
            <button type="button" class="btn btn-sm btn-primary" id="msw-confirm">确认换图</button>
          </div>
        </div>
      `;
      document.body.appendChild(modal);
      const closeModal = () => modal.classList.remove("open");
      modal.querySelector("#msw-close").addEventListener("click", closeModal);
      modal.querySelector("#msw-cancel").addEventListener("click", closeModal);
      modal.addEventListener("click", (e) => {
        if (e.target === modal) closeModal();
      });

      modal.querySelector("#msw-confirm").addEventListener("click", async () => {
        if (!switchTargetCamp) return;
        const sel = modal.querySelector("#msw-chapter-sel");
        const mapName = sel ? sel.value : "";
        if (!mapName) return;
        const confirmBtn = modal.querySelector("#msw-confirm");
        confirmBtn.disabled = true;
        confirmBtn.textContent = "换图中...";
        setTaskStatus("running", `正在挂载并切换到 ${switchTargetCamp.display || switchTargetCamp.key} (${mapName})…`);
        const res = await L4D2.rpc("switch_cold_map", switchTargetCamp.key, mapName);
        confirmBtn.disabled = false;
        confirmBtn.textContent = "确认换图";
        if (res && res.ok) {
          closeModal();
          if (res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
            state.campaigns = res.campaigns_data.campaigns;
            L4D2.renderColdLibrary();
          }
          const msg = `已向服务器发送换图指令：${res.campaign_display} · 第 ${res.chapter} 章 (${res.map})`;
          L4D2.toast(msg);
          setTaskStatus("done", msg, 10000);
        } else {
          setTaskStatus("error", (res && res.error) || "换图失败", 12000);
        }
      });
    }

    modal.querySelector("#msw-camp-name").textContent = camp.display || camp.key;
    modal.querySelector("#msw-camp-key").textContent = `(${camp.key})`;
    const sel = modal.querySelector("#msw-chapter-sel");
    sel.innerHTML = chapters
      .map((ch, idx) => {
        const num = idx + 1;
        const label = ch.display ? `第 ${num} 章：${ch.display} (${ch.map})` : `第 ${num} 章：${ch.map}`;
        return `<option value="${esc(ch.map)}" ${idx === 0 ? "selected" : ""}>${esc(label)}</option>`;
      })
      .join("");
    modal.classList.add("open");
  }

  const SORT_DEFAULT_DIR = { display: "asc", source: "asc", chapters: "desc", vpks: "desc", size: "desc", mtime: "desc" };

  function filteredCampaigns() {
    const q = String(state.filterText || "").trim().toLowerCase();
    return (state.campaigns || []).filter((c) => {
      const vpks = Array.isArray(c.vpks) ? c.vpks : [];
      if (state.onlyMulti && vpks.length < 2) return false;
      if (!q) return true;
      if (String(c.display || "").toLowerCase().includes(q)) return true;
      if (String(c.key || "").toLowerCase().includes(q)) return true;
      if (String(c.first_map || "").toLowerCase().includes(q)) return true;
      if (vpks.some((v) => String((v && v.name) || v || "").toLowerCase().includes(q))) return true;
      if ((c.chapters || []).some((ch) => String((ch && ch.map) || "").toLowerCase().includes(q) || String((ch && ch.display) || "").toLowerCase().includes(q))) {
        return true;
      }
      return false;
    });
  }

  function sortCampaigns(list) {
    const mult = state.sortDir === "asc" ? 1 : -1;
    const field = state.sortField;
    return list.slice().sort((a, b) => {
      let cmp = 0;
      if (field === "display") {
        cmp = String(a.display || a.key).localeCompare(String(b.display || b.key), "zh-CN", { numeric: true, sensitivity: "base" });
      } else if (field === "chapters") {
        cmp = Number(a.chapter_count || 0) - Number(b.chapter_count || 0);
      } else if (field === "vpks") {
        cmp = (a.vpks || []).length - (b.vpks || []).length;
      } else if (field === "size") {
        cmp = Number(a.size_bytes || 0) - Number(b.size_bytes || 0);
      } else if (field === "mtime") {
        cmp = Number(a.max_mtime || 0) - Number(b.max_mtime || 0);
      } else if (field === "source") {
        cmp = String(a.source || "").localeCompare(String(b.source || ""), "zh-CN");
      }
      if (cmp === 0) cmp = String(a.key || "").localeCompare(String(b.key || ""), "en");
      return cmp * mult;
    });
  }

  function updateSortHeaders() {
    if (!refs.root) return;
    refs.root.querySelectorAll("[data-sort]").forEach((el) => {
      const field = el.getAttribute("data-sort");
      const arrow = el.querySelector(".sort-arrow");
      if (!arrow) return;
      if (field === state.sortField) {
        arrow.textContent = state.sortDir === "asc" ? "▲" : "▼";
        arrow.style.opacity = "1";
        el.style.color = "var(--text-primary)";
      } else {
        arrow.textContent = "⇅";
        arrow.style.opacity = "0.45";
        el.style.color = "";
      }
    });
  }

  function vpkDrawerHtml(camp) {
    const vpks = Array.isArray(camp.vpks) ? camp.vpks : [];
    if (!vpks.length) return `<div class="vpk-drawer-box"><span class="cold-toolbar-note">暂无 VPK 文件</span></div>`;
    const rows = vpks
      .map((v) => {
        const rawName = String(v.name || v);
        const name = esc(rawName);
        const meta = [L4D2.fmtMB(v.size_bytes), v.mtime_str].filter(Boolean).join(" · ");
        const actions = refs.readonly
          ? ""
          : `<div class="vpk-item-actions">
               <button type="button" class="btn-edit-inline" data-ren-vpk-key="${esc(camp.key)}" data-ren-vpk-name="${name}" ${
                 camp.is_mounted ? "disabled title='正在运行中'" : "title='修改 VPK 文件名（扩展名锁定为 .vpk）'"
               }>改名</button>
               <button type="button" class="btn-del-part" data-part-key="${esc(camp.key)}" data-part-vpk="${name}" ${
                 camp.is_mounted ? "disabled title='正在运行中'" : "title='仅删除此分卷文件'"
               }>删除分卷</button>
             </div>`;
        return `<div class="vpk-item-row">
            <div class="vpk-item-main">
              <span class="vpk-item-name">${name}</span>
              ${meta ? `<span class="vpk-item-meta">[${esc(meta)}]</span>` : ""}
            </div>
            ${actions}
          </div>`;
      })
      .join("");
    return `<div class="vpk-drawer-box">${rows}</div>`;
  }

  L4D2.renderColdLibrary = function () {
    if (!refs.root || !refs.tbody) return;
    updateSortHeaders();
    const filtered = sortCampaigns(filteredCampaigns());
    const q = String(state.filterText || "").trim().toLowerCase();

    if (refs.summary) {
      const totalBytes = filtered.reduce((acc, x) => acc + Number(x.size_bytes || 0), 0);
      const multi = (state.campaigns || []).filter((x) => (x.vpks || []).length >= 2).length;
      refs.summary.textContent = `显示 ${filtered.length} / ${(state.campaigns || []).length} 张战役（多卷 ${multi} 张） · 占用 ${L4D2.fmtGB(totalBytes)}`;
    }

    const colCount = refs.readonly ? 5 : 7;
    if (!filtered.length) {
      refs.tbody.innerHTML = `<tr><td colspan="${colCount}" class="cold-empty-row">未找到匹配的冷库战役</td></tr>`;
      return;
    }

    const campByKey = {};
    filtered.forEach((c) => {
      campByKey[c.key] = c;
    });

    refs.tbody.innerHTML = filtered
      .map((c) => {
        const checked = state.checked.has(c.key) ? "checked" : "";
        const missionKey = c.mission || c.key;
        const vpks = Array.isArray(c.vpks) ? c.vpks : [];
        const vpkMatchesSearch = q && vpks.some((v) => String((v && v.name) || v || "").toLowerCase().includes(q));
        const isExpanded = state.expandedKeys.has(c.key) || Boolean(vpkMatchesSearch);

        const status = c.is_mounted
          ? `<span class="stat-chip warn" style="white-space:nowrap;">当前挂载中</span>`
          : `<span class="stat-chip" style="white-space:nowrap;">${esc(c.source || "冷库")}</span>`;
        const chapterCell = `<div>${Number(c.chapter_count || 0)} 关</div>
            <div style="color:var(--text-muted);">首关: ${esc(c.first_map || "-")}</div>`;
        const checkCell = refs.readonly
          ? ""
          : `<td style="width:32px;text-align:center;">
               <input type="checkbox" class="cold-row-chk" data-key="${esc(c.key)}" ${checked} ${c.is_mounted ? "disabled" : ""} />
             </td>`;
        const renameCampBtn = refs.readonly
          ? ""
          : `<button type="button" class="btn-edit-inline" data-ren-camp-mission="${esc(missionKey)}" data-ren-camp-cur="${esc(c.display || c.key)}" title="修改战役名称并同步到 chi/missions.phrases.txt">改名</button>`;
        const vpkToggleBtn = `<button type="button" class="btn-vpk-toggle ${isExpanded ? "active" : ""}" data-toggle-vpk="${esc(c.key)}" title="点击展开/收起分卷明细（可改名或单独删除分卷）">${vpks.length} 个VPK ${isExpanded ? "▴" : "▾"}</button>`;
        const sizeTimeCell = `
          <div class="mono" style="font-weight:600;white-space:nowrap;">${L4D2.fmtMB(c.size_bytes)}</div>
          <div class="mono" style="font-size:11.5px;color:var(--text-muted);white-space:nowrap;">${esc(c.max_mtime_str || "-")}</div>
        `;
        const opCell = refs.readonly
          ? ""
          : `<td style="white-space:nowrap;">
              <div class="camp-row-actions">
                <button type="button" class="btn btn-sm btn-primary" data-switch-key="${esc(c.key)}" title="选择章节并发送 changelevel 换图（不踢玩家）">换图</button>
                ${
                  c.is_mounted
                    ? `<button type="button" class="btn btn-sm btn-ghost" disabled title="正在运行中，请先切回官方图">运行中</button>`
                    : `<button type="button" class="btn btn-sm btn-danger-soft" data-del-key="${esc(c.key)}" data-del-name="${esc(c.display)}">删整张</button>`
                }
              </div>
            </td>`;

        const mainRow = `<tr class="camp-main-row ${isExpanded ? "expanded" : ""}">
          ${checkCell}
          <td>
            <div class="camp-title-row">
              <span style="font-weight:600;color:var(--text-primary);">${esc(c.display || c.key)}</span>
              ${renameCampBtn}
            </div>
            <div class="mono" style="font-size:11.5px;color:var(--text-muted);">目录Key: ${esc(c.key)}${c.mission && c.mission !== c.key ? ` · Mission: ${esc(c.mission)}` : ""}</div>
          </td>
          <td class="mono" style="font-size:12px;white-space:nowrap;">${chapterCell}</td>
          <td>${vpkToggleBtn}</td>
          <td>${sizeTimeCell}</td>
          <td>${status}</td>
          ${opCell}
        </tr>`;

        const drawerRow = isExpanded
          ? `<tr class="vpk-drawer-row"><td colspan="${colCount}">${vpkDrawerHtml(c)}</td></tr>`
          : "";

        return mainRow + drawerRow;
      })
      .join("");

    /* 展开/收起分卷抽屉 */
    refs.tbody.querySelectorAll("[data-toggle-vpk]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-toggle-vpk");
        if (state.expandedKeys.has(key)) state.expandedKeys.delete(key);
        else state.expandedKeys.add(key);
        L4D2.renderColdLibrary();
      });
    });

    refs.tbody.querySelectorAll(".cold-row-chk").forEach((chk) => {
      chk.addEventListener("change", () => {
        const key = chk.getAttribute("data-key");
        if (chk.checked) state.checked.add(key);
        else state.checked.delete(key);
      });
    });

    if (!refs.readonly) {
      /* 换图按钮 */
      refs.tbody.querySelectorAll("[data-switch-key]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const key = btn.getAttribute("data-switch-key");
          openSwitchMapModal(campByKey[key]);
        });
      });

      /* 修改战役名称（同步 chi/missions.phrases.txt） */
      refs.tbody.querySelectorAll("[data-ren-camp-mission]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const missionKey = btn.getAttribute("data-ren-camp-mission");
          const curName = btn.getAttribute("data-ren-camp-cur") || "";
          const nextName = prompt(
            `请输入新的战役名称（将同步写入 translations/chi/missions.phrases.txt，键名：${missionKey}）：`,
            curName
          );
          if (nextName === null) return;
          const trimmed = nextName.trim();
          if (!trimmed) {
            alert("战役名称不能为空！");
            return;
          }
          if (trimmed === curName) return;
          btn.disabled = true;
          const res = await L4D2.rpc("rename_cold_campaign", missionKey, trimmed);
          btn.disabled = false;
          if (res && res.ok) {
            if (res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
              state.campaigns = res.campaigns_data.campaigns;
              L4D2.renderColdLibrary();
            }
            L4D2.toast(`战役名已修改为「${res.new_display}」并同步至 chi/missions.phrases.txt`);
          }
        });
      });

      /* 修改 VPK 文件名（锁定 .vpk 扩展名，校验非法字符与点号） */
      refs.tbody.querySelectorAll("[data-ren-vpk-name]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const key = btn.getAttribute("data-ren-vpk-key");
          const oldVpk = btn.getAttribute("data-ren-vpk-name") || "";
          const oldStem = oldVpk.toLowerCase().endsWith(".vpk") ? oldVpk.slice(0, -4) : oldVpk;
          const input = prompt(
            `请输入新的 VPK 主文件名（扩展名固定为 .vpk，不可更改格式，且 .vpk 前不能包含点号 '.' 或非法字符）：\n当前文件：${oldVpk}`,
            oldStem
          );
          if (input === null) return;
          const check = validateVpkStemClient(input);
          if (!check.ok) {
            alert(check.error);
            return;
          }
          if (`${check.stem}.vpk` === oldVpk) return;
          btn.disabled = true;
          const res = await L4D2.rpc("rename_cold_vpk", key, oldVpk, check.stem);
          btn.disabled = false;
          if (res && res.ok) {
            if (res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
              state.campaigns = res.campaigns_data.campaigns;
              L4D2.renderColdLibrary();
            }
            L4D2.toast(`VPK 已重命名为 ${res.new_vpk}`);
          }
        });
      });

      refs.tbody.querySelectorAll("[data-part-vpk]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const key = btn.getAttribute("data-part-key");
          const vpk = btn.getAttribute("data-part-vpk");
          if (!confirm(`确定仅删除分卷「${vpk}」吗？（同战役下其他分卷保留，并自动重建索引）`)) return;
          btn.disabled = true;
          btn.textContent = "删除中...";
          const res = await L4D2.rpc("delete_cold_vpks", [{ key, vpk }]);
          if (res && res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
            state.campaigns = res.campaigns_data.campaigns;
            L4D2.renderColdLibrary();
          } else {
            btn.disabled = false;
            btn.textContent = "删除分卷";
          }
        });
      });

      refs.tbody.querySelectorAll("[data-del-key]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const key = btn.getAttribute("data-del-key");
          const name = btn.getAttribute("data-del-name");
          if (!confirm(`确定彻底删除冷库战役「${name}」(${key}) 及其所有分卷 .vpk 吗？此操作不可恢复。`)) return;
          btn.disabled = true;
          btn.textContent = "删除中...";
          const res = await L4D2.rpc("delete_cold_campaigns", [key]);
          if (res && res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
            state.campaigns = res.campaigns_data.campaigns;
            state.checked.delete(key);
            state.expandedKeys.delete(key);
            L4D2.renderColdLibrary();
          } else {
            btn.disabled = false;
            btn.textContent = "删整张";
          }
        });
      });
    }
  };

  L4D2.refreshColdLibrary = async function (silent) {
    const started = Date.now();
    const res = await L4D2.rpc("list_cold_campaigns");
    if (res && Array.isArray(res.campaigns)) {
      state.campaigns = res.campaigns;
      if (res.mounted_key && state.disk) {
        state.disk.mounted_key = res.mounted_key;
        state.disk.mounted_display = res.mounted_display || "";
      }
      L4D2.renderColdLibrary();
      if (!silent) {
        const cost = Date.now() - started;
        const ts = new Date().toLocaleTimeString("zh-CN", { hour12: false });
        L4D2.toast(`已刷新：${res.campaigns.length} 张战役 · 用时 ${cost}ms · ${ts}`);
        setTaskStatus("done", `列表已刷新（${res.campaigns.length} 张战役）`, 5000);
      }
    } else if (!silent) {
      L4D2.toast("刷新冷库列表失败（后端无响应或接口报错，看日志）");
      setTaskStatus("error", "刷新失败", 8000);
    }
    return res;
  };

  function toolbarHtml(readonly) {
    if (readonly) {
      return `<div class="table-toolbar">
          <div class="table-title-group">
            <h2 class="section-title">冷库已入库三方战役</h2>
            <span class="stat-chip" id="cold-stat-summary">加载中...</span>
          </div>
          <div class="btn-group">
            <span class="cold-toolbar-note">游客只读模式</span>
            <button type="button" class="btn btn-sm btn-neutral" id="btn-cold-refresh">刷新列表</button>
          </div>
        </div>`;
    }
    return `<div class="table-toolbar">
        <div class="table-title-group">
          <h2 class="section-title">冷库已入库三方战役（点击表头升降序排序）</h2>
          <span class="stat-chip" id="cold-stat-summary">加载中...</span>
        </div>
        <div class="btn-group">
          <label style="display:inline-flex;align-items:center;gap:5px;font-size:12.5px;cursor:pointer;user-select:none;"
                 title="开启后：addons/ 内的文件连续静止设定秒数、且没有任何进程占用、并通过 VPK 结构校验，才会自动收纳建库">
            <input type="checkbox" id="chk-auto-ingest" checked />
            <span>自动收纳 addons/</span>
          </label>
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:12.5px;user-select:none;" title="静默窗口：文件大小连续多少秒不变才认为上传结束">
            <span>静默</span>
            <input id="inp-settle-seconds" class="disk-guard-input" type="number" min="10" max="600" step="5" value="60" />
            <span>秒</span>
            <button type="button" class="btn btn-sm btn-ghost" id="btn-save-settle">保存</button>
          </label>
          <button type="button" class="btn btn-sm btn-primary" id="btn-cold-ingest2">立即收纳 addons/ 新图</button>
          <button type="button" class="btn btn-sm btn-neutral" id="btn-cold-reload-trans" title="重新读取 chi/missions.phrases.txt 与 missions.phrases.txt，网页名称立即生效">重读翻译</button>
          <button type="button" class="btn btn-sm btn-neutral" id="btn-cold-rebuild" title="重新生成 ondemand_maps.cfg 并通知插件重载（游戏内菜单与网页都会用新名字）">重建索引</button>
          <button type="button" class="btn btn-sm btn-neutral" id="btn-cold-refresh">刷新列表</button>
          <button type="button" class="btn btn-sm btn-danger-soft" id="btn-cold-del-sel">彻底删除选中战役</button>
        </div>
      </div>`;
  }

  function tableHeadHtml(readonly) {
    const checkTh = readonly ? "" : `<th style="width:32px;text-align:center;"><input type="checkbox" id="chk-cold-all" /></th>`;
    const opTh = readonly ? "" : `<th>操作</th>`;
    return `<tr>
        ${checkTh}
        <th class="sortable" data-sort="display">战役名称 / 目录 Key<span class="sort-arrow">▲</span></th>
        <th class="sortable" data-sort="chapters">关卡<span class="sort-arrow">⇅</span></th>
        <th class="sortable" data-sort="vpks">VPK 分卷<span class="sort-arrow">⇅</span></th>
        <th>
          <span class="th-sort-btn" data-sort="size" title="点击按总占用体积升降序">体积<span class="sort-arrow">⇅</span></span>
          <span class="th-sort-sep">/</span>
          <span class="th-sort-btn" data-sort="mtime" title="点击按修改时间升降序">修改时间<span class="sort-arrow">⇅</span></span>
        </th>
        <th class="sortable" data-sort="source">来源 / 状态<span class="sort-arrow">⇅</span></th>
        ${opTh}
      </tr>`;
  }

  L4D2.mountColdLibrary = function (root, opts) {
    if (!root) return;
    const options = opts || {};
    refs.root = root;
    refs.readonly = Boolean(options.readonly) || L4D2.isGuest();

    root.innerHTML = `
      <section class="card card-table" style="flex:1;display:flex;flex-direction:column;min-height:0;">
        ${toolbarHtml(refs.readonly)}
        ${refs.readonly ? "" : stripHtml()}
        <div class="table-filterbar">
          <div class="filter-left" style="display:flex;align-items:center;gap:14px;flex-wrap:wrap;">
            <div class="filter-search-wrap" style="min-width:280px;">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                   style="color:var(--text-muted);flex-shrink:0;">
                <circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line>
              </svg>
              <input id="inp-cold-search" class="filter-input" type="text"
                     placeholder="搜索战役名 / 目录Key / 关卡名 / VPK文件名..." />
            </div>
            <label style="display:inline-flex;align-items:center;gap:6px;font-size:12.5px;cursor:pointer;user-select:none;">
              <input type="checkbox" id="chk-cold-multi-only" />
              <span>仅看多卷/疑似重复包 (VPK ≥ 2)</span>
            </label>
          </div>
        </div>
        <div class="table-scroll" style="flex:1;overflow-y:auto;">
          <table class="cold-table">
            <thead>${tableHeadHtml(refs.readonly)}</thead>
            <tbody id="cold-tbody"></tbody>
          </table>
        </div>
      </section>
    `;

    refs.tbody = root.querySelector("#cold-tbody");
    refs.summary = root.querySelector("#cold-stat-summary");
    refs.search = root.querySelector("#inp-cold-search");
    refs.strip = root.querySelector("#cold-task-strip");
    refs.stripText = root.querySelector("#cold-task-text");

    root.querySelectorAll("[data-sort]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        const field = el.getAttribute("data-sort");
        if (state.sortField === field) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortField = field;
          state.sortDir = SORT_DEFAULT_DIR[field] || "asc";
        }
        L4D2.renderColdLibrary();
      });
    });

    if (refs.search) {
      refs.search.addEventListener("input", (e) => {
        state.filterText = e.target.value || "";
        L4D2.renderColdLibrary();
      });
    }
    const multiOnly = root.querySelector("#chk-cold-multi-only");
    if (multiOnly) {
      multiOnly.addEventListener("change", (e) => {
        state.onlyMulti = Boolean(e.target.checked);
        L4D2.renderColdLibrary();
      });
    }

    const refreshBtn = root.querySelector("#btn-cold-refresh");
    if (refreshBtn) refreshBtn.addEventListener("click", () => L4D2.refreshColdLibrary(false));

    if (!refs.readonly) {
      const allChk = root.querySelector("#chk-cold-all");
      if (allChk) {
        allChk.addEventListener("change", (e) => {
          const checked = e.target.checked;
          root.querySelectorAll(".cold-row-chk:not(:disabled)").forEach((chk) => {
            chk.checked = checked;
            const key = chk.getAttribute("data-key");
            if (checked) state.checked.add(key);
            else state.checked.delete(key);
          });
        });
      }

      const ingestBtn = root.querySelector("#btn-cold-ingest2");
      if (ingestBtn) {
        ingestBtn.addEventListener("click", async () => {
          const res = await L4D2.rpc("ingest_addons_maps");
          if (res && res.ok === false) {
            L4D2.toast(res.error || "收纳启动失败");
            return;
          }
          L4D2.toast("已开始收纳：正在扫描 addons/，完成前不要重复点击");
          setTaskStatus("running", "收纳中：扫描 addons/ 并校验文件…");
        });
      }

      const reloadTransBtn = root.querySelector("#btn-cold-reload-trans");
      if (reloadTransBtn) {
        reloadTransBtn.addEventListener("click", async () => {
          reloadTransBtn.disabled = true;
          const res = await L4D2.rpc("reload_translations");
          reloadTransBtn.disabled = false;
          if (!res) return;
          if (res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
            state.campaigns = res.campaigns_data.campaigns;
            L4D2.renderColdLibrary();
          }
          const stats = res.stats || {};
          const changed = (res.changed || []).length;
          L4D2.toast(
            `已重读 ${stats.existing_count || 0} 个翻译文件（${stats.total_entries || 0} 条词条），${changed} 张战役名称更新。` +
              (changed ? "" : "如果名称还是旧的，请确认改的是 chi/missions.phrases.txt 或 missions.phrases.txt。")
          );
          setTaskStatus(changed ? "done" : "idle", changed ? `翻译已更新：${changed} 张战役改名` : "", 8000);
        });
      }

      const rebuildBtn = root.querySelector("#btn-cold-rebuild");
      if (rebuildBtn) {
        rebuildBtn.addEventListener("click", async () => {
          if (!confirm("重建索引会重新扫描全部 VPK 并重写 ondemand_maps.cfg，通常需要 5~30 秒，继续吗？")) return;
          const res = await L4D2.rpc("rebuild_index");
          if (res && res.ok === false) {
            L4D2.toast(res.error || "重建索引启动失败（可能有任务在运行）");
            return;
          }
          L4D2.toast("已开始重建索引，完成后列表会自动刷新");
          setTaskStatus("running", "正在重建索引（重新生成 cfg 并通知插件）…");
        });
      }

      const delSelBtn = root.querySelector("#btn-cold-del-sel");
      if (delSelBtn) {
        delSelBtn.addEventListener("click", async () => {
          const keys = Array.from(state.checked);
          if (!keys.length) {
            alert("请先勾选要删除的冷库战役！");
            return;
          }
          if (!confirm(`确定彻底删除选中的 ${keys.length} 个冷库战役及底层所有 .vpk 吗？此操作不可恢复。`)) return;
          const res = await L4D2.rpc("delete_cold_campaigns", keys);
          if (res && res.campaigns_data && Array.isArray(res.campaigns_data.campaigns)) {
            state.campaigns = res.campaigns_data.campaigns;
            state.checked.clear();
            L4D2.renderColdLibrary();
          }
        });
      }

      const autoChk = root.querySelector("#chk-auto-ingest");
      if (autoChk) {
        autoChk.addEventListener("change", async (e) => {
          await L4D2.rpc("set_auto_ingest", Boolean(e.target.checked));
        });
      }

      const settleInput = root.querySelector("#inp-settle-seconds");
      const settleSave = root.querySelector("#btn-save-settle");
      if (settleSave && settleInput) {
        settleSave.addEventListener("click", async () => {
          const res = await L4D2.rpc("set_ingest_settle_seconds", Number(settleInput.value || 60));
          if (res && res.ok) {
            settleInput.value = String(res.settle_seconds);
            L4D2.toast(`静默窗口已设为 ${res.settle_seconds} 秒`);
          }
        });
      }
    }
  };

  L4D2.syncColdLibraryControls = function (disk) {
    if (!disk || !refs.root) return;
    const autoChk = refs.root.querySelector("#chk-auto-ingest");
    if (autoChk && document.activeElement !== autoChk) {
      autoChk.checked = Boolean(disk.auto_ingest_addons);
    }
  };

  const STAGE_TEXT = {
    queued: "收纳中：已开始扫描 addons/…",
    scan: "收纳中：正在扫描 addons/…",
    moved: "已移动文件，准备重建索引",
    indexing: "正在重建索引（重新生成 cfg 并建立软链接）…",
    done: "收纳完成，列表已更新",
    error: "收纳出错，详见操作日志",
  };

  L4D2.hooks.event.push((name, payload) => {
    if (name === "cold_campaigns" && payload && Array.isArray(payload.campaigns)) {
      state.campaigns = payload.campaigns;
      L4D2.renderColdLibrary();
    }
    if (name === "disk_status") L4D2.syncColdLibraryControls(payload);

    if (name === "ingest_progress" && payload) {
      const stage = payload.stage || "";
      const text = payload.message || STAGE_TEXT[stage] || "处理中…";
      if (stage === "done") setTaskStatus("done", text, 10000);
      else if (stage === "error") setTaskStatus("error", text, 15000);
      else if (stage === "idle") setTaskStatus("idle", "");
      else setTaskStatus("running", text);
      return;
    }
    if (name === "task_state" && payload && payload.running) {
      setTaskStatus("running", "后台任务进行中…");
    }
    if (name === "task_done" && payload) {
      const ok = Number(payload.rc) === 0 && !payload.was_stopped;
      setTaskStatus(
        ok ? "done" : "error",
        ok ? "任务完成，列表已更新" : `任务失败（rc=${payload.rc}${payload.was_stopped ? "，已手动停止" : ""}）`,
        ok ? 8000 : 15000
      );
    }
  });

  L4D2.hooks.rpcResult.push((method, data) => {
    if (method === "get_initial_state" && data) {
      if (data.cold_campaigns && Array.isArray(data.cold_campaigns.campaigns)) {
        state.campaigns = data.cold_campaigns.campaigns;
      }
      if (data.cfg && data.cfg.ingest_settle_seconds && refs.root) {
        const inp = refs.root.querySelector("#inp-settle-seconds");
        if (inp && document.activeElement !== inp) inp.value = String(data.cfg.ingest_settle_seconds);
      }
      L4D2.renderColdLibrary();
    }
    if (method === "set_auto_ingest" && data && data.disk) L4D2.syncColdLibraryControls(data.disk);
  });
})();
