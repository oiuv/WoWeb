/* BUG 反馈后台：列表、状态更新与回复 */
(() => {
  "use strict";

  const list = document.getElementById("bugList");
  if (!list) return;
  const empty = document.getElementById("bugEmpty");
  const filter = document.getElementById("statusFilter");
  const message = document.getElementById("message");

  const STATUS_LABEL = {
    pending: "待处理", in_progress: "处理中", fixed: "已修复",
    wontfix: "无法复现", closed: "已关闭",
  };
  const CATEGORY_LABEL = {
    quest: "任务", dungeon: "副本 / 团本", class: "职业 / 技能", item: "物品 / 装备",
    npc: "NPC / 怪物", store: "商城 / 点数", client: "客户端 / 界面", other: "其他",
  };

  function notify(text, ok = false) {
    if (!message) return;
    message.textContent = text;
    message.hidden = !text;
    message.classList.toggle("ok", !!ok);
  }

  function card(bug) {
    const wrap = document.createElement("div");
    wrap.style.border = "1px solid var(--line)";
    wrap.style.padding = "16px";
    wrap.style.marginBottom = "14px";
    wrap.style.background = "var(--panel-deep)";

    const head = document.createElement("div");
    head.style.display = "flex";
    head.style.gap = "12px";
    head.style.flexWrap = "wrap";
    head.style.alignItems = "baseline";

    const id = document.createElement("strong");
    id.textContent = `#${bug.id}`;
    head.appendChild(id);

    const cat = document.createElement("span");
    cat.className = "portal-badge";
    cat.textContent = CATEGORY_LABEL[bug.category] || bug.category;
    head.appendChild(cat);

    const title = document.createElement("span");
    title.textContent = bug.title;
    title.style.flex = "1";
    title.style.minWidth = "200px";
    head.appendChild(title);

    const badge = document.createElement("span");
    badge.className = `portal-badge ${bug.status}`;
    badge.textContent = STATUS_LABEL[bug.status] || bug.status;
    head.appendChild(badge);
    wrap.appendChild(head);

    const meta = document.createElement("p");
    meta.className = "portal-help";
    meta.style.margin = "8px 0 0";
    meta.textContent = `${bug.created_at} · ${bug.username}` +
      (bug.character ? ` · 角色 ${bug.character}` : "") +
      (bug.contact ? ` · QQ ${bug.contact}` : "");
    wrap.appendChild(meta);

    if (bug.image) {
      const img = document.createElement("img");
      img.src = `/api/bugs/image?id=${bug.id}`;
      img.alt = "截图";
      img.style.display = "block";
      img.style.maxWidth = "360px";
      img.style.margin = "10px 0";
      img.style.border = "1px solid var(--line)";
      img.style.background = "#fff";
      wrap.appendChild(img);
    }

    const detail = document.createElement("pre");
    detail.textContent = bug.detail;
    detail.style.whiteSpace = "pre-wrap";
    detail.style.wordBreak = "break-word";
    detail.style.margin = "10px 0";
    detail.style.font = "inherit";
    detail.style.color = "var(--muted)";
    wrap.appendChild(detail);

    const row = document.createElement("div");
    row.style.display = "flex";
    row.style.gap = "10px";
    row.style.flexWrap = "wrap";
    row.style.alignItems = "center";

    const select = document.createElement("select");
    select.className = "portal-select";
    select.style.maxWidth = "160px";
    Object.entries(STATUS_LABEL).forEach(([value, label]) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      if (value === bug.status) option.selected = true;
      select.appendChild(option);
    });
    row.appendChild(select);

    const note = document.createElement("input");
    note.className = "portal-input";
    note.style.flex = "1";
    note.style.minWidth = "180px";
    note.maxLength = 200;
    note.placeholder = "给玩家的回复（可选）";
    note.value = bug.admin_note || "";
    row.appendChild(note);

    const save = document.createElement("button");
    save.type = "button";
    save.className = "portal-button";
    save.textContent = "保存";
    save.addEventListener("click", async () => {
      save.disabled = true;
      try {
        const response = await fetch("/api/admin/bugs/update", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: bug.id, status: select.value, note: note.value }),
        });
        const data = await response.json().catch(() => ({}));
        if (response.ok) {
          notify(`#${bug.id} 已更新为「${STATUS_LABEL[select.value]}」`, true);
          load();
        } else {
          notify(data.message || "更新失败。");
        }
      } catch (error) {
        notify("网络错误。");
      } finally {
        save.disabled = false;
      }
    });
    row.appendChild(save);
    wrap.appendChild(row);
    return wrap;
  }

  async function load() {
    const status = filter.value;
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    try {
      const response = await fetch(`/api/admin/bugs${query}`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (response.status === 401) {
        window.location.href = "/login";
        return;
      }
      const data = await response.json();
      if (!response.ok) {
        notify(data.message || "读取失败。");
        return;
      }
      const bugs = data.bugs || [];
      list.textContent = "";
      bugs.forEach((bug) => list.appendChild(card(bug)));
      empty.hidden = bugs.length !== 0;
    } catch (error) {
      notify("网络错误，请刷新重试。");
    }
  }

  filter.addEventListener("change", load);
  load();
})();
