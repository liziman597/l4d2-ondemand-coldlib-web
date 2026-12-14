/* L4D2 冷库 Web 控制台 — 操作日志模块（仅管理员可见）
 * 记录收纳/删除/翻译同步等审计事件，持久化在后端 web_operations.log。
 */
(function () {
  "use strict";
  const L4D2 = window.L4D2;
  const state = L4D2.state;
  const MAX_LINES = 300;

  const refs = { root: null, box: null };

  L4D2.renderOpLog = function () {
    if (!refs.box) return;
    if (!state.opLogLines.length) {
      refs.box.textContent = "暂无收纳或删除操作日志记录。";
      return;
    }
    refs.box.textContent = state.opLogLines.join("\n");
    refs.box.scrollTop = refs.box.scrollHeight;
  };

  L4D2.mountOpLog = function (root) {
    if (!root) return;
    refs.root = root;
    root.innerHTML = `
      <section class="op-log-card">
        <div class="op-log-header">
          <span>收纳与删除操作日志（持久化记录于 web_operations.log）</span>
          <div style="display:flex;gap:6px;">
            <button type="button" class="btn btn-sm btn-neutral" id="btn-oplog-refresh">刷新日志</button>
            <button type="button" class="btn btn-sm btn-ghost" id="btn-oplog-clear">清空日志</button>
          </div>
        </div>
        <div class="op-log-box" id="cold-op-log-box">加载中...</div>
      </section>
    `;
    refs.box = root.querySelector("#cold-op-log-box");

    root.querySelector("#btn-oplog-refresh").addEventListener("click", async () => {
      const res = await L4D2.rpc("get_op_logs");
      if (res && Array.isArray(res.lines)) {
        state.opLogLines = res.lines;
        L4D2.renderOpLog();
      }
    });

    root.querySelector("#btn-oplog-clear").addEventListener("click", async () => {
      if (!confirm("确定要清空网页操作日志吗？（web_operations.log 会被清空，不可恢复）")) return;
      const res = await L4D2.rpc("clear_op_logs");
      if (res) {
        state.opLogLines = [];
        L4D2.renderOpLog();
      }
    });

    L4D2.renderOpLog();
  };

  L4D2.hooks.event.push((name, payload) => {
    if (name === "op_log" && payload && payload.line) {
      state.opLogLines.push(payload.line);
      if (state.opLogLines.length > MAX_LINES) state.opLogLines = state.opLogLines.slice(-MAX_LINES);
      L4D2.renderOpLog();
    }
  });
})();
