/* BUG 反馈页：提交与「我的反馈」列表 */
(() => {
  "use strict";

  const form = document.getElementById("bugForm");
  if (!form) return;

  const STATUS_LABEL = {
    pending: "待处理", in_progress: "处理中", fixed: "已修复",
    wontfix: "无法复现", closed: "已关闭",
  };
  const CATEGORY_LABEL = {
    quest: "任务", dungeon: "副本 / 团本", class: "职业 / 技能", item: "物品 / 装备",
    npc: "NPC / 怪物", store: "商城 / 点数", client: "客户端 / 界面", other: "其他",
  };

  const message = document.getElementById("message");

  function notify(text, ok = false) {
    if (!message) return;
    message.textContent = text;
    message.hidden = !text;
    message.classList.toggle("ok", ok);
  }

  function cell(text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    return td;
  }

  function render(rows) {
    const table = document.getElementById("bugTable");
    const empty = document.getElementById("bugEmpty");
    const body = table.querySelector("tbody");
    body.textContent = "";
    rows.forEach((row) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(String(row.id), "num"));
      tr.appendChild(cell(row.created_at));
      tr.appendChild(cell(CATEGORY_LABEL[row.category] || row.category));
      tr.appendChild(cell(row.title));
      const status = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `portal-badge ${row.status}`;
      badge.textContent = STATUS_LABEL[row.status] || row.status;
      status.appendChild(badge);
      tr.appendChild(status);
      tr.appendChild(cell(row.admin_note || "—"));
      body.appendChild(tr);
    });
    table.hidden = rows.length === 0;
    empty.hidden = rows.length !== 0;
  }

  async function loadMine() {
    try {
      const response = await fetch("/api/bugs", { credentials: "same-origin", cache: "no-store" });
      if (response.status === 401) {
        window.location.href = "/login";
        return;
      }
      const data = await response.json();
      if (response.ok) render(data.bugs || []);
    } catch (error) {
      /* 忽略 */
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.getElementById("submit");
    const category = document.getElementById("category").value;
    const title = document.getElementById("title").value.trim();
    const detail = document.getElementById("detail").value.trim();
    const character = document.getElementById("character").value.trim();
    const contact = document.getElementById("contact").value.trim();
    if (title.length < 4) {
      notify("标题至少 4 个字。");
      return;
    }
    if (detail.length < 10) {
      notify("详细描述至少 10 个字，请写清复现步骤。");
      return;
    }
    button.disabled = true;
    notify("");
    try {
      const response = await fetch("/api/bugs", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category, title, detail, character, contact }),
      });
      let data = {};
      try {
        data = await response.json();
      } catch (error) {
        data = {};
      }
      if (response.status === 201) {
        notify(`反馈已提交（编号 #${data.id}），管理员会跟进处理。`, true);
        form.reset();
        loadMine();
      } else {
        notify(data.message || "提交失败，请稍后再试。");
      }
    } catch (error) {
      notify("网络错误，请稍后再试。");
    } finally {
      button.disabled = false;
    }
  });

  loadMine();
})();
