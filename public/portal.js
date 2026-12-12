/* 玩家中心前端逻辑：登录、退出、账号数据渲染。 */
(() => {
  "use strict";
  /* 通用确认弹窗：替代浏览器原生 confirm，统一站内样式并返回 Promise<boolean> */
  function ivyConfirm(message, options) {
    const opts = options || {};
    return new Promise((resolve) => {
      let overlay = document.getElementById("ivyConfirmModal");
      if (!overlay) {
        overlay = document.createElement("div");
        overlay.id = "ivyConfirmModal";
        overlay.className = "ivy-modal";
        overlay.hidden = true;

        const backdrop = document.createElement("div");
        backdrop.className = "ivy-modal__backdrop";
        backdrop.dataset.role = "cancel";

        const card = document.createElement("div");
        card.className = "ivy-modal__card";
        card.setAttribute("role", "dialog");
        card.setAttribute("aria-modal", "true");

        const title = document.createElement("h3");
        title.className = "ivy-modal__title";
        title.id = "ivyConfirmTitle";

        const text = document.createElement("p");
        text.className = "ivy-modal__text";
        text.id = "ivyConfirmText";

        const actions = document.createElement("div");
        actions.className = "ivy-modal__actions";

        const cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "ivy-modal__btn ghost";
        cancel.dataset.role = "cancel";
        cancel.textContent = "取消";

        const ok = document.createElement("button");
        ok.type = "button";
        ok.className = "ivy-modal__btn primary";
        ok.dataset.role = "ok";
        ok.textContent = "确定";

        actions.append(cancel, ok);
        card.append(title, text, actions);
        overlay.append(backdrop, card);
        document.body.appendChild(overlay);
      }

      const titleEl = overlay.querySelector(".ivy-modal__title");
      const textEl = overlay.querySelector(".ivy-modal__text");
      const okBtn = overlay.querySelector('[data-role="ok"]');
      const cancelBtn = overlay.querySelector('[data-role="cancel"]');
      const previouslyFocused = document.activeElement;

      titleEl.textContent = opts.title || "请确认";
      textEl.textContent = message || "";
      okBtn.textContent = opts.okText || "确定";
      cancelBtn.textContent = opts.cancelText || "取消";
      okBtn.classList.toggle("danger", opts.danger === true);

      let settled = false;
      function finish(result) {
        if (settled) return;
        settled = true;
        overlay.hidden = true;
        document.body.classList.remove("ivy-modal-open");
        document.removeEventListener("keydown", onKey, true);
        overlay.removeEventListener("click", onClick);
        if (previouslyFocused && previouslyFocused.focus) previouslyFocused.focus();
        resolve(result);
      }
      function onKey(event) {
        if (event.key === "Escape") {
          event.preventDefault();
          finish(false);
        } else if (event.key === "Enter") {
          event.preventDefault();
          finish(true);
        } else if (event.key === "Tab") {
          const focusables = [cancelBtn, okBtn];
          const index = focusables.indexOf(document.activeElement);
          event.preventDefault();
          const next = event.shiftKey
            ? (index <= 0 ? focusables.length - 1 : index - 1)
            : (index === focusables.length - 1 ? 0 : index + 1);
          focusables[next].focus();
        }
      }
      function onClick(event) {
        const role = event.target && event.target.dataset ? event.target.dataset.role : "";
        if (role === "ok") finish(true);
        else if (role === "cancel") finish(false);
      }

      overlay.hidden = false;
      document.body.classList.add("ivy-modal-open");
      overlay.addEventListener("click", onClick);
      document.addEventListener("keydown", onKey, true);
      okBtn.focus();
    });
  }

  window.ivyConfirm = ivyConfirm;


  /* 登录态感知：导航里的「登录」按钮在有会话时变成「我的账号」 */
  const sessionLinks = document.querySelectorAll("[data-session]");
  if (sessionLinks.length) {
    fetch("/api/me", { credentials: "same-origin", cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (!data) return;
        sessionLinks.forEach((link) => {
          link.textContent = data.username ? `我的（${data.username}）` : "我的账号";
          link.href = "/account";
        });
        /* 已登录时不再显示注册入口 */
        document.querySelectorAll("[data-register]").forEach((link) => {
          link.hidden = true;
        });
        /* 管理员：显示导航里的「管理」入口（以 /api/me 的 gm_level 为准） */
        if (Number(data.gm_level) >= 3) {
          document.querySelectorAll("[data-admin]").forEach((link) => {
            link.hidden = false;
          });
        }
      })
      .catch(() => {});
  }

  const REALM_LABEL = { mop: "熊猫人之谜 5.4.8", wotlk: "巫妖王之怒 3.3.5a" };
  const CLASS_NAME = {
    1: "战士", 2: "圣骑士", 3: "猎人", 4: "盗贼", 5: "牧师", 6: "死亡骑士",
    7: "萨满", 8: "法师", 9: "术士", 10: "武僧", 11: "德鲁伊",
  };
  const RACE_NAME = {
    1: "人类", 2: "兽人", 3: "矮人", 4: "暗夜精灵", 5: "亡灵", 6: "牛头人",
    7: "侏儒", 8: "巨魔", 9: "地精", 10: "血精灵", 11: "德莱尼", 22: "狼人",
    24: "熊猫人", 25: "熊猫人", 26: "熊猫人",
  };
  const STATUS_LABEL = { pending: "待审核", approved: "已通过", rejected: "已拒绝", reverted: "已撤销", approving: "处理中" };

  const message = document.getElementById("message");
  let zoneNames = {};
  const zoneReady = document.getElementById("accountView") ? fetch("/assets/maps/zone-names.json", { credentials: "same-origin", cache: "force-cache" })
    .then((response) => (response.ok ? response.json() : { areas: {} }))
    .then((data) => {
      zoneNames = (data && data.areas) || {};
    })
    .catch(() => {
      zoneNames = {};
    }) : Promise.resolve();

  const CONTINENT_NAME = { 0: "东部王国", 1: "卡利姆多", 530: "外域", 571: "诺森德", 860: "迷踪岛", 870: "潘达利亚" };

  function placeName(row) {
    if (row.zone) {
      const zone = zoneNames[String(row.zone)];
      if (zone) return zone;
    }
    if (row.map === null || row.map === undefined) return "—";
    return CONTINENT_NAME[row.map] || `地图 ${row.map}`;
  }

  function showMessage(text, ok = false) {
    if (!message) return;
    message.textContent = text;
    message.hidden = !text;
    message.classList.toggle("ok", ok);
  }

  async function postJson(url, payload) {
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

  /* ---------- 登录页 ---------- */
  const loginForm = document.getElementById("loginForm");
  if (loginForm) {
    fetch("/api/me", { credentials: "same-origin", cache: "no-store" })
      .then((response) => {
        if (response.ok) window.location.replace("/account");
      })
      .catch(() => {});

    loginForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = document.getElementById("submit");
      const username = document.getElementById("username").value.trim();
      const password = document.getElementById("password").value;
      const realm = document.getElementById("realm").value;
      if (!/^[A-Za-z0-9]{1,32}$/.test(username)) {
        showMessage("账号只能包含英文字母和数字。");
        return;
      }
      if (!password) {
        showMessage("请填写密码。");
        return;
      }
      button.disabled = true;
      showMessage("");
      try {
        const { status, data } = await postJson("/api/login", { realm, username, password });
        if (status === 200) {
          window.location.href = "/account";
          return;
        }
        showMessage(data.message || "登录失败，请稍后再试。");
      } catch (error) {
        showMessage("网络错误，请稍后再试。");
      } finally {
        button.disabled = false;
      }
    });
  }

  /* ---------- 账号页 ---------- */
  /* ---------- 充值页 ---------- */
  const rechargeForm = document.getElementById("rechargeForm");
  if (rechargeForm) {
    const amountInput = document.getElementById("amount");
    const totalEl = document.getElementById("totalAmount");
    const totalPointsEl = document.getElementById("totalPoints");

    function refreshTotal() {
      const value = Math.trunc(Number(amountInput ? amountInput.value : 0));
      const safe = Number.isFinite(value) && value > 0 ? value : 0;
      if (totalEl) totalEl.textContent = `${safe} 元`;
      if (totalPointsEl) totalPointsEl.textContent = String(safe);
    }

    const timeInput = document.getElementById("trade_time");
    if (timeInput) {
      const now = new Date();
      now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
      timeInput.value = now.toISOString().slice(0, 16);
    }

    function fillMyOrders(rows) {
      const table = document.getElementById("orderTable");
      const empty = document.getElementById("orderEmpty");
      if (!table || !empty) return;
      const body = table.querySelector("tbody");
      body.textContent = "";
      rows.forEach((row) => {
        const tr = document.createElement("tr");
        tr.appendChild(cell(row.order_no));
        tr.appendChild(cell(formatTime(row.created_at)));
        tr.appendChild(cell(`${row.amount_yuan} 元`, "num"));
        tr.appendChild(cell(`${row.points} 点`, "num"));
        tr.appendChild(cell(row.tail6 || "—"));
        const status = document.createElement("td");
        const badge = document.createElement("span");
        badge.className = `portal-badge ${row.status}`;
        badge.textContent = STATUS_LABEL[row.status] || row.status;
        status.appendChild(badge);
        tr.appendChild(status);
        body.appendChild(tr);
      });
      table.hidden = rows.length === 0;
      empty.hidden = rows.length !== 0;
    }

    async function loadMine() {
      try {
        const response = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
        if (response.status === 401) {
          window.location.href = "/login";
          return;
        }
        const data = await response.json();
        if (response.ok) fillMyOrders(data.orders || []);
      } catch (error) {
        /* 忽略，表单仍可使用 */
      }
    }

    if (amountInput) amountInput.addEventListener("input", refreshTotal);
    refreshTotal();

    rechargeForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = document.getElementById("submit");
      const amount = Math.trunc(Number(amountInput ? amountInput.value : 0));
      const tailInput = document.getElementById("tail6");
      const tail6 = tailInput ? tailInput.value.trim() : "";
      const tradeTime = timeInput ? timeInput.value : "";
      const noteInput = document.getElementById("note");
      const note = noteInput ? noteInput.value.trim() : "";
      if (!Number.isFinite(amount) || amount < 1 || amount > 5000) {
        showMessage("充值金额须为 1–5000 的整数元。");
        return;
      }
      if (!/^\d{6}$/.test(tail6)) {
        showMessage("支付订单尾号须为 6 位数字。");
        return;
      }
      if (!tradeTime) {
        showMessage("请选择交易时间。");
        return;
      }
      if (note && !/^\d{5,12}$/.test(note)) {
        showMessage("联系 QQ 须为 5–12 位数字，不填可以留空。");
        return;
      }
      button.disabled = true;
      showMessage("");
      try {
        const { status, data } = await postJson("/api/recharge", {
          amount: amount, tail6: tail6, trade_time: tradeTime, note: note,
        });
        if (status === 201) {
          showMessage(`订单 ${data.order_no} 已提交，等待管理员核对后加点（${data.points} 商城点数）。`, true);
          if (amountInput) amountInput.value = "";
          refreshTotal();
          if (tailInput) tailInput.value = "";
          if (noteInput) noteInput.value = "";
          const now = new Date();
          now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
          if (timeInput) timeInput.value = now.toISOString().slice(0, 16);
          loadMine();
        } else {
          showMessage(data.message || "提交失败，请稍后再试。");
        }
      } catch (error) {
        showMessage("网络错误，请稍后再试。");
      } finally {
        button.disabled = false;
      }
    });

    loadMine();
  }

  const accountView = document.getElementById("accountView");
  if (!accountView) return;

  const loading = document.getElementById("loading");

  function cell(text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    return td;
  }

  function fillTable(tableId, emptyId, rows, builder) {
    const table = document.getElementById(tableId);
    const empty = document.getElementById(emptyId);
    const body = table.querySelector("tbody");
    body.textContent = "";
    rows.forEach((row) => body.appendChild(builder(row)));
    table.hidden = rows.length === 0;
    empty.hidden = rows.length !== 0;
  }

  function formatTime(epochOrText) {
    if (epochOrText === null || epochOrText === undefined || epochOrText === "") return "—";
    if (typeof epochOrText === "number") {
      if (epochOrText <= 0) return "—";
      return new Date(epochOrText * 1000).toLocaleString("zh-CN", { hour12: false });
    }
    return String(epochOrText);
  }

  function renderCharacters(rows) {
    fillTable("characterTable", "characterEmpty", rows, (row) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(row.name));
      tr.appendChild(cell(String(row.level), "num"));
      tr.appendChild(cell(`${RACE_NAME[row.race] || row.race} / ${CLASS_NAME[row.class] || row.class}`));
      tr.appendChild(cell(row.online ? placeName(row) : placeName(row)));
      const status = document.createElement("td");
      const span = document.createElement("span");
      span.className = row.online ? "portal-online" : "portal-offline";
      span.textContent = row.online ? "在线" : "离线";
      status.appendChild(span);
      tr.appendChild(status);
      tr.appendChild(cell(formatTime(row.logout_time)));
      return tr;
    });
  }

  function renderOrders(rows) {
    fillTable("orderTable", "orderEmpty", rows, (row) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(row.order_no));
      tr.appendChild(cell(formatTime(row.created_at)));
      tr.appendChild(cell(`${row.amount_yuan} 元`, "num"));
      tr.appendChild(cell(`${row.points} 点`, "num"));
      const status = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `portal-badge ${row.status}`;
      badge.textContent = STATUS_LABEL[row.status] || row.status;
      status.appendChild(badge);
      tr.appendChild(status);
      return tr;
    });
  }

  function renderGrants(rows) {
    fillTable("grantTable", "grantEmpty", rows, (row) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(formatTime(row.date)));
      tr.appendChild(cell(row.character_name || `#${row.characterGuid}`));
      tr.appendChild(cell(`${row.coins} 点`, "num"));
      return tr;
    });
  }

  function renderPurchases(rows) {
    fillTable("purchaseTable", "purchaseEmpty", rows, (row) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(formatTime(row.date)));
      tr.appendChild(cell(row.product || `物品 #${row.item}`));
      tr.appendChild(cell(row.character_name || `#${row.characterGuid}`));
      tr.appendChild(cell(`${(row.price / 10000).toFixed(2)} 点`, "num"));
      return tr;
    });
  }

  function loadFailed(text) {
    loading.hidden = false;
    const textEl = document.getElementById("loadingText");
    const errorEl = document.getElementById("loadError");
    const retryEl = document.getElementById("loadRetry");
    if (textEl) textEl.hidden = true;
    if (errorEl) {
      errorEl.textContent = text;
      errorEl.hidden = false;
    }
    if (retryEl) retryEl.hidden = false;
  }

  function renderLogins(rows, game) {
    const table = document.getElementById("loginTable");
    const empty = document.getElementById("loginEmpty");
    const note = document.getElementById("gameLastLogin");
    if (note) {
      if (game && game.last_login) {
        note.textContent = `游戏内最后登录：${game.last_login}（IP ${game.last_ip || "—"}）`;
      } else {
        note.textContent = "";
      }
    }
    if (!table || !empty) return;
    const body = table.querySelector("tbody");
    body.textContent = "";
    rows.forEach((row) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(formatTime(row.at)));
      tr.appendChild(cell(row.ip || "—"));
      tr.appendChild(cell(row.agent || "—"));
      const status = document.createElement("td");
      const span = document.createElement("span");
      span.className = row.ok ? "portal-online" : "portal-offline";
      span.textContent = row.ok ? "成功" : "失败";
      status.appendChild(span);
      tr.appendChild(status);
      body.appendChild(tr);
    });
    table.hidden = rows.length === 0;
    empty.hidden = rows.length !== 0;
  }

  async function loadAccount() {
    loading.hidden = false;
    try {
      const response = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
      if (response.status === 401) {
        window.location.href = "/login";
        return;
      }
      let data = {};
      try {
        data = await response.json();
      } catch (error) {
        loadFailed("服务器返回了无法解析的数据，请稍后重试。");
        return;
      }
      if (!response.ok) {
        loadFailed(data.message || "账号数据读取失败。");
        return;
      }
      document.getElementById("accountName").textContent = data.username;
      document.getElementById("accountRealm").textContent = REALM_LABEL[data.realm] || data.realm;
      document.getElementById("accountPoints").textContent = Number(data.points).toLocaleString("zh-CN", { minimumFractionDigits: 2 });
      renderCharacters(data.characters || []);
      renderOrders(data.orders || []);
      renderGrants(data.grants || []);
      renderPurchases(data.purchases || []);
      renderLogins(data.logins || [], data.game_last_login || {});
      const adminLink = document.getElementById("adminLink");
      if (adminLink) adminLink.hidden = !(Number(data.gm_level) >= 3);
      loading.hidden = true;
      accountView.hidden = false;
    } catch (error) {
      loadFailed("网络错误，请检查网络后重试。");
    }
  }

  const passwordForm = document.getElementById("passwordForm");
  if (passwordForm) {
    passwordForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = document.getElementById("passwordSubmit");
      const message = document.getElementById("passwordMessage");
      const oldPassword = document.getElementById("oldPassword").value;
      const newPassword = document.getElementById("newPassword").value;
      const confirm = document.getElementById("confirmPassword").value;
      const show = (text, ok) => {
        if (!message) return;
        message.textContent = text;
        message.hidden = !text;
        message.classList.toggle("ok", !!ok);
      };
      if (!oldPassword || !newPassword) {
        show("请填写当前密码和新密码。");
        return;
      }
      if (newPassword !== confirm) {
        show("两次输入的新密码不一致。");
        return;
      }
      if (!/^[!-~]{8,16}$/.test(newPassword)) {
        show("新密码须为 8–16 位英文字母、数字或符号，不能包含空格。");
        return;
      }
      button.disabled = true;
      show("");
      try {
        const { status, data } = await postJson("/api/password", {
          old_password: oldPassword, new_password: newPassword,
        });
        if (status === 200) {
          show("密码已修改，其他设备需要重新登录。", true);
          passwordForm.reset();
        } else {
          show(data.message || "修改失败，请稍后再试。");
        }
      } catch (error) {
        show("网络错误，请稍后再试。");
      } finally {
        button.disabled = false;
      }
    });
  }

  const logoutAllButton = document.getElementById("logoutAll");
  if (logoutAllButton) logoutAllButton.addEventListener("click", async () => {
    if (!(await ivyConfirm("退出所有设备？包括当前这个。", { title: "退出所有设备", okText: "全部退出" }))) return;
    try {
      await postJson("/api/logout-others", {});
    } catch (error) {
      /* 忽略 */
    }
    window.location.href = "/login";
  });

  const logoutButton = document.getElementById("logout");
  if (logoutButton) logoutButton.addEventListener("click", async () => {
    try {
      await postJson("/api/logout", {});
    } catch (error) {
      /* 即使失败也回登录页 */
    }
    window.location.href = "/login";
  });

  zoneReady.then(() => loadAccount()).catch(() => loadAccount());
})();
