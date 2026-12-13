/* 商城目录：分类切换与商品列表 */
(() => {
  "use strict";

  const table = document.getElementById("storeTable");
  if (!table) return;
  const body = table.querySelector("tbody");
  const tabs = document.getElementById("storeTabs");
  const empty = document.getElementById("storeEmpty");
  const message = document.getElementById("message");
  const generated = document.getElementById("generated");

  const GROUP_LABEL = {
    Featured: "推荐",
    Mounts: "坐骑",
    Bags: "背包",
    Pets: "宠物",
    Weapons: "武器",
    Armor: "护甲",
    Reinforcements: "补给",
    Toys: "玩具",
    Gold: "金币",
    "Tokens and currencies": "兑换与货币",
    "Gaming Services": "服务",
    "Family Heirlooms": "传家宝",
  };

  const TYPE_LABEL = { 0: "物品", 1: "套餐", 2: "服务" };

  let catalog = null;
  let active = "";

  function cell(text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    return td;
  }

  function label(group) {
    return GROUP_LABEL[group.name] || group.name;
  }

  function render(group) {
    active = group.id;
    document.querySelectorAll("[data-group]").forEach((button) => {
      button.classList.toggle("ghost", Number(button.dataset.group) !== group.id);
    });
    body.textContent = "";
    group.items.forEach((item) => {
      const tr = document.createElement("tr");
      const title = (item.product_title || "").replace(/^Shop:\s*/i, "").trim() || item.entry_title || `#${item.product_id}`;
      tr.appendChild(cell(title));
      const price = item.discount ? Math.floor(item.price * (100 - item.discount) / 100) : item.price;
      const priceText = Number.isInteger(price) ? `${price} 点` : `${price.toFixed(2)} 点`;
      tr.appendChild(cell(item.discount ? `${priceText}（原价 ${item.price} 点）` : priceText, "num"));
      tr.appendChild(cell(TYPE_LABEL[item.type] || String(item.type)));
      body.appendChild(tr);
    });
    table.hidden = group.items.length === 0;
    empty.hidden = group.items.length !== 0;
  }

  async function load() {
    try {
      const response = await fetch("/api/store", { cache: "no-store" });
      if (!response.ok) {
        message.textContent = "商城目录暂时不可用。";
        message.hidden = false;
        return;
      }
      catalog = await response.json();
      const groups = catalog.groups || [];
      if (!groups.length) {
        message.textContent = "商城目录为空。";
        message.hidden = false;
        return;
      }
      tabs.textContent = "";
      groups.forEach((group, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "portal-button ghost";
        button.dataset.group = String(group.id);
        button.textContent = `${label(group)}（${group.items.length}）`;
        button.addEventListener("click", () => render(group));
        tabs.appendChild(button);
      });
      render(groups[0]);
      if (generated) {
        generated.textContent = `共 ${catalog.total} 件商品 · 更新于 ${catalog.generated_at}`;
      }
    } catch (error) {
      message.textContent = "网络错误，请刷新重试。";
      message.hidden = false;
    }
  }

  load();
})();
