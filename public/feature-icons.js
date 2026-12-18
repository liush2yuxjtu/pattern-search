window.SewProofFeatureTags = (() => {
  const tee = (neck = "Q18 13 12 7", detail = "") =>
    "M12 7 7 9 2 16l6 3 2-3v14h16V16l2 3 6-3-5-7-5-2" + neck + "Z " + detail;
  const fitted = (detail = "") =>
    "M12 6 7 8 3 14l5 3 4-3q2 6 0 15h12q-2-9 0-15l4 3 5-3-4-6-5-2q-6 5-12 0Z " + detail;
  const tank = (detail = "") =>
    "M10 5h4q1 8 4 8t4-8h4q0 9 4 12l-2 13H8L6 17q4-3 4-12Z " + detail;
  const narrowSleeves =
    "M12 6 8 8 2 30l5 1 5-15-1 14h14l-1-14 5 15 5-1-6-22-4-2q-6 6-12 0Z";
  const loose =
    "M12 6 6 8 1 18l8 3 1-3-1 13h18l-1-13 1 3 8-3-5-10-6-2q-6 5-12 0Z";

  const icons = {
    all: "M15 8a3 3 0 1 1 4 3q-1 1-1 4m0 0L4 24q-2 1 0 3h28q2-2 0-3L18 15Z",
    more: "M5 9h6m6 0h14M5 18h14m6 0h6M5 27h3m6 0h17M11 6h6v6h-6Zm8 9h6v6h-6ZM8 24h6v6H8Z",

    // C1 领型 (8)
    t1_neck_crew: tee("q-1 7-6 7t-6-7", "M25 8q-2 9-7 9t-7-9"),
    t1_neck_open_flat: tee("v7H12V7", "M12 10h12v6H12Z"),
    t1_neck_v: tee("l-6 11-6-11", "M24 10l-6 11-6-11"),
    t1_neck_bardot:
      "M5 9q13 6 26 0l3 7-6 3-2-3v14H10V16l-2 3-6-3 3-7Z M5 12q13 6 26 0",
    t1_neck_one_shoulder:
      "M9 5h5l14 11 5 4-5 5-3-4v9H10V19l-2 2-5-4 6-12Z M11 8l14 11",
    t1_neck_stand: tee("V2H12v5", "M12 5h12M12 8q6 2 12 0"),
    t1_neck_cowl: tee("q-6 8-12 0", "M11 8q7 7 14 0M12 11q6 7 12 0M14 15q4 4 8 0"),
    t1_neck_turn_down: tee("l-6 6-6-6", "M12 7l1 8 5-2 5 2 1-8m-6 6v17m2-12h1m-1 4h1m-1 4h1"),

    // C2 袖长 (5)
    t1_sleeve_none: tank("M11 9q-1 6-4 9m18-9q1 6 4 9"),
    t1_sleeve_short: tee(undefined, "M7 9q4 3 3 7m19-7q-4 3-3 7M3 14l5 3m20 0 5-3"),
    t1_sleeve_mid:
      "M12 6 7 8 2 22l5 2 3-9v15h16V15l3 9 5-2-5-14-5-2q-6 5-12 0Z M2 20l5 2m22 0 5-2",
    t1_sleeve_wrist: narrowSleeves + " M8 8q4 3 4 8m16-8q-4 3-4 8M3 27l5 1m20 0 5-1",
    t1_sleeve_wrist_shaped:
      "M12 6 7 8Q1 16 2 28l1 4h6l2-4 1-12-1 14h14l-1-14 1 12 2 4h6l1-4q1-12-5-20l-5-2q-6 5-12 0Z M7 8q4 3 5 8m17-8q-4 3-5 8M2 28h9m14 0h9",

    // C3 肩袖 (4)
    t1_sh_set_smooth:
      "M12 6 8 8 4 24l4 1 4-11v16h12V14l4 11 4-1-4-16-4-2q-6 5-12 0Z M8 8q3 4 4 7M28 8q-3 4-4 7",
    t1_sh_set_free:
      "M12 6 8 8Q2 12 2 21l6 3 4-6v12h12V18l4 6 6-3q0-9-6-13l-4-2q-6 5-12 0Z M8 8q4 4 4 10M28 8q-4 4-4 10",
    t1_sh_displaced:
      "M12 6 7 9 1 22l6 3q5-4 6-4v10h10V21q1 0 6 4l6-3-6-13-5-3q-6 5-12 0Z M10 8l4 8m12-8-4 8M4 20l4 2m20 0 4-2",
    t1_sh_open:
      "M8 10q10 4 20 0l4 7-4 2-2-3v14H10V16l-2 3-4-2 4-7Z M10 6v4M26 6v4",

    // C4 松量 (4)
    t1_fit_cling_plain: fitted("M14 26q4 1 8 0"),
    t1_fit_cling_designed: fitted("M13 15q6 2 10 7m-10-3q6 0 10 3m-10 2 10-2m-10 5 10-5"),
    t1_fit_regular: tee(undefined, "M10 17q2 6 0 13M26 17q-2 6 0 13M13 22h10"),
    t1_fit_loose: loose + " M9 25h18m-16 4h14",

    // M1 工艺 (11)
    t1_m_cutout: tee(undefined, "M14 14q4-3 8 0-4 4-8 0ZM6 11q3-2 5 1M25 12q2-3 5-1"),
    t1_m_asym:
      "M12 7 7 9 2 16l6 3 2-3v15l16-5V15l4 3 4-3-5-7-5-1q-6 6-12 0Z M18 16q5-4 8 0-3 5-8 0Z",
    t1_m_sleeve_shape:
      "M12 7 7 9Q1 12 2 19l5 3 3-4v12h16V18l3 4 5-3q1-7-5-10l-5-2q-6 6-12 0Z M4 14q3 1 5-1M27 13q2 2 5 1M3 18h6M27 18h6",
    t1_m_cropped:
      "M12 6 7 8 3 14l5 3 2-2v7h16v-7l2 2 5-3-4-6-5-2q-6 5-12 0Z M10 25h3m3 0h4m3 0h3",
    t1_m_raised_neck: tee("V3H12v4", "M12 6q6 2 12 0M14 3v4M22 3v4"),
    t1_m_ruche_twist: tee(undefined, "M10 27q4-3 3-8m1 8q4-4 2-8m2 8q3-4 1-8m3 8q3-3 0-8m4 8H10"),
    t1_m_lace_mesh: tee(
      undefined,
      "M10 19q8 3 16 0m-13-2h.1m3 2h.1m3-3h.1m3 2h.1m-6-3h.1M10 25q2 4 4 0 2 4 4 0 2 4 4 0 2 4 4 0"
    ),
    t1_m_wrap: tee("l-6 9-6-9", "M12 7q6 13 13 16M24 7q-5 9-1 14m2 2q-1 5-8 6m8-6-2 7"),
    t1_m_front_fastening: tee(
      undefined,
      "M16 13v17m4-17v17m-4-14 4 2-4 2 4 2-4 2 4 2m2-11a1 1 0 1 0 2 0 1 1 0 1 0-2 0Z"
    ),
    t1_m_panel_build: tee(undefined, "M10 27 26 17M10 24l16-10m-9 8 4 4m-1-6 4 4"),
    t1_m_shaping_lines: tee(undefined, "M13 8q2 10 0 22M23 8q-2 10 0 22M10 19l4 2M26 19l-4 2"),

    // E1 避坑 (11 · CLO3D 制版避坑 CAD 线稿)
    t2_err_body_ease: fitted("M8 18h20M11 16l-3 2 3 2M25 16l3 2-3 2"),
    t2_err_hem_geometry:
      "M12 7 7 9 2 16l6 3 2-3v10q8 8 16 0V16l2 3 6-3-5-7-5-2q-6 6-12 0Z M11 24q7 6 14 0m-15 7h16",
    t2_err_reference_recovery: tee(undefined, "M6 25h24M8 29h20M18 14v15M15 26l3 3 3-3"),
    t2_err_shoulder_armhole: tank("M8 7l5 2M28 7l-5 2M9 11q1 5-3 7M27 11q-1 5 3 7"),
    t2_err_sleeve_cap:
      "M8 28V16q0-9 10-9t10 9v12H8Z M18 5v4M11 12l2 2M25 12l-2 2M8 17h20",
    t2_err_sleeve_end:
      "M10 6h16l-2 22H12L10 6Z M12 24h12M10 31h16M13 29l-3 2 3 2M23 29l3 2-3 2",
    t2_err_neck_opening:
      "M6 10l6-3q6 10 12 0l6 3v18H6V10Z M12 12q6 8 12 0M18 14v5",
    t2_err_collar_placket:
      "M6 15q12-7 24 0l-2 8q-10-5-20 0l-2-8Z M9 18q9-4 18 0M18 22v9",
    t2_err_edge_finish:
      "M5 12h26v12H5Z M5 16h26M8 20h3m4 0h3m4 0h3m4 0h2",
    t2_err_local_body_volume:
      "M10 7h16l3 22H7L10 7Z M18 7l-5 22M18 7v22M18 7l5 22",
    t2_err_piece_layer_map:
      "M6 7h14v16H6Z M16 13h14v16H16Z M11 11v8m-2-6 2-2 2 2M23 17v8m-2-6 2-2 2 2",

    // V1.0 专家规范 6 大类默认矢量图（用于 Top-6 推荐条）
    exp_category: tee("q-6 5-12 0", "M13 18h10M13 22h7"),
    exp_collar_parts: tee("l-6 7-6-7", "M12 7q6 7 12 0"),
    exp_sleeve_parts: narrowSleeves + " M8 8q4 4 4 8M28 8q-4 4-4 8",
    exp_sil_fit: fitted("M10 18h16M12 24h12"),
    exp_components: tee(undefined, "M18 12v18M12 18h4v5h-4Z"),
    exp_evidence: "M7 7h22v22H7Z M11 13h14M11 18h10M11 23h8",
  };

  const PILLAR_ORDER = ["statistical_jev", "expert_v1", "clo3d_pitfall"];
  const PILLAR_FALLBACK = {
    statistical_jev: {
      label_zh: "统计演化",
      badge_zh: "统计",
      description_zh: "来源：LLM + JEV (luna-decision) 8 轮闭环统计学标签（32 桶）。",
    },
    expert_v1: {
      label_zh: "专家规范",
      badge_zh: "专家",
      description_zh: "来源：《女装款式识别规范 V1.0》官方 6 份判定库全量标签（235 项，零删减，勾选右侧可查看 0 款未来标准类目）。",
    },
    clo3d_pitfall: {
      label_zh: "踩坑避坑",
      badge_zh: "避坑",
      description_zh: "来源：Agent + CLO3D 166 条真实制版踩坑规则均衡标签（11 桶）。",
    },
  };

  function iconPathFor(key, axisId) {
    return icons[key] || icons[axisId] || icons.all;
  }

  function markup(key, label, count, axisId) {
    const quantity = Number.isInteger(count) ? '<span class="feature-count">' + count + "</span>" : "";
    const d = iconPathFor(key, axisId);
    return '<svg class="feature-icon" aria-hidden="true" viewBox="0 0 36 36" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
      + '<path d="' + d + '"/></svg><span class="feature-text"><span class="feature-label">'
      + window.SewProofApp.escapeHtml(label) + "</span>" + quantity + "</span>";
  }

  function compactMarkup(bucket, count) {
    const code = bucket.v1_code
      ? '<span class="tag-code">' + window.SewProofApp.escapeHtml(bucket.v1_code) + "</span>"
      : "";
    const quantity = Number.isInteger(count) ? '<span class="feature-count">' + count + "</span>" : "";
    return code + '<span class="feature-label">' + window.SewProofApp.escapeHtml(bucket.short_label_zh) + "</span>" + quantity;
  }

  function createTag(bucket, { count = bucket.corpus_count, active = false, href, compact = false } = {}) {
    const node = document.createElement(href ? "a" : "button");
    const isZero = (bucket.corpus_count || 0) === 0;
    node.className = "feature-tag" + (compact ? " compact-chip" : "") + (isZero ? " is-zero" : "");
    node.dataset.bucketId = bucket.bucket_id;
    node.dataset.axis = bucket.axis_id;
    node.dataset.source = bucket.source_pillar || "statistical_jev";
    const srcLabel = bucket.source_label_zh || (PILLAR_FALLBACK[bucket.source_pillar]?.label_zh) || "统计演化";
    const codeHint = bucket.v1_code ? ` · ${bucket.v1_code}` : "";
    const riskHint = bucket.rule_count
      ? `\n关联 ${bucket.rule_count} 条 CLO3D 避坑规则` + (bucket.top_rule_title_cn ? ` · ${bucket.top_rule_title_cn}` : "")
      : "";
    const zeroHint = isZero ? "\n（当前 199 上装库暂为 0 款，扩库后自动点亮）" : "";
    node.title = href
      ? `[${srcLabel}${codeHint}] ${bucket.full_label_zh}${riskHint}${zeroHint}`
      : `[${srcLabel}${codeHint}] ${bucket.full_label_zh}\n当前 ${count} 款 · 全库 ${bucket.corpus_count} 款${riskHint}${zeroHint}`;
    node.setAttribute("aria-label", `${bucket.short_label_zh}，来源${srcLabel}，${count} 款`);
    node.innerHTML = compact
      ? compactMarkup(bucket, count)
      : markup(bucket.bucket_id, bucket.short_label_zh, count, bucket.axis_id);
    if (href) {
      node.href = href;
    } else {
      node.type = "button";
      node.setAttribute("aria-pressed", String(active));
    }
    return node;
  }

  function renderGroups(container, axes, include, createTagForBucket, { showSourceBadge = false } = {}) {
    const groups = document.createDocumentFragment();
    for (const axis of axes) {
      const buckets = axis.buckets.filter(include);
      const isCompact = axis.source_pillar === "expert_v1";
      const group = document.createElement("section");
      group.className = "feature-axis" + (isCompact ? " is-compact" : "");
      group.dataset.axis = axis.axis_id;
      const heading = document.createElement("h2");
      const axisCode = axis.axis_code || axis.axis_id.slice(0, 2);
      heading.className = "feature-axis-heading";
      heading.textContent = `${axisCode} ${axis.axis_label_zh} · ${buckets.length}`;
      if (showSourceBadge && axis.source_label_zh) {
        const badge = document.createElement("span");
        badge.className = "axis-source-badge";
        badge.textContent = PILLAR_FALLBACK[axis.source_pillar]?.badge_zh || axis.source_label_zh;
        heading.append(badge);
      }
      group.append(heading);
      const tags = document.createElement("div");
      tags.className = "feature-axis-tags";
      if (!buckets.length) {
        const empty = document.createElement("span");
        empty.className = "feature-axis-empty";
        empty.textContent = "已在上方显示";
        tags.append(empty);
      }
      for (const bucket of buckets) {
        tags.append(createTagForBucket(bucket, { compact: isCompact }));
      }
      group.append(tags);
      groups.append(group);
    }
    container.replaceChildren(groups);
  }

  function renderSourceBrowser(
    container,
    { axes = [], sourcePillars = {}, include = () => true, createTagForBucket, browserState },
  ) {
    const st = browserState || { activePillar: "statistical_jev", query: "", showZero: false };
    const totalAll = axes.reduce((acc, ax) => acc + ax.buckets.length, 0);

    let root = container.querySelector(".source-browser");
    let tabsWrap;
    let searchInput;
    let zeroToggle;
    let captionEl;
    let bodyEl;

    if (!root) {
      root = document.createElement("div");
      root.className = "source-browser";
      root.innerHTML = `
        <div class="source-browser-head">
          <div class="source-tabs" role="tablist" aria-label="标签来源分类"></div>
          <div class="source-tools">
            <input type="search" class="source-search" placeholder="搜 ${totalAll} 标签或编码 (如 N06)…" aria-label="搜索标签" />
            <label class="source-zero-toggle">
              <input type="checkbox" class="source-zero-checkbox" />
              <span>含 0 款标准项 (${totalAll})</span>
            </label>
          </div>
        </div>
        <p class="source-caption"></p>
        <div class="feature-groups source-browser-body"></div>
      `;
      container.replaceChildren(root);
      tabsWrap = root.querySelector(".source-tabs");
      searchInput = root.querySelector(".source-search");
      zeroToggle = root.querySelector(".source-zero-checkbox");
      captionEl = root.querySelector(".source-caption");
      bodyEl = root.querySelector(".source-browser-body");

      searchInput.addEventListener("input", () => {
        st.query = searchInput.value.trim();
        renderBody();
      });
      zeroToggle.addEventListener("change", () => {
        st.showZero = zeroToggle.checked;
        renderTabs();
        renderBody();
      });
    } else {
      tabsWrap = root.querySelector(".source-tabs");
      searchInput = root.querySelector(".source-search");
      zeroToggle = root.querySelector(".source-zero-checkbox");
      captionEl = root.querySelector(".source-caption");
      bodyEl = root.querySelector(".source-browser-body");
    }

    searchInput.value = st.query || "";
    zeroToggle.checked = Boolean(st.showZero);

    function pillarAxes(pillarId) {
      return axes.filter((ax) => (ax.source_pillar || "statistical_jev") === pillarId);
    }

    function renderTabs() {
      const buttons = PILLAR_ORDER.map((pid) => {
        const meta = sourcePillars[pid] || PILLAR_FALLBACK[pid];
        const pAxes = pillarAxes(pid);
        const total = pAxes.reduce((acc, ax) => acc + ax.buckets.length, 0);
        const active = pAxes.reduce((acc, ax) => acc + ax.buckets.filter((b) => (b.corpus_count || 0) > 0).length, 0);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "source-tab";
        btn.role = "tab";
        btn.dataset.pillar = pid;
        btn.setAttribute("aria-selected", String(!st.query && st.activePillar === pid));
        const countStr = active === total || st.showZero ? `${total}` : `${active}/${total}`;
        btn.innerHTML = `<span class="source-tab-dot"></span><span>${window.SewProofApp.escapeHtml(meta.label_zh)}</span><span class="source-tab-count">${countStr}</span>`;
        btn.addEventListener("click", () => {
          st.activePillar = pid;
          if (st.query) {
            st.query = "";
            searchInput.value = "";
          }
          renderTabs();
          renderBody();
        });
        return btn;
      });
      tabsWrap.replaceChildren(...buttons);
    }

    function renderBody() {
      const q = (st.query || "").toLowerCase();
      captionEl.classList.toggle("has-query", Boolean(q));
      if (q) {
        const matchedAxes = [];
        let matchedCount = 0;
        for (const ax of axes) {
          const hits = ax.buckets.filter((b) => {
            if (!include(b)) return false;
            const hay = `${b.short_label_zh || ""} ${b.full_label_zh || ""} ${b.v1_code || ""} ${b.axis_label_zh || ""} ${b.source_label_zh || ""}`.toLowerCase();
            return hay.includes(q);
          });
          if (hits.length) {
            matchedAxes.push({ ...ax, buckets: hits });
            matchedCount += hits.length;
          }
        }
        captionEl.textContent = matchedCount
          ? `跨三源检索 “${st.query}” 命中 ${matchedCount} 个标准标签（含 0 款未来标准类目）。`
          : `跨三源未找到匹配 “${st.query}” 的标签。`;
        if (!matchedAxes.length) {
          bodyEl.innerHTML = '<div class="feature-axis-empty">暂无匹配标签，可尝试换词或清空搜索。</div>';
          return;
        }
        renderGroups(bodyEl, matchedAxes, () => true, createTagForBucket, { showSourceBadge: true });
        return;
      }

      const meta = sourcePillars[st.activePillar] || PILLAR_FALLBACK[st.activePillar];
      captionEl.textContent = meta?.description_zh || "";
      const scopedAxes = pillarAxes(st.activePillar);
      renderGroups(
        bodyEl,
        scopedAxes,
        (b) => include(b) && (st.showZero || (b.corpus_count || 0) > 0),
        createTagForBucket,
        { showSourceBadge: false },
      );
    }

    renderTabs();
    renderBody();
  }

  return { markup, createTag, renderGroups, renderSourceBrowser };
})();
