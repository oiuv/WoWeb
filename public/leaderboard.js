/* 排行榜：等级 / 游戏时长 / 公会 */
(() => {
  "use strict";

  const table = document.getElementById("boardTable");
  if (!table) return;
  const head = table.querySelector("thead");
  const body = table.querySelector("tbody");
  const empty = document.getElementById("boardEmpty");
  const message = document.getElementById("message");
  const generated = document.getElementById("generated");

  const CLASS_NAME = {
    1: "战士", 2: "圣骑士", 3: "猎人", 4: "盗贼", 5: "牧师", 6: "死亡骑士",
    7: "萨满", 8: "法师", 9: "术士", 10: "武僧", 11: "德鲁伊",
  };
  const RACE_NAME = {
    1: "人类", 2: "兽人", 3: "矮人", 4: "暗夜精灵", 5: "亡灵", 6: "牛头人",
    7: "侏儒", 8: "巨魔", 9: "地精", 10: "血精灵", 11: "德莱尼", 22: "狼人",
    24: "熊猫人", 25: "熊猫人", 26: "熊猫人",
  };

  let data = null;

  function cell(text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    return td;
  }

  function headRow(labels) {
    head.textContent = "";
    const tr = document.createElement("tr");
    labels.forEach((label) => {
      const th = document.createElement("th");
      th.textContent = label;
      tr.appendChild(th);
    });
    head.appendChild(tr);
  }

  function hours(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    return `${Math.floor(total / 3600)} 小时 ${Math.floor((total % 3600) / 60)} 分`;
  }

  function renderLevel(rows, byPlaytime) {
    headRow(["#", "角色", "等级", "种族 / 职业", "游戏时长", "状态"]);
    body.textContent = "";
    rows.forEach((row, index) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(String(index + 1), "num"));
      tr.appendChild(cell(row.name));
      tr.appendChild(cell(String(row.level), "num"));
      tr.appendChild(cell(`${RACE_NAME[row.race] || row.race} / ${CLASS_NAME[row.class] || row.class}`));
      tr.appendChild(cell(hours(row.totaltime)));
      const status = document.createElement("td");
      const span = document.createElement("span");
      span.className = row.online ? "portal-online" : "portal-offline";
      span.textContent = row.online ? "在线" : "离线";
      status.appendChild(span);
      tr.appendChild(status);
      body.appendChild(tr);
    });
  }

  function renderGuilds(rows) {
    headRow(["#", "公会", "成员数", "最高等级", "在线"]);
    body.textContent = "";
    rows.forEach((row, index) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell(String(index + 1), "num"));
      tr.appendChild(cell(row.name));
      tr.appendChild(cell(String(row.members), "num"));
      tr.appendChild(cell(row.top_level === null ? "—" : String(row.top_level), "num"));
      tr.appendChild(cell(String(row.online || 0), "num"));
      body.appendChild(tr);
    });
  }

  function show(board) {
    if (!data) return;
    const rows = data[board] || [];
    document.querySelectorAll("[data-board]").forEach((button) => {
      button.classList.toggle("ghost", button.dataset.board !== board);
    });
    if (board === "guilds") renderGuilds(rows);
    else renderLevel(rows, board === "playtime");
    table.hidden = rows.length === 0;
    empty.hidden = rows.length !== 0;
    if (generated) generated.textContent = `数据更新于 ${data.generated_at}（缓存 2 分钟）`;
  }

  async function load() {
    try {
      const response = await fetch("/api/leaderboard", { cache: "no-store" });
      if (!response.ok) {
        message.textContent = "排行榜暂时不可用。";
        message.hidden = false;
        return;
      }
      data = await response.json();
      show("level");
    } catch (error) {
      message.textContent = "网络错误，请刷新重试。";
      message.hidden = false;
    }
  }

  document.querySelectorAll("[data-board]").forEach((button) => {
    button.addEventListener("click", () => show(button.dataset.board));
  });

  load();
})();
