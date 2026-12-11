/* 充值订单后台：列表、筛选与审核操作。 */
(() => {
  "use strict";

  const message = document.getElementById("message");

  const empty = document.getElementById("orderEmpty");
  const filter = document.getElementById("statusFilter");
  const list = document.getElementById("orderList");
  if (!list || !filter) return;

  const STATUS_LABEL = {
    pending: "待审核", approving: "处理中", approved: "已通过",
    rejected: "已拒绝", reverted: "已撤销",
  };

  function notify(text, ok = false) {
    if (!message) return;
    message.textContent = text;
    message.hidden = !text;
    message.classList.toggle("ok", ok);
  }

  async function post(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = {};
    }
    return { status: response.status, data };
  }

  function cell(text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    return td;
  }

  function badge_(status) {
    const span = document.createElement("span");
    span.className = `portal-badge ${status}`;
    span.textContent = STATUS_LABEL[status] || status;
    return span;
  }

  function actionButton(label, kind, handler) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "portal-button ghost";
    button.style.padding = "6px 10px";
    button.style.fontSize = ".82rem";
    button.textContent = label;
    if (kind) button.dataset.kind = kind;
    button.addEventListener("click", handler);
    return button;
  }

  async function act(order, action, label) {
    const prompts = {
      approve: `确认给「${order.username}」加 ${order.points} 点？（${order.amount_yuan} 元，尾号 ${order.tail6}）`,
      reject: "确定拒绝这笔订单？",
      revert: `确定撤销？会从「${order.username}」扣回 ${order.points} 点。`,
      reconcile: "核对：如果点数已到账会标记为已通过，未到账则退回待审核。",
    };
    if (!(await window.ivyConfirm(prompts[action] || "确认操作？", { title: "确认操作", okText: label || "确定" }))) return;
    const { status, data } = await post(`/api/admin/orders/${action}`, { id: order.id });
    if (status === 200) {
      notify(`${label}成功：${JSON.stringify(data)}`, true);
    } else {
      notify(data.message || `${label}失败。`);
    }
    load();
  }

  function item(label, value, wide) {
    const wrap = document.createElement("div");
    wrap.className = wide ? "order-item wide" : "order-item";
    const key = document.createElement("span");
    key.textContent = label;
    wrap.appendChild(key);
    const val = document.createElement("strong");
    val.textContent = value;
    wrap.appendChild(val);
    return wrap;
  }

  function render(orders) {
    const list = document.getElementById("orderList");
    list.textContent = "";
    orders.forEach((order) => {
      const card = document.createElement("div");
      card.className = "order-card";

      const head = document.createElement("div");
      head.className = "order-head";

      const id = document.createElement("span");
      id.className = "order-id";
      id.textContent = `#${order.id}`;
      head.appendChild(id);

      head.appendChild(badge_(order.status));

      const account = document.createElement("span");
      account.className = "order-account";
      account.textContent = order.username;
      head.appendChild(account);

      const amount = document.createElement("div");
      amount.className = "order-amount";
      const strong = document.createElement("strong");
      strong.textContent = `${order.amount_yuan} 元`;
      amount.appendChild(strong);
      const small = document.createElement("small");
      small.textContent = `${order.points} 商城点数`;
      amount.appendChild(small);
      head.appendChild(amount);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "order-grid";
      grid.appendChild(item("订单号", order.order_no, true));
      grid.appendChild(item("尾号", order.tail6 || "—"));
      grid.appendChild(item("交易时间", order.trade_time || "—"));
      grid.appendChild(item("提交时间", order.created_at || "—"));
      grid.appendChild(item("联系 QQ", order.note || "—"));
      if (order.dp_before !== null && order.dp_before !== undefined) {
        const before = (order.dp_before / 10000).toFixed(2);
        const after = order.dp_after === null || order.dp_after === undefined
          ? "—" : (order.dp_after / 10000).toFixed(2);
        grid.appendChild(item("入账前后（点数）", `${before} → ${after}`));
      }
      card.appendChild(grid);

      const actions = document.createElement("div");
      actions.className = "order-actions";
      if (order.status === "pending") {
        actions.appendChild(actionButton("通过", "approve", () => act(order, "approve", "通过")));
        actions.appendChild(actionButton("拒绝", "reject", () => act(order, "reject", "拒绝")));
      } else if (order.status === "approving") {
        actions.appendChild(actionButton("核对", "reconcile", () => act(order, "reconcile", "核对")));
      } else if (order.status === "approved") {
        actions.appendChild(actionButton("撤销", "revert", () => act(order, "revert", "撤销")));
      }
      if (actions.children.length) card.appendChild(actions);
      list.appendChild(card);
    });
    empty.hidden = orders.length !== 0;
  }

  const statsEl = document.getElementById("adminStats");

  function renderStats(stats) {
    if (!statsEl || !stats) return;
    const cards = [
      ["今日充值", `${stats.today_yuan} 元`, `${stats.today_orders} 笔`],
      ["本月充值", `${stats.month_yuan} 元`, `${stats.month_orders} 笔`],
      ["累计充值", `${stats.total_yuan} 元`, `${stats.total_orders} 笔`],
      ["累计点数", `${stats.total_points} 点`, "已发放"],
      ["待处理订单", `${stats.pending} 笔`, stats.pending ? "需要审核" : "无"],
    ];
    statsEl.textContent = "";
    cards.forEach(([label, value, hint]) => {
      const card = document.createElement("div");
      card.className = "admin-stat";
      const name = document.createElement("span");
      name.className = "admin-stat__label";
      name.textContent = label;
      const num = document.createElement("strong");
      num.className = "admin-stat__value";
      num.textContent = value;
      const note = document.createElement("span");
      note.className = "admin-stat__hint";
      note.textContent = hint;
      card.append(name, num, note);
      statsEl.appendChild(card);
    });
    statsEl.hidden = false;
  }

  async function loadStats() {
    try {
      const response = await fetch("/api/admin/orders/stats", {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) return;
      const data = await response.json();
      renderStats(data.stats);
    } catch (error) {
      /* 统计失败不影响订单列表 */
    }
  }

  async function load() {
    const status = filter.value;
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    try {
      const response = await fetch(`/api/admin/orders${query}`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (response.status === 401) {
        window.location.href = "/login";
        return;
      }
      const data = await response.json();
      if (!response.ok) {
        notify(data.message || "读取订单失败。");
        return;
      }
      render(data.orders || []);
      loadStats();
    } catch (error) {
      notify("网络错误，请刷新重试。");
    }
  }

  filter.addEventListener("change", load);
  load();
})();
