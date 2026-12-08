/* 世界地图页面逻辑：读取 /assets/maps/maps.json，渲染分类标签 + 缩略图网格 + 大图查看器。
   列表默认按地图 ID 从小到大排列；「全部」标签把所有地图按 ID 合并排序。 */
(() => {
  "use strict";

  /* 更新地图数据后改这里，用于绕过 30 天静态缓存 */
  const MANIFEST_URL = "/assets/maps/maps.json?v=20261208l";
  const ONLINE_URL = "/api/maps/online";
  const FULL_BASE = "/assets/maps/full/";
  const THUMB_BASE = "/assets/maps/thumbs/";

  const tabsEl = document.getElementById("mapsTabs");
  const gridEl = document.getElementById("mapsGrid");
  const countEl = document.getElementById("mapsCount");
  const emptyEl = document.getElementById("mapsEmpty");
  const searchEl = document.getElementById("mapsSearch");

  const viewer = document.getElementById("mapsViewer");
  const viewerImg = document.getElementById("mapsViewerImg");
  const viewerCaption = document.getElementById("mapsViewerCaption");
  const viewerClose = document.getElementById("mapsViewerClose");
  const viewerPrev = document.getElementById("mapsViewerPrev");
  const viewerNext = document.getElementById("mapsViewerNext");

  let manifest = null;
  let categories = [];
  let activeSlug = "";
  let visible = [];
  let viewerIndex = -1;
  let onlineByMap = {};

  const thumbUrl = (slug, file) =>
    `${THUMB_BASE}${slug}/${encodeURIComponent(file.replace(/\.png$/i, ".jpg"))}`;
  const fullUrl = (slug, file) => `${FULL_BASE}${slug}/${encodeURIComponent(file)}`;

  const byMapId = (a, b) => {
    const left = a.mapId === null || a.mapId === undefined ? Number.MAX_SAFE_INTEGER : a.mapId;
    const right = b.mapId === null || b.mapId === undefined ? Number.MAX_SAFE_INTEGER : b.mapId;
    if (left !== right) return left - right;
    return a.title.localeCompare(b.title, "zh-CN");
  };

  /* 计算某张图应显示的在线角色数：
     - onlineTotal：全服合计（用于「世界」总览）
     - onlineMaps：该图对应的大陆地图 ID（可能是单个数字或数组）
     - 否则按条目自身 mapId 查 */
  let onlineTotals = { characters: 0, players: 0 };
  let onlineContinents = {};

  function asArray(value) {
    if (value === null || value === undefined) return [];
    return Array.isArray(value) ? value : [value];
  }

  function liveFor(item) {
    if (item.onlineTotal) {
      return { characters: onlineTotals.characters, players: onlineTotals.players };
    }
    const ids = asArray(item.onlineContinents);
    if (ids.length) {
      let characters = 0;
      let players = 0;
      ids.forEach((id) => {
        const hit = onlineContinents[String(id)];
        if (hit) {
          characters += hit.characters;
          players += hit.players;
        }
      });
      return { characters, players };
    }
    if (item.mapId !== null && item.mapId !== undefined) {
      const hit = onlineByMap[String(item.mapId)];
      if (hit) return hit;
    }
    return { characters: 0, players: 0 };
  }

  function matches(item, query) {
    if (!query) return true;
    const hay = `${item.title} ${item.mapId ?? ""}`.toLowerCase();
    return hay.includes(query);
  }

  function currentCategory() {
    return categories.find((c) => c.slug === activeSlug) || categories[0];
  }

  function renderTabs() {
    tabsEl.textContent = "";
    categories.forEach((category) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "maps-tab";
      button.textContent = category.label;
      button.dataset.slug = category.slug;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(category.slug === activeSlug));
      button.addEventListener("click", () => {
        activeSlug = category.slug;
        searchEl.value = "";
        renderTabs();
        renderGrid();
      });
      tabsEl.appendChild(button);
    });
  }

  function card(item, category) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "map-card";
    button.setAttribute("aria-label", `${item.title} 地图（编号 ${item.mapId ?? "无"}），查看大图`);

    const img = document.createElement("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.width = 1002;
    img.height = 668;
    img.alt = `${item.title} 地图`;
    img.src = thumbUrl(item.slug || category.slug, item.file);
    button.appendChild(img);

    const live = liveFor(item);
    if (live.characters > 0) {
      const badge = document.createElement("span");
      badge.className = "map-card-online";
      badge.textContent = `角色 ${live.characters}`;
      badge.title = `${live.characters} 个角色在线（${live.players} 名玩家）`;
      button.appendChild(badge);
    }

    if (activeSlug === "all" && item.categoryLabel) {
      const tag = document.createElement("span");
      tag.className = "map-card-cat";
      tag.textContent = item.categoryLabel;
      button.appendChild(tag);
    }

    const body = document.createElement("div");
    body.className = "map-card-body";
    const name = document.createElement("span");
    name.className = "map-card-name";
    name.textContent = item.title;
    body.appendChild(name);
    if (item.mapId !== null && item.mapId !== undefined) {
      const id = document.createElement("span");
      id.className = "map-card-id";
      id.textContent = `#${item.mapId}`;
      body.appendChild(id);
    }
    button.appendChild(body);

    button.addEventListener("click", () => openViewer(item, category));
    return button;
  }

  function renderGrid() {
    const category = currentCategory();
    const query = searchEl.value.trim().toLowerCase();
    visible = category.items.filter((item) => matches(item, query));
    /* 「全部」保持“先分类、再编号”的顺序；单个分类内部已按编号排好 */
    if (category.slug !== "all") visible.sort(byMapId);

    gridEl.textContent = "";
    const fragment = document.createDocumentFragment();
    visible.forEach((item) => fragment.appendChild(card(item, category)));
    gridEl.appendChild(fragment);

    const scope = category.slug === "all" ? "全部地图" : category.label;
    countEl.textContent = `${scope} · 共 ${visible.length} 张地图` +
      (query ? `（筛选自 ${category.items.length} 张）` : "，按地图 ID 升序");
    emptyEl.hidden = visible.length !== 0;
  }

  function openViewer(item, category) {
    viewerIndex = visible.indexOf(item);
    if (viewerIndex < 0) viewerIndex = 0;
    showViewerAt(viewerIndex, category);
    viewer.hidden = false;
    document.body.classList.add("maps-viewer-open");
    viewerClose.focus();
  }

  function showViewerAt(index, category) {
    const item = visible[index];
    if (!item) return;
    viewerIndex = index;
    viewerImg.src = fullUrl(item.slug || category.slug, item.file);
    viewerImg.alt = `${item.title} 地图`;
    const parts = [`${item.title}`];
    if (item.mapId !== null && item.mapId !== undefined) parts.push(`地图 ID ${item.mapId}`);
    const live = liveFor(item);
    if (live.characters > 0) parts.push(`角色 ${live.characters} · 玩家 ${live.players}`);
    parts.push(`${index + 1} / ${visible.length}`);
    viewerCaption.textContent = parts.join(" · ");
    const multiple = visible.length > 1;
    viewerPrev.hidden = !multiple;
    viewerNext.hidden = !multiple;
  }

  function closeViewer() {
    viewer.hidden = true;
    viewerImg.removeAttribute("src");
    document.body.classList.remove("maps-viewer-open");
  }

  function step(delta) {
    if (!visible.length) return;
    const category = currentCategory();
    const next = (viewerIndex + delta + visible.length) % visible.length;
    showViewerAt(next, category);
  }

  searchEl.addEventListener("input", renderGrid);
  viewerClose.addEventListener("click", closeViewer);
  viewerPrev.addEventListener("click", () => step(-1));
  viewerNext.addEventListener("click", () => step(1));
  viewer.addEventListener("click", (event) => {
    if (event.target === viewer) closeViewer();
  });
  document.addEventListener("keydown", (event) => {
    if (viewer.hidden) return;
    if (event.key === "Escape") closeViewer();
    if (event.key === "ArrowLeft") step(-1);
    if (event.key === "ArrowRight") step(1);
  });

  function applyOnline() {
    if (!manifest) return;
    renderTabs();
    renderGrid();
  }

  function loadOnline() {
    fetch(ONLINE_URL, { credentials: "same-origin", cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        onlineByMap = (data && data.maps) || {};
        onlineContinents = (data && data.continents) || {};
        onlineTotals = {
          characters: (data && data.total_characters) || 0,
          players: (data && data.total_players) || 0,
        };
        const summary = document.getElementById("mapsTotal");
        if (summary) {
          summary.textContent = `当前全服在线：${onlineTotals.characters} 个角色 · ${onlineTotals.players} 名玩家`;
          summary.hidden = false;
        }
        applyOnline();
      })
      .catch(() => { /* 在线数据失败不影响地图浏览 */ });
    setTimeout(loadOnline, 60000);
  }

  fetch(MANIFEST_URL, { credentials: "same-origin", cache: "no-cache" })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((data) => {
      if (!data || !Array.isArray(data.categories) || !data.categories.length) {
        throw new Error("manifest empty");
      }
      manifest = data;
      /* 每个条目记住自己的分类目录，便于「全部」列表取图 */
      const all = [];
      manifest.categories.forEach((category) => {
        category.items.sort(byMapId);
        category.items.forEach((item) => {
          /* 清单里显式给出的分类目录优先（副本/战场/场景共用 other 目录） */
          item.slug = item.slug || category.slug;
          item.categoryLabel = category.label;
          all.push(item);
        });
      });
      /* 不整体排序：保持 总览 → 东部王国 → 卡利姆多 → … 的分类顺序 */
      categories = [{ slug: "all", label: "全部", items: all }]
        .concat(manifest.categories);
      activeSlug = "all";
      renderTabs();
      renderGrid();
      loadOnline();
    })
    .catch(() => {
      countEl.textContent = "地图数据加载失败，请稍后重试。";
      emptyEl.hidden = true;
    });
})();
