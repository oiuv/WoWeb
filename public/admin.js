/* 充值订单后台：列表、筛选与审核操作。 */
(() => {
  "use strict";

  const message = document.getElementById("message");
  const table = document.getElementById("orderTable");
  const empty = document.getElementById("orderEmpty");
  const filter = document.getElementById("statusFilter");
  if (!table || !filter) return;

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

  function badge(status) {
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

  function render(orders) {
    const body = table.querySelector("tbody");
    body.textContent = "";
    orders.forEach((order) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(String(order.id), "num"));
      tr.appendChild(cell(order.order_no));
      tr.appendChild(cell(order.username));
      tr.appendChild(cell(order.items || "—"));
      tr.appendChild(cell(`${order.amount_yuan} 元`, "num"));
      tr.appendChild(cell(`${order.points} 点`, "num"));
      tr.appendChild(cell(order.tail6));
      tr.appendChild(cell(order.trade_time));
      tr.appendChild(cell(order.note || "—"));
      tr.appendChild(cell(order.created_at));
      const status = document.createElement("td");
      status.appendChild(badge(order.status));
      tr.appendChild(status);

      const actions = document.createElement("td");
      if (order.status === "pending") {
        actions.appendChild(actionButton("通过", "approve", () => act(order, "approve", "通过")));
        actions.appendChild(actionButton("拒绝", "reject", () => act(order, "reject", "拒绝")));
      } else if (order.status === "approving") {
        actions.appendChild(actionButton("核对", "reconcile", () => act(order, "reconcile", "核对")));
      } else if (order.status === "approved") {
        actions.appendChild(actionButton("撤销", "revert", () => act(order, "revert", "撤销")));
      }
      tr.appendChild(actions);
      body.appendChild(tr);
    });
    table.hidden = orders.length === 0;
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
