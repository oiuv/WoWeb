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
    if (!window.confirm(prompts[action] || "确认操作？")) return;
    const { status, data } = await post(`/api/admin/orders/${action}`, { id: order.id });
    if (status === 200) {
      notify(`${label}成功：${JSON.stringify(data)}`, true);
    } else {
      notify(data.message || `${label}失败。`);
    }
    load();
  }

  function field(label, value) {
    const wrap = document.createElement("div");
    wrap.style.minWidth = "120px";
    const small = document.createElement("span");
    small.className = "portal-label";
    small.style.margin = "0 0 2px";
    small.textContent = label;
    wrap.appendChild(small);
    const strong = document.createElement("div");
    strong.textContent = value;
    strong.style.wordBreak = "break-all";
    wrap.appendChild(strong);
    return wrap;
  }

  function render(orders) {
    const list = document.getElementById("orderList");
    list.textContent = "";
    orders.forEach((order) => {
      const card = document.createElement("div");
      card.style.border = "1px solid var(--line)";
      card.style.background = "var(--panel-deep)";
      card.style.padding = "16px";
      card.style.marginBottom = "14px";

      const head = document.createElement("div");
      head.style.display = "flex";
      head.style.gap = "12px";
      head.style.flexWrap = "wrap";
      head.style.alignItems = "baseline";
      head.style.marginBottom = "10px";

      const id = document.createElement("strong");
      id.textContent = `#${order.id}`;
      head.appendChild(id);

      const amount = document.createElement("strong");
      amount.style.color = "var(--gold)";
      amount.textContent = `${order.amount_yuan} 元 / ${order.points} 点`;
      head.appendChild(amount);

      const account = document.createElement("span");
      account.textContent = order.username;
      head.appendChild(account);

      const badge = badge_(order.status);
      head.appendChild(badge);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.style.display = "grid";
      grid.style.gridTemplateColumns = "repeat(auto-fit, minmax(140px, 1fr))";
      grid.style.gap = "10px 18px";
      grid.style.marginBottom = "12px";
      grid.appendChild(field("订单号", order.order_no));
      grid.appendChild(field("商品", order.items || "—"));
      grid.appendChild(field("尾号", order.tail6 || "—"));
      grid.appendChild(field("交易时间", order.trade_time || "—"));
      grid.appendChild(field("提交时间", order.created_at || "—"));
      grid.appendChild(field("联系 QQ", order.note || "—"));
      if (order.dp_before !== null && order.dp_before !== undefined) {
        grid.appendChild(field("入账前 / 后", `${order.dp_before} → ${order.dp_after ?? "—"}`));
      }
      card.appendChild(grid);

      const actions = document.createElement("div");
      actions.style.display = "flex";
      actions.style.gap = "10px";
      actions.style.flexWrap = "wrap";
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
    } catch (error) {
      notify("网络错误，请刷新重试。");
    }
  }

  filter.addEventListener("change", load);
  load();
})();
