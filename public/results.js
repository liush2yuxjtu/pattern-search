(() => {
  const App = window.SewProofApp;
  const FeatureTags = window.SewProofFeatureTags;
  const PINNED_COUNT = 6;
  const state = {
    querySpu: null,
    uploadedBase64: null,
    uploadedName: null,
    activeView: "design",
    catalogAxes: [],
    sourcePillars: {},
    catalogBuckets: new Map(),
    drawerBrowserState: { activePillar: "statistical_jev", query: "", showZero: false },
    initialRecommendations: [],
    result: null,
    baseResult: null,
    activeBuckets: [],
    focusRevision: 0,
    selectedSpu: null,
    busy: false,
  };

  const form = document.getElementById("search-form");
  const pill = document.getElementById("search-pill");
  const textInput = document.getElementById("query-text");
  const fileInput = document.getElementById("file-input");
  const lensBtn = document.getElementById("lens-btn");
  const chip = document.getElementById("query-chip");
  const chipImg = document.getElementById("query-chip-img");
  const chipClear = document.getElementById("query-chip-clear");
  const exportMdBtn = document.getElementById("export-md-btn");
  const viewTabs = document.getElementById("view-tabs");
  const statsEl = document.getElementById("g-stats");
  const ribbonEl = document.getElementById("semantic-ribbon");
  const pinnedEl = document.getElementById("pinned-filters");
  const moreBtn = document.getElementById("more-filters");
  const overflowEl = document.getElementById("overflow-filters");
  const agentHcBar = document.getElementById("agent-hc-bar");
  const drawerEl = document.getElementById("filter-drawer");
  const drawerGroups = document.getElementById("filter-drawer-groups");
  const warningEl = document.getElementById("feature-warning");
  const workspaceEl = document.getElementById("workspace");
  const loadingGrid = document.getElementById("loading-grid");
  const imgGrid = document.getElementById("img-grid");
  const panelEl = document.getElementById("preview-panel");
  const panelSpu = document.getElementById("panel-spu");
  const panelSpuRow = document.getElementById("panel-spu-row");
  const panelClose = document.getElementById("panel-close");
  const panelStage = document.getElementById("panel-stage");
  const panelTags = document.getElementById("panel-tags");
  const panelActions = document.getElementById("panel-actions");
  const panelHandoff = document.getElementById("panel-handoff");
  const handoffBanner = document.getElementById("handoff-banner");
  const quickPresetsBox = document.getElementById("quick-presets");

  function setChip(url) {
    if (url) {
      chipImg.src = url;
      chip.classList.remove("hidden");
    } else {
      chipImg.removeAttribute("src");
      chip.classList.add("hidden");
    }
  }

  function clearImage() {
    state.uploadedBase64 = null;
    state.uploadedName = null;
    state.querySpu = null;
    fileInput.value = "";
    setChip(null);
  }

  async function handleFile(file, autoSearch) {
    try {
      const { dataUrl, name } = await App.readImageAsDataUrl(file);
      state.uploadedBase64 = dataUrl;
      state.uploadedName = name;
      state.querySpu = null;
      setChip(dataUrl);
      if (autoSearch) {
        executeSearch("track_b_hybrid");
      }
    } catch (_) {
      App.toast("请上传 JPG、PNG 或 WebP 格式的设计图");
    }
  }

  function setDrawerOpen(open) {
    moreBtn.setAttribute("aria-expanded", String(open));
    drawerEl.setAttribute("aria-hidden", String(!open));
    drawerEl.inert = !open;
    drawerEl.classList.toggle("open", open);
  }

  function restoreActiveBuckets(result) {
    return Object.entries(result?.focus_features || {})
      .filter(([key, active]) => active && key.startsWith("bucket:"))
      .map(([key]) => key.slice(7))
      .filter((id) => state.catalogBuckets.has(id));
  }

  function renderSemanticRibbon(res) {
    const recommendations = res?.top_relevant_buckets || state.initialRecommendations;
    const ids = [
      ...state.activeBuckets,
      ...recommendations.map(({ bucket_id }) => bucket_id),
      ...state.catalogBuckets.keys(),
    ];
    const pinned = new Set([...new Set(ids)].filter((id) => state.catalogBuckets.has(id)).slice(0, PINNED_COUNT));
    const active = new Set(state.activeBuckets);
    const focused = document.activeElement;
    const focusedBucket = focused && focused.dataset ? focused.dataset.bucketId : null;
    const drawerWasFocused = Boolean(focused && drawerEl.contains(focused));
    const allWasFocused = Boolean(focused && focused.id === "clear-filters");

    function makeBucketTag(bucket, opts) {
      const button = FeatureTags.createTag(bucket, {
        ...(opts || {}),
        count: res?.bucket_counts?.[bucket.bucket_id] ?? bucket.corpus_count,
        active: active.has(bucket.bucket_id),
      });
      button.addEventListener("click", () => toggleBucket(bucket));
      return button;
    }

    const allButton = document.createElement("button");
    allButton.type = "button";
    allButton.id = "clear-filters";
    allButton.className = "feature-tag";
    allButton.setAttribute("aria-pressed", String(!active.size));
    allButton.innerHTML = FeatureTags.markup("all", "全部");
    allButton.addEventListener("click", () => {
      if (state.busy || !state.activeBuckets.length) return;
      state.activeBuckets = [];
      refreshFocusResults();
    });
    pinnedEl.replaceChildren(allButton, ...[...pinned].map((id) => makeBucketTag(state.catalogBuckets.get(id))));
    const remaining = state.catalogBuckets.size - pinned.size;
    moreBtn.innerHTML = FeatureTags.markup("more", `更多筛选 (+${remaining})`);
    FeatureTags.renderSourceBrowser(drawerGroups, {
      axes: state.catalogAxes,
      sourcePillars: state.sourcePillars,
      include: (bucket) => !pinned.has(bucket.bucket_id),
      createTagForBucket: makeBucketTag,
      browserState: state.drawerBrowserState,
    });
    ribbonEl.classList.remove("hidden");
    renderAgentHcBar(res);

    const overflow = state.activeBuckets.filter((id) => !pinned.has(id));
    const badges = overflow.map((id) => {
      const bucket = state.catalogBuckets.get(id);
      const badge = document.createElement("button");
      badge.type = "button";
      badge.className = "overflow-filter";
      badge.dataset.axis = bucket.axis_id;
      badge.dataset.bucketId = id;
      badge.textContent = `${bucket.short_label_zh} ×`;
      badge.setAttribute("aria-label", `取消${bucket.short_label_zh}`);
      badge.addEventListener("click", () => toggleBucket(bucket));
      return badge;
    });
    overflowEl.replaceChildren(...badges);
    overflowEl.classList.toggle("hidden", !badges.length);
    const warn = !active.size && (res?.no_close_match || res?.expected_garment?.in_tops_corpus_scope === false);
    warningEl.classList.toggle("hidden", !warn);

    if (allWasFocused) allButton.focus({ preventScroll: true });
    if (focusedBucket) {
      const selector = `[data-bucket-id="${CSS.escape(focusedBucket)}"]`;
      const replacement = pinnedEl.querySelector(selector)
        || (drawerWasFocused && !drawerEl.inert ? drawerGroups.querySelector(selector) : overflowEl.querySelector(selector));
      (replacement || moreBtn).focus({ preventScroll: true });
    }
    syncPresetHighlight();
  }

  function syncPresetHighlight() {
    if (!quickPresetsBox) return;
    const currentKey = [...state.activeBuckets].sort().join(",");
    for (const chipBtn of quickPresetsBox.querySelectorAll("[data-buckets]")) {
      const presetKey = String(chipBtn.dataset.buckets || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
        .sort()
        .join(",");
      const isActive = Boolean(currentKey && currentKey === presetKey);
      chipBtn.classList.toggle("is-active", isActive);
      chipBtn.setAttribute("aria-pressed", String(isActive));
    }
  }

  function applyQuickPreset(bucketIds) {
    if (state.busy) return;
    const valid = bucketIds.filter((id) => state.catalogBuckets.has(id));
    if (!valid.length) return;
    state.activeBuckets = valid;
    const nextUrl = new URL(window.location.href);
    nextUrl.searchParams.delete("bucket");
    nextUrl.searchParams.delete("sample");
    for (const id of valid) nextUrl.searchParams.append("bucket", id);
    window.history.replaceState({}, "", nextUrl.pathname + nextUrl.search);
    refreshFocusResults();
  }

  function hydrateQuickPresets(presets) {
    if (!quickPresetsBox) return;
    const list = Array.isArray(presets) && presets.length
      ? presets
      : Array.from(quickPresetsBox.querySelectorAll("[data-buckets]")).map((el) => ({
          id: el.dataset.preset || "",
          label: el.textContent.trim(),
          hint: el.title || "",
          buckets: String(el.dataset.buckets || "").split(",").map((s) => s.trim()).filter(Boolean),
          matched_count: null,
        }));
    const label = document.createElement("span");
    label.className = "quick-presets-label";
    label.textContent = "快捷预设";
    const nodes = [label];
    for (const preset of list) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "quick-preset-chip";
      btn.dataset.preset = preset.id;
      btn.dataset.buckets = (preset.buckets || []).join(",");
      btn.setAttribute("aria-pressed", "false");
      btn.title = preset.hint || preset.label;
      btn.innerHTML = `<span>${App.escapeHtml(preset.label)}</span>` +
        (typeof preset.matched_count === "number"
          ? `<span class="quick-preset-count">${preset.matched_count}</span>`
          : "");
      btn.addEventListener("click", () => applyQuickPreset(preset.buckets || []));
      nodes.push(btn);
    }
    quickPresetsBox.replaceChildren(...nodes);
    syncPresetHighlight();
  }

  function matchOfflineBucketsForQuery(queryText) {
    const q = String(queryText || "").trim().toLowerCase();
    if (!q) return [];
    const synonyms = [
      ["半高领", "t1_neck_stand"],
      ["立领", "t1_neck_stand"],
      ["高领", "t1_neck_stand"],
      ["圆领", "t1_neck_crew"],
      ["v领", "t1_neck_v"],
      ["翻领", "t1_neck_turn_down"],
      ["一字领", "t1_neck_bardot"],
      ["一字露肩", "t1_neck_bardot"],
      ["船领", "exp_neck_N04"],
      ["心形领", "exp_neck_N08"],
      ["无袖", "t1_sleeve_none"],
      ["背心", "t1_sleeve_none"],
      ["短袖", "t1_sleeve_short"],
      ["七分袖", "t1_sleeve_mid"],
      ["中袖", "t1_sleeve_mid"],
      ["造型长袖", "t1_sleeve_wrist_shaped"],
      ["长袖", "t1_sleeve_wrist"],
      ["斜肩", "t1_m_asym"],
      ["露肩", "t1_m_cutout"],
      ["抽褶", "t1_m_ruche_twist"],
      ["针织", "exp_mat_knit"],
      ["梭织", "exp_mat_woven"],
      ["弹力", "exp_fit_neg_stretch"],
      ["领襟", "t2_err_collar_placket"],
    ];
    const picked = [];
    const usedSingleAxes = new Set();
    for (const [kw, bid] of synonyms) {
      if (!q.includes(kw)) continue;
      const bucket = state.catalogBuckets.get(bid);
      if (!bucket || bucket.corpus_count <= 0) continue;
      if (bucket.axis_mode === "single") {
        if (usedSingleAxes.has(bucket.axis_id)) continue;
        usedSingleAxes.add(bucket.axis_id);
      }
      if (!picked.includes(bid)) picked.push(bid);
    }
    if (!picked.length) {
      for (const bucket of state.catalogBuckets.values()) {
        if (bucket.corpus_count <= 0) continue;
        const lbl = (bucket.short_label_zh || "").toLowerCase();
        if (lbl.length >= 2 && q.includes(lbl)) {
          if (bucket.axis_mode === "single" && usedSingleAxes.has(bucket.axis_id)) continue;
          if (bucket.axis_mode === "single") usedSingleAxes.add(bucket.axis_id);
          picked.push(bucket.bucket_id);
        }
      }
    }
    return picked;
  }

  function renderAgentHcBar(res) {
    if (!agentHcBar) return;
    const hc = res?.agent_high_confidence_tags;
    const confirmed = hc?.confirmed_tags || [];
    if (!hc || !confirmed.length) {
      agentHcBar.classList.add("hidden");
      agentHcBar.innerHTML = "";
      return;
    }

    const title = document.createElement("span");
    title.className = "agent-hc-title";
    title.innerHTML = '<span class="agent-hc-dot"></span><span>Luna 高置信</span>';
    title.title = `高置信闸门 ${hc.gate_profile || "G2_balanced_strict"} · 仅返回高置信标签，中低置信已自动拦截`;

    const groups = document.createElement("div");
    groups.className = "agent-hc-groups";

    const ordered = [
      ...(hc.by_source?.statistical_jev || []),
      ...(hc.by_source?.expert_v1 || []),
      ...(hc.by_source?.clo3d_pitfall || []),
    ];
    for (const tag of ordered.slice(0, 14)) {
      const bucket = state.catalogBuckets.get(tag.tag_id);
      const pillBtn = document.createElement(bucket ? "button" : "span");
      if (bucket) pillBtn.type = "button";
      pillBtn.className = "agent-hc-pill" + (bucket ? "" : " is-static");
      pillBtn.dataset.pillar = tag.source_pillar || "statistical_jev";
      const pct = Math.round(Number(tag.confidence || 0) * 100);
      const code = tag.v1_code ? `${tag.v1_code} ` : "";
      pillBtn.innerHTML = `<span class="agent-hc-src">${App.escapeHtml(tag.source_badge_zh || tag.source_label_zh || "")}</span>`
        + `<span>${App.escapeHtml(code + (tag.label_zh || tag.tag_id))}</span>`
        + `<span class="agent-hc-prob">${pct}%</span>`;
      const marginTxt = typeof tag.margin === "number" ? ` · 差值 ${(tag.margin * 100).toFixed(0)}%` : "";
      pillBtn.title = `[${tag.source_label_zh || ""}] ${tag.full_label_zh || tag.label_zh}\n置信度 ${pct}%${marginTxt} · 证据 ${tag.evidence_source || "luna_decision"}`;
      if (bucket) {
        pillBtn.addEventListener("click", () => toggleBucket(bucket));
      }
      groups.appendChild(pillBtn);
    }

    const omitted = document.createElement("span");
    omitted.className = "agent-hc-omitted";
    const omittedCnt = Number(hc.omitted_medium_low_count || 0);
    omitted.textContent = omittedCnt > 0 ? `已拦截 ${omittedCnt} 项中低置信` : "全项高置信";

    agentHcBar.replaceChildren(title, groups, omitted);
    agentHcBar.classList.remove("hidden");
  }

  function toggleBucket(bucket) {
    if (state.busy) return;
    const id = bucket.bucket_id;
    if (state.activeBuckets.includes(id)) {
      state.activeBuckets = state.activeBuckets.filter((selected) => selected !== id);
    } else {
      if (bucket.axis_mode === "single") {
        state.activeBuckets = state.activeBuckets.filter((selected) =>
          state.catalogBuckets.get(selected).axis_id !== bucket.axis_id);
      }
      state.activeBuckets.push(id);
    }
    return refreshFocusResults();
  }

  async function refreshFocusResults() {
    const revision = ++state.focusRevision;
    const base = state.baseResult;
    if (!state.activeBuckets.length && base?.top_relevant_buckets) {
      renderResult(base);
      return;
    }
    renderSemanticRibbon(state.result);
    statsEl.textContent = "正在按所选特征匹配纸样…";
    try {
      const resp = await fetch("/api/search-by-feature", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_garment: base?.expected_garment || null,
          query: base?.query || null,
          reference_spus: (base?.top_k || []).map(({ spu }) => spu),
          focus_features: Object.fromEntries(state.activeBuckets.map((id) => ["bucket:" + id, true])),
          top_k: 12,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || "特征检索失败");
      if (revision === state.focusRevision) renderResult(data);
    } catch (err) {
      if (revision !== state.focusRevision) return;
      state.activeBuckets = restoreActiveBuckets(state.result);
      if (state.result) renderResult(state.result);
      else {
        renderSemanticRibbon(null);
        statsEl.textContent = "筛选未完成";
      }
      App.toast(err.message || "特征检索暂不可用");
    }
  }

  function renderGrid() {
    imgGrid.innerHTML = "";
    const hits = (state.result && state.result.top_k) || [];
    if (!hits.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state-card";
      empty.innerHTML = `
        <div class="empty-state-title">暂无符合当前筛选条件的纸样</div>
        <div class="empty-state-sub">可以清除筛选条件查看全部版型，或点击上方「快捷预设」直接匹配本地工厂样版。</div>
        <div class="empty-state-actions">
          <button type="button" class="g-btn primary" data-empty-reset>清除筛选并查看全部</button>
          <a class="g-btn" href="/">返回首页</a>
        </div>
      `;
      const resetBtn = empty.querySelector("[data-empty-reset]");
      if (resetBtn) {
        resetBtn.addEventListener("click", () => {
          state.activeBuckets = [];
          refreshFocusResults();
        });
      }
      imgGrid.appendChild(empty);
      return;
    }
    for (const hit of hits) {
      const tile = document.createElement("article");
      tile.className = "img-tile" + (state.selectedSpu === hit.spu ? " selected" : "");

      const frame = document.createElement("div");
      frame.className = "img-tile-frame";
      const views = App.factoryViews(hit);
      const initIdx = Math.max(0, views.findIndex((v) => v.key === state.activeView));
      App.mountFilmstripGlide(frame, views, {
        initialIndex: initIdx,
        slideWidthRatio: 1,
        gap: 10,
        resetOnLeave: true,
        wheel: false,
      });

      const rankBadge = document.createElement("span");
      rankBadge.className = "tile-rank" + (hit.rank === 1 ? " top1" : "");
      rankBadge.textContent = `第 ${hit.rank} 推荐`;
      rankBadge.style.zIndex = "7";
      frame.appendChild(rankBadge);
      tile.appendChild(frame);

      const meta = document.createElement("div");
      meta.className = "tile-meta";
      meta.innerHTML = `
        <span class="tile-title" title="${App.escapeHtml(hit.title || hit.spu)}">${App.escapeHtml(hit.title || (hit.tags || []).join(" · "))}</span>
        <span class="tile-meta-right">
          <button type="button" class="tile-copy-spu" data-copy-spu="${App.escapeHtml(hit.spu)}" title="复制款号 ${App.escapeHtml(hit.spu)}">${App.escapeHtml(hit.spu)}</button>
          <a class="tile-detail" href="/static/garment.html?spu=${encodeURIComponent(hit.spu)}"
             aria-label="查看 ${App.escapeHtml(hit.title || hit.spu)} 详情">详情</a>
        </span>
      `;
      const copyBtn = meta.querySelector("[data-copy-spu]");
      if (copyBtn) {
        copyBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          App.copyText(hit.spu, `已复制 SPU：${hit.spu}`);
        });
      }
      tile.appendChild(meta);

      tile.addEventListener("click", (event) => {
        if (!event.target.closest("a") && !event.target.closest("button")) selectHit(hit);
      });
      imgGrid.appendChild(tile);
    }
  }

  function selectHit(hit) {
    state.selectedSpu = hit.spu;
    workspaceEl.classList.add("with-panel");
    panelEl.classList.remove("hidden");
    renderGrid();

    panelSpu.textContent = hit.title || (hit.tags || []).join(" · ");
    if (panelSpuRow) {
      panelSpuRow.innerHTML = "";
      const code = document.createElement("code");
      code.className = "panel-spu-code";
      code.textContent = hit.spu;

      const copySpuBtn = document.createElement("button");
      copySpuBtn.type = "button";
      copySpuBtn.className = "p-mini-btn";
      copySpuBtn.textContent = "复制 SPU";
      copySpuBtn.addEventListener("click", () => App.copyText(hit.spu, `已复制 SPU：${hit.spu}`));

      const copyMcpBtn = document.createElement("button");
      copyMcpBtn.type = "button";
      copyMcpBtn.className = "p-mini-btn";
      copyMcpBtn.textContent = "复制 MCP 调用";
      copyMcpBtn.addEventListener("click", () => {
        App.copyText(
          App.buildMcpCallSnippet("pattern_search_get_garment", { spu: hit.spu }),
          `已复制 ${hit.spu} 的 MCP 调用 JSON`
        );
      });

      panelSpuRow.append(code, copySpuBtn, copyMcpBtn);
    }
    panelTags.textContent = (hit.tags || []).join(" · ") + (hit.block_count ? ` · ${hit.block_count} 片裁片` : "");

    const views = App.factoryViews(hit);
    const designView = views.find((v) => v.key === "design");
    const finishedView = views.find((v) => v.key === "finished");
    const dxfView = views.find((v) => v.key === "dxf");
    if (designView && finishedView && dxfView) {
      panelStage.classList.remove("film-host");
      const ordered =
        state.activeView === "finished"
          ? [finishedView, designView, dxfView]
          : state.activeView === "dxf"
            ? [dxfView, designView, finishedView]
            : [designView, finishedView, dxfView];
      panelStage.innerHTML = `
        <div class="panel-triptych">
          ${ordered.map((v, idx) => `
            <a class="panel-triptych-cell ${idx === 0 ? "is-main" : ""} ${v.key === "dxf" ? "is-dxf is-contain" : v.contain ? "is-contain" : ""}"
               href="${v.url}" target="_blank" rel="noopener" title="${App.escapeHtml(v.label)}">
              <img src="${v.url}" alt="${App.escapeHtml(v.label)}" decoding="async" />
              <span class="panel-triptych-cap">${App.escapeHtml(v.label)}</span>
            </a>
          `).join("")}
        </div>
      `;
    } else {
      const initIdx = Math.max(0, views.findIndex((v) => v.key === state.activeView));
      App.mountFilmstripGlide(panelStage, views, {
        initialIndex: initIdx,
        slideWidthRatio: 0.76,
        gap: 12,
        resetOnLeave: false,
        wheel: true,
      });
    }

    panelActions.innerHTML = "";
    const detailLink = document.createElement("a");
    detailLink.className = "p-action visit";
    detailLink.href = `/static/garment.html?spu=${encodeURIComponent(hit.spu)}`;
    detailLink.textContent = "查看详情 ↗";
    panelActions.appendChild(detailLink);

    if (hit.urls.dl_factory_dxf) panelActions.appendChild(makePanelDl("下载 DXF", hit.urls.dl_factory_dxf));

    if (panelHandoff) {
      const handoff = App.buildDownstreamHandoffUrls(hit.spu);
      panelHandoff.innerHTML = `
        <div class="panel-handoff-links">
          <a class="p-action handoff" href="${handoff.bot1}" target="_blank" rel="noopener" title="送往 Bot 1 2D 打版 (:8904)" aria-label="送往 Bot 1 2D 打版 (:8904)">→ 04 2D版</a>
          <a class="p-action handoff-accent" href="${handoff.orchestrator}" target="_blank" rel="noopener" title="送往六阶段编排 (:8906)" aria-label="送往六阶段编排 (:8906)">→ 06 总控</a>
        </div>
      `;
    }
  }

  function makePanelDl(label, href) {
    const a = document.createElement("a");
    a.className = "p-action";
    a.href = href;
    a.textContent = label;
    a.setAttribute("download", "");
    return a;
  }

  function closePanel() {
    state.selectedSpu = null;
    workspaceEl.classList.remove("with-panel");
    panelEl.classList.add("hidden");
    renderGrid();
  }

  function renderResult(res) {
    state.result = res;
    App.saveResult(res, state.baseResult === res ? null : state.baseResult);
    renderSemanticRibbon(res);

    const hits = res.top_k || [];
    exportMdBtn.classList.toggle("hidden", !hits.length);
    if (res.source_mode === "feature_index") {
      const totalMatched = typeof res.matched_count === "number" ? res.matched_count : hits.length;
      statsEl.textContent = totalMatched
        ? `${state.activeBuckets.length ? "匹配" : "版型库共"} ${totalMatched} 款 · 展示 ${hits.length} 款`
        : "暂无同时符合的纸样";
    } else {
      statsEl.textContent = res.no_close_match
        ? "未找到相关版型"
        : `为你找到 ${hits.length} 款相关纸样`;
    }

    if (hits.length > 0) {
      selectHit(hits.find((hit) => hit.spu === state.selectedSpu) || hits[0]);
    } else {
      closePanel();
    }
  }

  function setSearchResult(result) {
    state.baseResult = result;
    state.activeBuckets = [];
    setDrawerOpen(false);
    renderResult(result);
  }

  async function executeSearch(track) {
    if (state.busy) return;
    const queryText = textInput.value.trim();
    if (!queryText && !state.uploadedBase64 && !state.querySpu) {
      App.toast("请先输入款式描述，或上传一张设计图");
      return;
    }

    state.busy = true;
    state.focusRevision += 1;
    loadingGrid.classList.remove("hidden");
    imgGrid.classList.add("hidden");
    closePanel();
    statsEl.textContent = "正在分析设计图并匹配相似纸样，请稍候…";

    try {
      const payload = {
        query_text: queryText || null,
        query_spu: state.uploadedBase64 ? null : state.querySpu,
        image_base64: state.uploadedBase64,
        image_name: state.uploadedName,
        track: track || "track_b_hybrid",
        features_only: false,
        top_k: 6,
      };
      let data;
      try {
        data = await App.runLiveSearch(payload);
      } catch (firstErr) {
        statsEl.textContent = "网关轻微波动，正在自动重试匹配…";
        await new Promise((r) => setTimeout(r, 900));
        data = await App.runLiveSearch(payload);
      }
      setSearchResult(data);
    } catch (err) {
      const msg = (err && err.message) || "检索暂时超时，请点击重试";
      App.toast(msg);
      statsEl.textContent = "检索未完成";
      renderSemanticRibbon(state.result || {});
      imgGrid.innerHTML = `
        <div class="error-state-card">
          <div class="empty-state-title">在线 AI 网关暂不可用，本次搜版未完成</div>
          <div class="empty-state-sub">可点击下方按钮重试，或使用上方「快捷预设」与 12 轴工艺标签进行本地零 LLM 离线检索。</div>
          <div class="empty-state-actions">
            <button type="button" id="retry-search-btn" class="g-btn primary">重新匹配</button>
            <button type="button" id="offline-fallback-btn" class="g-btn">浏览全部本地版型</button>
          </div>
        </div>
      `;
      const retryBtn = document.getElementById("retry-search-btn");
      if (retryBtn) retryBtn.addEventListener("click", () => executeSearch(track || "track_b_hybrid"));
      const fallbackBtn = document.getElementById("offline-fallback-btn");
      if (fallbackBtn) {
        fallbackBtn.addEventListener("click", () => {
          state.activeBuckets = [];
          refreshFocusResults();
        });
      }
    } finally {
      state.busy = false;
      loadingGrid.classList.add("hidden");
      imgGrid.classList.remove("hidden");
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    executeSearch("track_b_hybrid");
  });

  lensBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files[0]) handleFile(e.target.files[0], true);
  });
  chipClear.addEventListener("click", clearImage);
  panelClose.addEventListener("click", closePanel);
  moreBtn.addEventListener("click", () => setDrawerOpen(drawerEl.inert));
  drawerEl.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    setDrawerOpen(false);
    moreBtn.focus();
  });
  exportMdBtn.addEventListener("click", () => App.downloadBrief(state.result).catch((e) => App.toast(e.message)));

  document.getElementById("visual-search-btn").addEventListener("click", () => {
    executeSearch("track_a_visual_gt");
  });
  const tabs = Array.from(viewTabs.querySelectorAll("[data-view]"));
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      state.activeView = tab.dataset.view;
      for (const button of tabs) {
        button.classList.toggle("active", button === tab);
        button.setAttribute("aria-pressed", String(button === tab));
      }
      const selected = state.result?.top_k?.find((hit) => hit.spu === state.selectedSpu);
      if (selected) selectHit(selected);
      else renderGrid();
    });
  });

  ["dragenter", "dragover"].forEach((evt) => {
    pill.addEventListener(evt, (e) => {
      e.preventDefault();
      pill.classList.add("drag-over");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    pill.addEventListener(evt, (e) => {
      e.preventDefault();
      pill.classList.remove("drag-over");
    });
  });
  pill.addEventListener("drop", (e) => {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) handleFile(file);
  });
  window.addEventListener("paste", (e) => {
    const items = (e.clipboardData && e.clipboardData.items) || [];
    for (const item of items) {
      if (item.type.startsWith("image/")) {
        handleFile(item.getAsFile());
        App.toast("已粘贴设计图");
        break;
      }
    }
  });

  async function runOfflineSpuSearch(spu) {
    state.querySpu = spu;
    setChip(`/api/photo/${encodeURIComponent(spu)}?kind=design`);
    statsEl.textContent = `正在离线检索与 ${spu} 相似的版型…`;
    const resp = await fetch("/api/search-by-feature", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: { spu },
        top_k: 12,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "离线款号检索失败");
    setSearchResult(data);
  }

  async function init() {
    const params = new URLSearchParams(window.location.search);
    App.renderHandoffBanner(handoffBanner, params);
    const pending = App.popPendingQuery();
    const boot = await App.fetchBootstrap();
    state.catalogAxes = boot.feature_axes;
    state.sourcePillars = boot.source_pillars || {};
    state.catalogBuckets = new Map(boot.feature_buckets.map((bucket) => [bucket.bucket_id, bucket]));
    state.initialRecommendations = boot.initial_result.top_relevant_buckets;
    hydrateQuickPresets(boot.quick_presets);

    if (pending) {
      textInput.value = pending.query_text || "";
      if (pending.image_base64) {
        state.uploadedBase64 = pending.image_base64;
        state.uploadedName = pending.image_name || "design.jpg";
        setChip(pending.image_base64);
      }
      if (pending.query_spu) {
        state.querySpu = pending.query_spu;
        setChip(`/api/photo/${encodeURIComponent(pending.query_spu)}?kind=design`);
      }
      await executeSearch(pending.track || "track_b_hybrid");
      return;
    }

    const rawBuckets = [
      ...params.getAll("bucket"),
      ...(params.get("buckets") ? params.get("buckets").split(",") : []),
    ]
      .map((id) => id.replace(/^bucket:/, "").trim())
      .filter((id) => state.catalogBuckets.has(id));
    if (rawBuckets.length) {
      state.activeBuckets = [...new Set(rawBuckets)];
      await refreshFocusResults();
      return;
    }

    const spuParam = (params.get("spu") || "").trim();
    const qParam = (params.get("q") || "").trim();
    const modeParam = (params.get("mode") || "").trim();
    if (qParam) textInput.value = qParam;

    if (spuParam) {
      const checkResp = await fetch(`/api/garment/${encodeURIComponent(spuParam)}`).catch(() => null);
      if (checkResp && checkResp.ok) {
        await runOfflineSpuSearch(spuParam);
        return;
      }
      App.toast(`本地样例库中未找到款号 ${spuParam}，已展示全部版型`);
    }

    if (qParam) {
      if (/^[A-Z0-9]{8,16}$/i.test(qParam)) {
        const upperSpu = qParam.toUpperCase();
        const checkResp = await fetch(`/api/garment/${encodeURIComponent(upperSpu)}`).catch(() => null);
        if (checkResp && checkResp.ok) {
          await runOfflineSpuSearch(upperSpu);
          return;
        }
      }
      const matchedBuckets = matchOfflineBucketsForQuery(qParam);
      if (matchedBuckets.length) {
        state.activeBuckets = matchedBuckets;
        await refreshFocusResults();
        if (state.result && (state.result.top_k || []).length > 0) {
          return;
        }
        state.activeBuckets = [];
      }
      await executeSearch(modeParam === "visual" ? "track_a_visual_gt" : "track_b_hybrid");
      return;
    }

    const sampleId = params.get("sample");
    if (sampleId) {
      const s = (boot.samples || []).find((x) => x.id === sampleId);
      if (s) {
        textInput.value = s.query_text || "";
        if (s.spu) {
          state.querySpu = s.spu;
          setChip(s.thumb_url);
        }
        if (s.cached_result) {
          setSearchResult(s.cached_result);
        } else {
          await executeSearch("track_b_hybrid");
        }
        return;
      }
    }

    const { result: saved, baseResult } = App.loadSearchState();
    if (saved) {
      if (saved.query && saved.query.text) textInput.value = saved.query.text;
      if (saved.query && saved.query.spu) {
        state.querySpu = saved.query.spu;
        setChip(`/api/photo/${encodeURIComponent(saved.query.spu)}?kind=design`);
      }
      state.activeBuckets = restoreActiveBuckets(saved);
      state.baseResult = saved.source_mode === "feature_index"
        ? baseResult || (saved.expected_garment ? saved : null)
        : saved;
      if (saved.top_relevant_buckets) renderResult(saved);
      else await refreshFocusResults();
      return;
    }

    if (boot.initial_result) {
      const first = boot.samples && boot.samples[0];
      if (first && first.spu) {
        state.querySpu = first.spu;
        setChip(first.thumb_url);
      }
      setSearchResult(boot.initial_result);
    }
  }

  init().catch((err) => {
    statsEl.textContent = "版型库暂不可用";
    App.toast(err.message || "页面加载失败");
  });
})();
