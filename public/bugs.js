/* BUG 反馈页：提交、公开议题列表与留言 */
(() => {
  "use strict";

  const form = document.getElementById("bugForm");
  const STATUS_LABEL = {
    pending: "待处理", in_progress: "处理中", fixed: "已修复",
    wontfix: "无法复现", closed: "已关闭",
  };
  const CATEGORY_LABEL = {
    quest: "任务", dungeon: "副本 / 团本", class: "职业 / 技能", item: "物品 / 装备",
    npc: "NPC / 怪物", store: "商城 / 充值", client: "客户端 / 界面", other: "其他",
  };

  const message = document.getElementById("message");
  const fileInput = document.getElementById("image");
  const preview = document.getElementById("imagePreview");
  const loginHint = document.getElementById("loginHint");
  const list = document.getElementById("issueList");
  const listEmpty = document.getElementById("issueEmpty");
  const search = document.getElementById("bugSearch");
  const filters = document.getElementById("bugFilters");
  let imageData = "";
  let me = null;
  let bugs = [];
  let route = readRoute();
  let page = 1;
  const PAGE_SIZE = 20;

  const MAX_SIDE = 1600;
  const MAX_BYTES = 1.8 * 1024 * 1024;

  function notify(text, ok = false) {
    if (!message) return;
    message.textContent = text;
    message.hidden = !text;
    message.classList.toggle("ok", !!ok);
  }

  function readRaw(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("读取失败"));
      reader.onload = () => resolve(reader.result);
      reader.readAsDataURL(file);
    });
  }

  async function shrink(file) {
    // 小图直接原样上传，避免个别浏览器 canvas 解码失败
    if (file.size <= 2 * 1024 * 1024 && /^image\/(png|jpeg|webp)$/.test(file.type)) {
      return await readRaw(file);
    }
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("读取失败"));
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          let { width, height } = img;
          const scale = Math.min(1, MAX_SIDE / Math.max(width, height));
          width = Math.round(width * scale);
          height = Math.round(height * scale);
          const canvas = document.createElement("canvas");
          canvas.width = width;
          canvas.height = height;
          canvas.getContext("2d").drawImage(img, 0, 0, width, height);
          let quality = 0.9;
          let out = canvas.toDataURL("image/jpeg", quality);
          while (out.length * 0.75 > MAX_BYTES && quality > 0.4) {
            quality -= 0.1;
            out = canvas.toDataURL("image/jpeg", quality);
          }
          resolve(out);
        };
        img.onerror = () => {
          // 解码失败时退回原图（服务端仍会校验格式与大小）
          readRaw(file).then(resolve).catch(reject);
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      if (response.status === 413) {
        data = { message: "截图太大，请压缩后再试（建议 2 MB 以内）。" };
      } else {
        data = { message: `请求失败（HTTP ${response.status}），请稍后再试。` };
      }
    }
    return { response, data };
  }

  function esc(text) {
    return String(text ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  async function loadMe() {
    try {
      const response = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
      if (response.ok) me = await response.json();
    } catch (error) {
      me = null;
    }
    if (loginHint) loginHint.hidden = !!me;
    fillCharacters();
  }

  function fillCharacters() {
    const select = document.getElementById("character");
    if (!select) return;
    select.textContent = "";
    const chars = (me && me.characters) || [];
    if (!chars.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = me ? "账号下没有角色" : "请先登录";
      select.appendChild(option);
      select.disabled = true;
      return;
    }
    select.disabled = false;
    chars.forEach((row, index) => {
      const option = document.createElement("option");
      option.value = row.name;
      option.textContent = `${row.name}（${row.level} 级）`;
      if (row.name === me.default_character || (!me.default_character && index === 0)) {
        option.selected = true;
      }
      select.appendChild(option);
    });
  }

  function readRoute() {
    const statusMatch = window.location.pathname.match(/^\/bugs\/status\/([^/]+)\/?$/);
    const status = statusMatch ? decodeURIComponent(statusMatch[1]) : "";
    if (Object.prototype.hasOwnProperty.call(STATUS_LABEL, status)) {
      return { mode: "status", status };
    }
    const idMatch = window.location.pathname.match(/^\/bugs\/([1-9][0-9]*)\/?$/);
    if (idMatch) return { mode: "id", id: Number(idMatch[1]) };
    return { mode: "all" };
  }

  function applyRoute() {
    route = readRoute();
    page = 1;
    const title = document.getElementById("issuesTitle");
    if (route.mode === "status") {
      const label = STATUS_LABEL[route.status];
      if (title) title.textContent = `公开议题 · ${label}`;
      document.title = `${label} · BUG 反馈 · GameIvy 魔兽世界`;
    } else if (route.mode === "id") {
      if (title) title.textContent = `公开议题 · #${route.id}`;
      document.title = `议题 #${route.id} · BUG 反馈 · GameIvy 魔兽世界`;
    } else {
      if (title) title.textContent = "公开议题";
      document.title = "BUG 反馈 · GameIvy 魔兽世界";
    }
    filters?.querySelectorAll(".bug-chip").forEach((chip) => {
      const active = route.mode === "status" && (chip.dataset.status || "") === route.status;
      chip.classList.toggle("active", active);
      chip.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function navigateTo(path) {
    if (window.location.pathname !== path) window.history.pushState(null, "", path);
    applyRoute();
    loadIssues();
  }

  function renderIssues() {
    if (!list) return;
    const keyword = (search ? search.value : "").trim().toLowerCase();
    const rows = bugs.filter((bug) => {
      if (!keyword) return true;
      const hay = `#${bug.id} ${bug.title} ${bug.character || ""} ${bug.detail || ""}`.toLowerCase();
      return hay.includes(keyword);
    });
    const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    if (page > pages) page = pages;
    const start = (page - 1) * PAGE_SIZE;
    const visible = rows.slice(start, start + PAGE_SIZE);
    list.textContent = "";
    visible.forEach((bug) => list.appendChild(issueCard(bug)));
    if (listEmpty) {
      listEmpty.textContent = route.mode === "id" && !bugs.length
        ? `未找到编号 #${route.id} 的议题，可能编号有误或尚未公开。`
        : "暂时没有符合条件的反馈。";
      listEmpty.hidden = rows.length !== 0;
    }
    renderPager(rows.length, pages);
  }

  function renderPager(total, pages) {
    const pager = document.getElementById("issuePager");
    if (!pager) return;
    pager.textContent = "";
    if (!total) return;
    const info = document.createElement("span");
    info.className = "issue-pager-info";
    info.textContent = `共 ${total} 条 · 第 ${page}/${pages} 页`;
    pager.appendChild(info);
    if (pages <= 1) return;
    const prev = document.createElement("button");
    prev.type = "button";
    prev.className = "bug-chip";
    prev.textContent = "上一页";
    prev.disabled = page <= 1;
    prev.addEventListener("click", () => { page -= 1; renderIssues(); });
    pager.appendChild(prev);
    for (let i = 1; i <= pages; i += 1) {
      if (pages > 7 && Math.abs(i - page) > 2 && i !== 1 && i !== pages) continue;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "bug-chip" + (i === page ? " active" : "");
      btn.textContent = String(i);
      btn.addEventListener("click", () => { page = i; renderIssues(); });
      pager.appendChild(btn);
    }
    const next = document.createElement("button");
    next.type = "button";
    next.className = "bug-chip";
    next.textContent = "下一页";
    next.disabled = page >= pages;
    next.addEventListener("click", () => { page += 1; renderIssues(); });
    pager.appendChild(next);
  }

  function issueCard(bug) {
    const card = document.createElement("article");
    const expanded = route.mode === "id" && route.id === bug.id;
    card.className = "issue-card" + (expanded ? " open" : "");

    const head = document.createElement("button");
    head.type = "button";
    head.className = "issue-head";
    head.innerHTML =
      `<span class="issue-id">#${bug.id}</span>` +
      `<span class="portal-badge ${esc(bug.status)}">${esc(STATUS_LABEL[bug.status] || bug.status)}</span>` +
      `<span class="issue-title">${esc(bug.title)}</span>` +
      `<span class="issue-meta">${esc(CATEGORY_LABEL[bug.category] || bug.category)} · ` +
      `${esc(bug.character || bug.username || "匿名")} · ${esc(bug.created_at)}` +
      `${bug.comment_count ? ` · 💬 ${bug.comment_count}` : ""}</span>`;

    const body = document.createElement("div");
    body.className = "issue-body";
    body.hidden = !expanded;
    body.innerHTML =
      `<p class="issue-detail">${esc(bug.detail).replace(/\n/g, "<br>")}</p>` +
      (bug.image_url && bug.can_see_image
        ? `<p><a class="issue-image-link" href="${esc(bug.image_url)}" target="_blank" rel="noopener">查看截图</a>` +
          `<span class="issue-hint">（截图仅提交者与管理员可见）</span></p>`
        : "") +
      (bug.admin_note ? `<p class="issue-note"><strong>管理员回复：</strong>${esc(bug.admin_note)}</p>` : "") +
      `<div class="issue-comments"></div>` +
      `<form class="issue-comment-form">
         <textarea class="portal-input" rows="2" maxlength="500" placeholder="补充信息 / 追问（2–500 字）"></textarea>
         <div class="issue-comment-row">
           <label class="issue-comment-file">附带截图（可选）
             <input type="file" accept="image/jpeg,image/png,image/webp">
           </label>
           <span class="issue-comment-msg"></span>
           <button class="portal-button" type="submit">留言</button>
         </div>
         <img class="issue-comment-preview" alt="截图预览" hidden>
       </form>`;

    const comments = body.querySelector(".issue-comments");
    if (!bug.comments.length) {
      comments.innerHTML = `<p class="issue-hint">还没有留言。</p>`;
    } else {
      comments.innerHTML = bug.comments.map((c) =>
        `<div class="issue-comment">
           <span class="issue-comment-who">${esc(c.character || c.username || "玩家")}</span>
           <span class="issue-comment-at">${esc(c.created_at)}</span>
           <p>${esc(c.body).replace(/\n/g, "<br>")}</p>
           ${c.image_url ? `<p><a class="issue-image-link" href="${esc(c.image_url)}" target="_blank" rel="noopener">查看截图</a></p>` : ""}
         </div>`).join("");
    }

    const commentForm = body.querySelector(".issue-comment-form");
    const commentMsg = body.querySelector(".issue-comment-msg");
    const commentFile = commentForm.querySelector("input[type=file]");
    const commentPreview = commentForm.querySelector(".issue-comment-preview");
    let commentImage = "";
    commentFile.addEventListener("change", async () => {
      const file = commentFile.files && commentFile.files[0];
      if (!file) {
        commentImage = "";
        if (commentPreview) commentPreview.hidden = true;
        return;
      }
      try {
        commentImage = await shrink(file);
        if (commentPreview) {
          commentPreview.src = commentImage;
          commentPreview.hidden = false;
        }
      } catch (error) {
        commentImage = "";
        commentMsg.textContent = "图片处理失败，请换一张。";
      }
    });
    if (!me) {
      commentForm.querySelector("textarea").disabled = true;
      commentForm.querySelector("button").disabled = true;
      commentMsg.textContent = "登录后可留言";
    } else if (!me.can_comment) {
      commentForm.querySelector("textarea").disabled = true;
      commentForm.querySelector("button").disabled = true;
      commentMsg.textContent = "需要 10 级以上角色才能留言";
    }

    commentForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const box = commentForm.querySelector("textarea");
      const button = commentForm.querySelector("button");
      const text = box.value.trim();
      if (text.length < 2) {
        commentMsg.textContent = "请至少写 2 个字。";
        return;
      }
      button.disabled = true;
      commentMsg.textContent = "提交中…";
      try {
        const { response, data } = await postJson("/api/bugs/comment", {
          bug_id: bug.id,
          body: text,
          character: me.default_character || "",
          image: commentImage,
        });
        if (response.status === 201) {
          box.value = "";
          commentImage = "";
          commentFile.value = "";
          if (commentPreview) commentPreview.hidden = true;
          commentMsg.textContent = "已留言";
          await loadIssues();
        } else {
          commentMsg.textContent = data.message || "留言失败";
        }
      } catch (error) {
        commentMsg.textContent = "网络错误，请稍后再试。";
      } finally {
        button.disabled = false;
      }
    });

    head.addEventListener("click", () => {
      body.hidden = !body.hidden;
      card.classList.toggle("open", !body.hidden);
    });

    card.appendChild(head);
    card.appendChild(body);
    return card;
  }

  async function loadIssues() {
    try {
      let query = "";
      if (route.mode === "id") query = `?id=${route.id}`;
      else if (route.mode === "status") query = `?status=${encodeURIComponent(route.status)}`;
      const response = await fetch(`/api/bugs/public${query}`, { cache: "no-store" });
      const data = await response.json();
      if (response.ok) {
        bugs = data.bugs || [];
        // 新后端已按编号查询；这里再兜底过滤，避免滚动部署期间旧接口返回整张列表。
        if (route.mode === "id") bugs = bugs.filter((bug) => bug.id === route.id);
        renderIssues();
      } else if (listEmpty) {
        bugs = [];
        list.textContent = "";
        renderPager(0, 1);
        listEmpty.textContent = data.message || "议题加载失败，请稍后再试。";
        listEmpty.hidden = false;
      }
    } catch (error) {
      /* 忽略 */
    }
  }

  if (filters) {
    filters.addEventListener("click", (event) => {
      const chip = event.target.closest(".bug-chip");
      if (!chip) return;
      const status = chip.dataset.status || "";
      navigateTo(status ? `/bugs/status/${status}` : "/bugs");
    });
  }
  window.addEventListener("popstate", () => {
    applyRoute();
    loadIssues();
  });
  if (search) search.addEventListener("input", () => { page = 1; renderIssues(); });

  fileInput?.addEventListener("change", async () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      imageData = "";
      if (preview) preview.hidden = true;
      return;
    }
    try {
      imageData = await shrink(file);
      if (preview) {
        preview.src = imageData;
        preview.hidden = false;
      }
    } catch (error) {
      imageData = "";
      if (preview) preview.hidden = true;
      notify("图片处理失败，可换一张试试。");
    }
  });

  function applySubmitPermission() {
    const button = document.getElementById("submit");
    if (!button) return;
    if (!me) {
      button.disabled = true;
      notify("登录后才能提交反馈与留言。");
      return;
    }
    if (!me.can_comment) {
      button.disabled = true;
      notify("提交反馈需要在游戏里有 10 级以上的角色。");
      return;
    }
    button.disabled = false;
  }

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!me) {
      notify("请先登录后再提交反馈。");
      return;
    }
    if (!me.can_comment) {
      notify("提交反馈需要在游戏里有 10 级以上的角色。");
      return;
    }
    const button = document.getElementById("submit");
    const category = document.getElementById("category").value;
    if (!category) {
      notify("请先选择问题分类。");
      return;
    }
    const title = document.getElementById("title").value.trim();
    const detail = document.getElementById("detail").value.trim();
    const character = document.getElementById("character").value.trim();
    const contact = document.getElementById("contact").value.trim();
    if (!character) {
      notify("请选择相关角色。");
      return;
    }
    if (title.length < 4) {
      notify("标题至少 4 个字。");
      return;
    }
    if (detail.length < 10) {
      notify("详细描述至少 10 个字，请写清复现步骤。");
      return;
    }
    button.disabled = true;
    notify("");
    try {
      const { response, data } = await postJson("/api/bugs", {
        category, title, detail, character, contact, image: imageData,
      });
      if (response.status === 201) {
        notify(`反馈已提交（编号 #${data.id}），已公开在下方列表。`, true);
        form.reset();
        fillCharacters();
        imageData = "";
        if (preview) preview.hidden = true;
        if (window.location.pathname !== `/bugs/${data.id}`) {
          window.history.pushState(null, "", `/bugs/${data.id}`);
          applyRoute();
        }
        await loadIssues();
      } else {
        notify(data.message || "提交失败，请稍后再试。");
      }
    } catch (error) {
      notify("网络错误，请稍后再试。");
    } finally {
      button.disabled = false;
    }
  });

  (async () => {
    applyRoute();
    await loadMe();
    applySubmitPermission();
    await loadIssues();
  })();
})();
