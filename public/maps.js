/* 世界地图页面逻辑
   版本清单位于 /assets/maps/versions.json，每个版本一个子目录（mop/、wotlk/…），
   各自带 full/、thumbs/ 与 maps.json。新增版本只要加目录并在 versions.json 登记即可。
   列表默认按地图 ID 升序；「全部」标签按分类顺序、组内按编号排列。 */
(() => {
  "use strict";

  /* 更新地图数据后改这里的版本号，用于绕过静态缓存 */
  const ASSET_VERSION = "20261211h";
  const MAPS_ROOT = "/assets/maps/";
  const REGISTRY_URL = `${MAPS_ROOT}versions.json?v=${ASSET_VERSION}`;
  const ONLINE_URL = "/api/maps/online";

  const tabsEl = document.getElementById("mapsTabs");
  const gridEl = document.getElementById("mapsGrid");
  const countEl = document.getElementById("mapsCount");
  const emptyEl = document.getElementById("mapsEmpty");
  const searchEl = document.getElementById("mapsSearch");
  const versionEl = document.getElementById("mapsVersions");
  const hintEl = document.getElementById("mapsHint");
  const totalEl = document.getElementById("mapsTotal");
  const questsEl = document.getElementById("mapsQuests");

  const viewer = document.getElementById("mapsViewer");
  const viewerImg = document.getElementById("mapsViewerImg");
  const viewerCaption = document.getElementById("mapsViewerCaption");
  const viewerClose = document.getElementById("mapsViewerClose");
  const viewerPrev = document.getElementById("mapsViewerPrev");
  const viewerNext = document.getElementById("mapsViewerNext");

  let versions = [];
  let defaultKey = "";
  let activeVersion = "";
  let categories = [];
  let activeSlug = "";
  let visible = [];
  let viewerIndex = -1;
  let activeDir = "";
  let onlineByMap = {};
  let questByMap = {};
  let onlineContinents = {};
  let onlineTotals = { characters: 0, players: 0 };
  let onlineTimer = 0;
  const cache = {};

  const currentVersion = () => versions.find((v) => v.key === activeVersion) || versions[0] || { live: false };

  const thumbUrl = (slug, file) =>
    `${MAPS_ROOT}${activeDir}thumbs/${slug}/${encodeURIComponent(file.replace(/\.png$/i, ".jpg"))}`;
  const fullUrl = (slug, file) =>
    `${MAPS_ROOT}${activeDir}full/${slug}/${encodeURIComponent(file)}`;

  const byMapId = (a, b) => {
    const left = a.mapId === null || a.mapId === undefined ? Number.MAX_SAFE_INTEGER : a.mapId;
    const right = b.mapId === null || b.mapId === undefined ? Number.MAX_SAFE_INTEGER : b.mapId;
    if (left !== right) return left - right;
    const fa = a.floor === null || a.floor === undefined ? 0 : a.floor;
    const fb = b.floor === null || b.floor === undefined ? 0 : b.floor;
    if (fa !== fb) return fa - fb;
    return a.title.localeCompare(b.title, "zh-CN");
  };

  function asArray(value) {
    if (value === null || value === undefined) return [];
    return Array.isArray(value) ? value : [value];
  }

  /* 在线角色数：仅 live 版本有数据 */
  function questCountFor(item) {
    const key = item.mapId !== null && item.mapId !== undefined ? String(item.mapId) : "";
    const value = Number(questByMap[key] || 0);
    return Number.isFinite(value) && value > 0 ? value : 0;
  }

  function liveFor(item) {
    if (!currentVersion().live) return { characters: 0, players: 0 };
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
    const hay = `${item.title} ${item.subtitle ?? ""} ${item.mapId ?? ""}`.toLowerCase();
    return hay.includes(query);
  }

  function currentCategory() {
    return categories.find((c) => c.slug === activeSlug) || categories[0];
  }

  function renderVersions() {
    if (!versionEl) return;
    versionEl.textContent = "";
    versions.forEach((version) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "maps-version";
      button.setAttribute("aria-pressed", String(version.key === activeVersion));
      button.innerHTML = `<span class="maps-version-label">${version.label}</span>` +
        `<span class="maps-version-short">${version.short}</span>`;
      button.addEventListener("click", () => {
        if (version.key === activeVersion) return;
        switchVersion(version.key);
      });
      versionEl.appendChild(button);
    });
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
    const label = item.subtitle ? `${item.title}（${item.subtitle}）` : item.title;
    button.setAttribute("aria-label", `${label} 地图，查看大图`);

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
    const quests = questCountFor(item);
    if (quests > 0) {
      const quest = document.createElement("span");
      quest.className = "map-card-quest";
      quest.textContent = `任务 ${quests}`;
      body.appendChild(quest);
    }
    button.appendChild(body);

    button.addEventListener("click", () => openViewer(item, category));
    return button;
  }

  function renderGrid() {
    const category = currentCategory();
    if (!category) return;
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
    const parts = [item.title];
    if (item.subtitle) parts.push(item.subtitle);
    const quests = questCountFor(item);
    if (quests > 0) parts.push(`任务 ${quests} 个`);
    if (item.floor) parts.push(`第 ${item.floor} 层`);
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

  function buildCategories(data) {
    const all = [];
    data.categories.forEach((category) => {
      category.items.sort(byMapId);
      category.items.forEach((item) => {
        item.slug = item.slug || category.slug;
        item.categoryLabel = category.label;
        all.push(item);
      });
    });
    categories = [{ slug: "all", label: "全部", items: all }].concat(data.categories);
  }

  function updateOnlineUi() {
    const version = currentVersion();
    if (hintEl) hintEl.textContent = version.hint || "";
    if (!version.live && totalEl) {
      totalEl.hidden = true;
      totalEl.textContent = "";
    }
  }

  function stopOnline() {
    if (onlineTimer) {
      clearTimeout(onlineTimer);
      onlineTimer = 0;
    }
    onlineByMap = {};
    onlineContinents = {};
    onlineTotals = { characters: 0, players: 0 };
  }

  function loadQuests() {
    fetch(`${MAPS_ROOT}quests.json?v=${ASSET_VERSION}`, { credentials: "same-origin", cache: "no-cache" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (!data) return;
        questByMap = data.by_map || {};
        renderQuestOverview(data);
        renderGrid();
      })
      .catch(() => { /* 任务数据失败不影响地图浏览 */ });
  }

  function renderQuestOverview(data) {
    if (!questsEl) return;
    const buckets = (data && data.buckets) || {};
    const order = ["东部王国", "卡利姆多", "外域", "诺森德", "大灾变", "潘达利亚", "经典副本/其他"];
    const chips = [`<span class="maps-quest-chip maps-quest-chip--total">世界任务 <strong>${Number(data.total || 0).toLocaleString()}</strong></span>`];
    order.forEach((name) => {
      const value = Number(buckets[name] || 0);
      if (!value) return;
      chips.push(`<span class="maps-quest-chip">${name} <strong>${value.toLocaleString()}</strong></span>`);
    });
    questsEl.innerHTML = chips.join("");
    questsEl.hidden = false;
  }

  function loadOnline() {
    if (!currentVersion().live) return;
    fetch(ONLINE_URL, { credentials: "same-origin", cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (!currentVersion().live) return;
        onlineByMap = (data && data.maps) || {};
        onlineContinents = (data && data.continents) || {};
        onlineTotals = {
          characters: (data && data.total_characters) || 0,
          players: (data && data.total_players) || 0,
        };
        if (totalEl) {
          totalEl.textContent =
            `当前全服在线：${onlineTotals.characters} 个角色 · ${onlineTotals.players} 名玩家`;
          totalEl.hidden = false;
        }
        renderTabs();
        renderGrid();
      })
      .catch(() => { /* 在线数据失败不影响地图浏览 */ });
    onlineTimer = setTimeout(loadOnline, 60000);
  }

  function render() {
    renderVersions();
    renderTabs();
    renderGrid();
    updateOnlineUi();
  }

  function loadVersion(key) {
    const version = versions.find((v) => v.key === key) || versions[0];
    if (!version) return Promise.resolve();
    activeVersion = version.key;
    activeDir = version.dir || "";
    activeSlug = "all";
    searchEl.value = "";

    const finish = (data) => {
      buildCategories(data);
      render();
      stopOnline();
      loadQuests();
      if (version.live) loadOnline();
    };

    if (cache[version.key]) {
      finish(cache[version.key]);
      return Promise.resolve();
    }

    countEl.textContent = "正在加载地图数据…";
    const manifestUrl = `${MAPS_ROOT}${version.manifest}?v=${ASSET_VERSION}`;
    return fetch(manifestUrl, { credentials: "same-origin", cache: "no-cache" })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (!data || !Array.isArray(data.categories) || !data.categories.length) {
          throw new Error("manifest empty");
        }
        cache[version.key] = data;
        finish(data);
      })
      .catch(() => {
        countEl.textContent = "地图数据加载失败，请稍后重试。";
        emptyEl.hidden = true;
      });
  }

  function switchVersion(key) {
    if (key === activeVersion) return;
    closeViewer();
    const url = new URL(window.location.href);
    if (key === defaultKey) url.searchParams.delete("v");
    else url.searchParams.set("v", key);
    window.history.replaceState(null, "", url.toString());
    try {
      window.localStorage.setItem("mapsVersion", key);
    } catch (error) { /* 隐私模式忽略 */ }
    loadVersion(key);
  }

  function initialVersion() {
    const fromUrl = new URL(window.location.href).searchParams.get("v");
    if (fromUrl && versions.some((v) => v.key === fromUrl)) return fromUrl;
    try {
      const saved = window.localStorage.getItem("mapsVersion");
      if (saved && versions.some((v) => v.key === saved)) return saved;
    } catch (error) { /* 忽略 */ }
    return defaultKey;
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

  fetch(REGISTRY_URL, { credentials: "same-origin", cache: "no-cache" })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((data) => {
      if (!data || !Array.isArray(data.versions) || !data.versions.length) {
        throw new Error("registry empty");
      }
      versions = data.versions;
      defaultKey = data.default || versions[0].key;
      return loadVersion(initialVersion());
    })
    .catch(() => {
      countEl.textContent = "地图版本清单加载失败，请稍后重试。";
      emptyEl.hidden = true;
    });
})();
