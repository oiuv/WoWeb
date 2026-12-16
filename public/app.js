"use strict";

const form = document.querySelector("#register-form");
const message = document.querySelector("#form-message");
const submit = document.querySelector("#submit");
const success = document.querySelector("#success");
const password = document.querySelector("#password");
const confirmation = document.querySelector("#confirmation");
const toggle = document.querySelector("#toggle-password");
const realmLabels = { wotlk: "巫妖王之怒 · 3.3.5a", mop: "熊猫人之谜 · 5.4.8" };

submit.disabled = false;

for (const link of document.querySelectorAll("[data-choice]")) {
  link.addEventListener("click", () => {
    success.hidden = true;
    form.hidden = false;
    form.elements.realm.value = link.dataset.choice;
    clearError();
  });
}

toggle.addEventListener("click", () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  toggle.setAttribute("aria-pressed", String(show));
  toggle.textContent = show ? "隐藏" : "显示";
});

function clearError() {
  message.textContent = "";
  for (const field of form.querySelectorAll("[aria-invalid]")) {
    field.removeAttribute("aria-invalid");
    field.removeAttribute("aria-describedby");
  }
}

function displayError(text, fieldName) {
  message.textContent = text;
  const field = fieldName && form.elements.namedItem(fieldName);
  if (field instanceof HTMLInputElement) {
    field.setAttribute("aria-invalid", "true");
    field.setAttribute("aria-describedby", "form-message");
    field.focus();
  }
}

form.addEventListener("input", clearError);
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();
  if (password.value !== confirmation.value) {
    displayError("两次输入的密码不一致。", "confirmation");
    return;
  }
  if (!/^[!-~]{8,16}$/.test(password.value)) {
    displayError("密码须为 8–16 位英文字母、数字或符号，不能包含空格。", "password");
    return;
  }
  submit.disabled = true;
  submit.textContent = "正在创建账号…";
  const data = Object.fromEntries(new FormData(form));
  try {
    const response = await fetch("/api/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
      signal: AbortSignal.timeout(20000),
    });
    const result = await response.json();
    if (!response.ok) {
      displayError(result.message || "注册暂未完成，请重试。", result.field);
      return;
    }
    document.querySelector("#success-realm").textContent = realmLabels[result.realm];
    document.querySelector("#success-name").textContent = result.username;
    form.reset();
    password.type = "password";
    toggle.textContent = "显示";
    toggle.setAttribute("aria-pressed", "false");
    form.hidden = true;
    success.hidden = false;
    success.focus();
  } catch {
    displayError("暂时无法确认注册结果，请稍后重试。");
  } finally {
    submit.disabled = false;
    submit.textContent = "创建账号";
  }
});

document.querySelector("#another").addEventListener("click", () => {
  success.hidden = true;
  form.hidden = false;
  const checked = form.querySelector("input[name=realm]:checked");
  if (checked instanceof HTMLInputElement) {
    checked.focus();
  }
});

const realmStatusLabels = new Map([
  ["online", "Online"],
  ["offline", "Offline"],
  ["unknown", "Unknown"],
  ["closed", "暂未开放"],
]);

// A realm without a configured database is closed; each one gets its own reason.
const realmClosedLabels = { wotlk: "停服维护", mop: "暂未开放" };

function closedLabel(name) {
  return realmClosedLabels[name] ?? "暂未开放";
}
const realmStatusBadges = document.querySelectorAll("[data-realm-status]");

async function refreshRealmStatuses() {
  let realms;
  try {
    const response = await fetch("/api/realms", { signal: AbortSignal.timeout(16000) });
    if (response.ok) {
      realms = await response.json();
    }
  } catch {
    // Keep the labels usable when the status API is unreachable.
  }
  for (const badge of realmStatusBadges) {
    const info = realms?.[badge.dataset.realmStatus];
    // A realm without a configured database is closed for registration, so it
    // gets its own label instead of the generic unknown state.
    const status = info && info.configured === false ? "closed" : info?.status;
    const label = status === "closed"
      ? closedLabel(badge.dataset.realmStatus)
      : (realmStatusLabels.get(status) ?? "Unknown");
    if (badge.textContent !== label) {
      badge.textContent = label;
    }
    badge.dataset.status = realmStatusLabels.has(status) ? status : "unknown";
  }
  syncRealmAvailability(realms);
}

function syncRealmAvailability(realms) {
  for (const name of ["wotlk", "mop"]) {
    const info = realms?.[name];
    if (!info) {
      continue;
    }
    // A realm without a configured database cannot take registrations, so hide
    // its call to action and disable its radio instead of failing on submit.
    const closed = info.configured === false;
    for (const link of document.querySelectorAll(`[data-choice="${name}"]`)) {
      link.hidden = closed;
    }
    for (const label of document.querySelectorAll(`[data-closed="${name}"]`)) {
      label.textContent = closedLabel(name);
      label.hidden = !closed;
    }
    const input = form.querySelector(`input[name="realm"][value="${name}"]`);
    if (!input) {
      continue;
    }
    input.disabled = closed;
    if (closed && input.checked) {
      const open = [...form.querySelectorAll('input[name="realm"]')].find((radio) => !radio.disabled);
      if (open) {
        open.checked = true;
      }
    }
  }
}

refreshRealmStatuses();
setInterval(refreshRealmStatuses, 30000);

const statsSection = document.querySelector("#server-stats");
const statValues = document.querySelectorAll("[data-stat]");
const statsNote = document.querySelector("[data-note]");
const rankingList = document.querySelector("[data-ranking]");
const guildList = document.querySelector("[data-guilds]");
const playtimeList = document.querySelector("[data-playtime]");
const classList = document.querySelector("[data-classes]");
const levelList = document.querySelector("[data-levels]");
const raceList = document.querySelector("[data-races]");
const factionBoard = document.querySelector(".faction-versus");
const factionNeutral = document.querySelector(".faction-neutral");
const classNames = {
  1: "战士", 2: "圣骑士", 3: "猎人", 4: "潜行者", 5: "牧师", 6: "死亡骑士",
  7: "萨满", 8: "法师", 9: "术士", 10: "武僧", 11: "德鲁伊",
};
const races = {
  1: "人类", 2: "兽人", 3: "矮人", 4: "暗夜精灵", 5: "亡灵", 6: "牛头人",
  7: "侏儒", 8: "巨魔", 9: "地精", 10: "血精灵", 11: "德莱尼", 22: "狼人",
  24: "熊猫人", 25: "熊猫人", 26: "熊猫人",
};

// Percentage of the whole list, one decimal (e.g. 23.4). Rows keep their own count.
function withShare(rows) {
  const list = rows || [];
  const total = list.reduce((sum, row) => sum + (row.count || 0), 0) || 1;
  return list.map((row) => ({ ...row, share: Math.round(((row.count || 0) / total) * 1000) / 10 }));
}

function buildRankList(rows, firstRank, describe, padTo) {
  const list = document.createElement("ol");
  rows.forEach((row, index) => {
    const item = document.createElement("li");
    const number = document.createElement("span");
    number.className = "rank-no";
    number.textContent = String(firstRank + index);
    const name = document.createElement("strong");
    name.textContent = row.name;
    const meta = document.createElement("span");
    meta.className = "rank-meta";
    meta.textContent = describe(row);
    item.append(number, name, meta);
    list.append(item);
  });
  // Pad the shorter column with invisible rows so both columns line up row by row.
  for (let index = rows.length; index < (padTo || 0); index++) {
    const filler = document.createElement("li");
    filler.className = "rank-empty";
    filler.setAttribute("aria-hidden", "true");
    list.append(filler);
  }
  return list;
}

const STATS_COLUMNS = 4;

function rankingColumns(container) {
  if (container.classList.contains("stats-ranking--duo")) {
    return 2;
  }
  if (container.classList.contains("stats-ranking--split")) {
    return STATS_COLUMNS;
  }
  return 1;
}

function fillRanking(container, rows, describe) {
  if (!container) {
    return;
  }
  container.replaceChildren();
  const columns = rankingColumns(container);
  if (columns > 1 && rows.length > columns * 2.5) {
    const perColumn = Math.ceil(rows.length / columns);
    for (let start = 0; start < rows.length; start += perColumn) {
      container.append(buildRankList(rows.slice(start, start + perColumn), start + 1, describe, perColumn));
    }
  } else {
    container.append(buildRankList(rows, 1, describe));
  }
  // Nothing to show yet (e.g. no player guilds on a fresh realm): hide the panel.
  const panel = container.closest("details");
  if (panel) {
    panel.hidden = rows.length === 0;
  }
}

async function refreshServerStats() {
  let data;
  try {
    const response = await fetch("/api/stats", { signal: AbortSignal.timeout(16000) });
    if (!response.ok) {
      return;
    }
    data = await response.json();
  } catch {
    return;
  }
  if (!data || typeof data.online_players !== "number") {
    return;
  }
  if (statsSection) {
    statsSection.hidden = false;
  }
  for (const element of statValues) {
    const value = data[element.dataset.stat];
    if (typeof value === "number") {
      element.textContent = value.toLocaleString("zh-CN");
    }
  }
  if (statsNote && typeof data.online_bots === "number") {
    const bots = data.online_bots.toLocaleString("zh-CN");
    const created = (data.player_characters || 0).toLocaleString("zh-CN");
    statsNote.textContent = `在线角色中有 ${bots} 个小号/机器人；玩家累计创建角色 ${created} 个。近 7 天活跃玩家 ${Number(data.active_accounts_7d || 0).toLocaleString("zh-CN")} 人，新增账号 ${Number(data.new_accounts_7d || 0).toLocaleString("zh-CN")} 个。`;
  }
  if (data.factions) {
    const alliance = data.factions.alliance || {};
    const horde = data.factions.horde || {};
    const neutral = data.factions.neutral || {};
    const chosen = (alliance.characters || 0) + (horde.characters || 0);
    const share = (count) => (chosen ? Math.round(((count || 0) / chosen) * 1000) / 10 : 0);
    const labels = {
      "alliance-characters": (alliance.characters || 0).toLocaleString("zh-CN"),
      "alliance-online": (alliance.online || 0).toLocaleString("zh-CN"),
      "alliance-share": `${share(alliance.characters)}%`,
      "horde-characters": (horde.characters || 0).toLocaleString("zh-CN"),
      "horde-online": (horde.online || 0).toLocaleString("zh-CN"),
      "horde-share": `${share(horde.characters)}%`,
      "neutral-characters": (neutral.characters || 0).toLocaleString("zh-CN"),
      "neutral-online": (neutral.online || 0).toLocaleString("zh-CN"),
    };
    for (const element of document.querySelectorAll("[data-faction]")) {
      const key = element.dataset.faction;
      if (key.endsWith("-bar")) {
        element.style.width = `${share(key.startsWith("alliance") ? alliance.characters : horde.characters)}%`;
      } else if (key in labels) {
        element.textContent = labels[key];
      }
    }
    if (factionBoard) {
      factionBoard.hidden = false;
    }
    if (factionNeutral) {
      factionNeutral.hidden = false;
    }
  }
  fillRanking(rankingList, data.top_players || [], (row) => {
    const parts = [`Lv.${row.level}`, races[row.race_id] ?? "", classNames[row.class_id] ?? ""];
    return parts.filter(Boolean).join(" · ");
  });
  fillRanking(guildList, data.top_guilds || [], (row) => `${row.members} 人`);
  fillRanking(playtimeList, data.top_playtime || [], (row) => `${row.hours} 小时 · Lv.${row.level} · ${races[row.race_id] ?? ""} · ${classNames[row.class_id] ?? ""}`);
  fillRanking(classList, withShare((data.class_distribution || []).map((row) => ({ name: classNames[row.class_id] ?? `职业${row.class_id}`, count: row.count }))), (row) => `${row.count} 人 · ${row.share}%`);
  fillRanking(raceList, withShare((data.race_distribution || []).map((row) => ({ name: races[row.race_id] ?? `种族${row.race_id}`, count: row.count }))), (row) => `${row.count} 人 · ${row.share}%`);
  fillRanking(levelList, withShare((data.level_buckets || []).map((row) => ({ name: row.label, count: row.count }))), (row) => `${row.count} 人 · ${row.share}%`);
}

refreshServerStats();
setInterval(refreshServerStats, 300000);
