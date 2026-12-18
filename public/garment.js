(() => {
  const App = window.SewProofApp;

  const comparisonEl = document.getElementById("detail-comparison");
  const infoGrid = document.getElementById("detail-grid");
  const spuEl = document.getElementById("detail-spu");
  const subEl = document.getElementById("detail-sub");
  const downloadsEl = document.getElementById("detail-downloads");
  const handoffWrap = document.getElementById("detail-handoff-wrap");
  const handoffEl = document.getElementById("detail-handoff");
  const handoffBanner = document.getElementById("handoff-banner");
  const deltasWrap = document.getElementById("detail-deltas-wrap");
  const deltasEl = document.getElementById("detail-deltas");
  const expertWrap = document.getElementById("detail-expert-wrap");
  const expertQuantEl = document.getElementById("detail-expert-quant");
  const expertEl = document.getElementById("detail-expert");
  const risksWrap = document.getElementById("detail-risks-wrap");
  const risksEl = document.getElementById("detail-risks");
  const piecesWrap = document.getElementById("detail-pieces-wrap");
  const piecesEl = document.getElementById("detail-pieces");
  const relatedSec = document.getElementById("related-section");
  const relatedGrid = document.getElementById("related-grid");
  const findSimilarBtn = document.getElementById("find-similar-btn");
  const quickActionsEl = document.getElementById("detail-quick-actions");

  const FEATURE_NAME_ZH = {
    garment_category: "品类",
    fit_silhouette: "合体度",
    neckline_family: "领型",
    sleeve_length: "袖长",
    garment_length: "衣长",
  };

  function renderHit(hit, allHits) {
    const title = hit.title || hit.spu;
    document.title = `${title} · 纸样搜`;
    spuEl.textContent = title;
    subEl.textContent = [
      title === hit.spu ? "" : hit.spu,
      ...(hit.tags || []),
      hit.size_code ? `${hit.size_code} 码` : "",
    ].filter(Boolean).join(" · ");

    comparisonEl.innerHTML = "";
    const viewIndex = { design: "01", finished: "02", dxf: "03" };
    for (const view of App.factoryViews(hit)) {
      const link = document.createElement("a");
      link.className = "detail-visual";
      link.dataset.view = view.key;
      link.href = view.url;
      link.target = "_blank";
      link.rel = "noopener";
      const img = document.createElement("img");
      img.src = view.url;
      img.alt = view.label;
      const caption = document.createElement("span");
      caption.textContent = `${viewIndex[view.key] || ""} ${view.label}`.trim();
      link.append(img, caption);
      comparisonEl.appendChild(link);
    }

    const handoff = App.buildDownstreamHandoffUrls(hit.spu);
    const downloadUrl = hit.urls.dl_factory_dxf;

    if (quickActionsEl) {
      quickActionsEl.innerHTML = "";
      if (downloadUrl) {
        const topDl = document.createElement("a");
        topDl.className = "detail-action-pill primary";
        topDl.href = downloadUrl;
        topDl.setAttribute("download", "");
        topDl.textContent = "下载 DXF";
        quickActionsEl.appendChild(topDl);
      }
      const topBot1 = document.createElement("a");
      topBot1.className = "detail-action-pill";
      topBot1.href = handoff.bot1;
      topBot1.target = "_blank";
      topBot1.rel = "noopener";
      topBot1.title = "送往 Bot 1 2D 打版 (:8904)";
      topBot1.textContent = "→ 04 2D版";
      quickActionsEl.appendChild(topBot1);

      const topOrch = document.createElement("a");
      topOrch.className = "detail-action-pill accent";
      topOrch.href = handoff.orchestrator;
      topOrch.target = "_blank";
      topOrch.rel = "noopener";
      topOrch.title = "送往六阶段编排 (:8906)";
      topOrch.textContent = "→ 06 总控";
      quickActionsEl.appendChild(topOrch);

      quickActionsEl.appendChild(findSimilarBtn);
    }

    infoGrid.classList.remove("hidden");
    if (downloadUrl) {
      const download = document.createElement("a");
      download.className = "dl-card-btn primary";
      download.href = downloadUrl;
      download.textContent = "下载工厂 DXF";
      download.setAttribute("download", "");
      downloadsEl.replaceChildren(download);
    } else {
      downloadsEl.textContent = "暂无工厂 DXF";
    }

    if (handoffWrap && handoffEl) {
      handoffWrap.classList.remove("hidden");
      handoffEl.innerHTML = "";

      const bot1Link = document.createElement("a");
      bot1Link.className = "dl-card-btn handoff-primary";
      bot1Link.href = handoff.bot1;
      bot1Link.target = "_blank";
      bot1Link.rel = "noopener";
      bot1Link.title = "送往 Bot 1 2D 打版 (:8904)";
      bot1Link.setAttribute("aria-label", "送往 Bot 1 2D 打版 (:8904)");
      bot1Link.textContent = "→ 04 2D版";

      const orchLink = document.createElement("a");
      orchLink.className = "dl-card-btn handoff-secondary";
      orchLink.href = handoff.orchestrator;
      orchLink.target = "_blank";
      orchLink.rel = "noopener";
      orchLink.title = "送往六阶段编排 (:8906)";
      orchLink.setAttribute("aria-label", "送往六阶段编排 (:8906)");
      orchLink.textContent = "→ 06 总控";

      const copySpuBtn = document.createElement("button");
      copySpuBtn.type = "button";
      copySpuBtn.className = "dl-card-btn";
      copySpuBtn.textContent = `复制 SPU (${hit.spu})`;
      copySpuBtn.addEventListener("click", () => App.copyText(hit.spu, `已复制 SPU：${hit.spu}`));

      const copyMcpBtn = document.createElement("button");
      copyMcpBtn.type = "button";
      copyMcpBtn.className = "dl-card-btn";
      copyMcpBtn.textContent = "复制 MCP 调用";
      copyMcpBtn.addEventListener("click", () => {
        App.copyText(
          App.buildMcpCallSnippet("pattern_search_get_garment", { spu: hit.spu }),
          `已复制 ${hit.spu} 的 MCP 调用 JSON`
        );
      });

      const copyBriefBtn = document.createElement("button");
      copyBriefBtn.type = "button";
      copyBriefBtn.className = "dl-card-btn";
      copyBriefBtn.textContent = "复制试版单 MCP";
      copyBriefBtn.addEventListener("click", () => {
        App.copyText(
          App.buildMcpCallSnippet("pattern_search_export_brief", { spus: [hit.spu], format: "md" }),
          `已复制 ${hit.spu} 的试版单 MCP 调用 JSON`
        );
      });

      handoffEl.append(bot1Link, orchLink, copySpuBtn, copyMcpBtn, copyBriefBtn);
    }

    const fc = hit.feature_comparison;
    deltasEl.innerHTML = "";
    if (fc && (fc.adaptation_deltas || []).length) {
      deltasWrap.classList.remove("hidden");
      for (const d of fc.adaptation_deltas) {
        const span = document.createElement("span");
        span.className = "delta-pill";
        const label = FEATURE_NAME_ZH[d.feature] || "";
        span.textContent = `${label ? label + "：" : ""}${d.candidate} → ${d.expected}`;
        deltasEl.appendChild(span);
      }
    } else if (fc) {
      deltasWrap.classList.remove("hidden");
      const span = document.createElement("span");
      span.className = "delta-pill ok";
      span.textContent = "核心结构一致，可直接按图制版";
      deltasEl.appendChild(span);
    }

    const expert = hit.expert_facts;
    if (expertEl) expertEl.innerHTML = "";
    if (expert && expertWrap && expertEl && ((expert.tag_pills || []).length || Object.keys(expert.quant_summary || {}).length)) {
      expertWrap.classList.remove("hidden");
      const q = expert.quant_summary || {};
      const qParts = [];
      if (typeof q.bust_cm === "number") qParts.push(`成衣胸围 ${q.bust_cm.toFixed(1)} cm`);
      if (typeof q.bust_ease_vs_m_cm === "number") {
        qParts.push(`M码净体松量 ${q.bust_ease_vs_m_cm >= 0 ? "+" : ""}${q.bust_ease_vs_m_cm.toFixed(1)} cm`);
      }
      if (typeof q.body_length_cm === "number") qParts.push(`衣长 ${q.body_length_cm.toFixed(1)} cm`);
      if (q.silhouette) qParts.push(`廓形 ${q.silhouette}`);
      if (q.fabric_stretch_hint) qParts.push(q.fabric_stretch_hint);
      if (expertQuantEl) {
        if (qParts.length) {
          expertQuantEl.textContent = qParts.join(" · ");
          expertQuantEl.classList.remove("hidden");
        } else {
          expertQuantEl.classList.add("hidden");
        }
      }
      const evRank = { archive_measure: 0, archive_fabric: 1, dxf_piece: 2, visual_and_catalog: 3, dxf_or_visual: 4 };
      const sortedPills = [...(expert.tag_pills || [])].sort(
        (a, b) => (evRank[a.evidence_type] ?? 9) - (evRank[b.evidence_type] ?? 9),
      );
      for (const pill of sortedPills.slice(0, 16)) {
        const span = document.createElement("span");
        span.className = "expert-pill";
        const codeHtml = pill.v1_code ? `<span class="tag-code">${App.escapeHtml(pill.v1_code)}</span>` : "";
        span.innerHTML = `${codeHtml}${App.escapeHtml(pill.short_label_zh)}`;
        span.title = `[${pill.source_label_zh || "专家规范"}] ${pill.axis_label_zh || ""} · ${pill.full_label_zh || pill.short_label_zh}`;
        expertEl.appendChild(span);
      }
    } else if (expertWrap) {
      expertWrap.classList.add("hidden");
    }

    const risks = hit.clo3d_risks || [];
    risksEl.innerHTML = "";
    if (risks.length) {
      risksWrap.classList.remove("hidden");
      for (const r of risks) {
        const span = document.createElement("span");
        span.className = "risk-pill";
        span.textContent = `${r.short_label_zh}` + (r.rule_count ? ` · ${r.rule_count}条` : "");
        if (r.top_anti_mistake_cn || r.top_rule_title_cn) {
          span.title = [r.full_label_zh, r.top_rule_title_cn, r.top_anti_mistake_cn].filter(Boolean).join("\n");
        }
        risksEl.appendChild(span);
      }
    } else {
      risksWrap.classList.add("hidden");
    }

    const blocks = (hit.strict_gt && hit.strict_gt.block_names) || [];
    piecesEl.innerHTML = "";
    if (blocks.length) {
      piecesWrap.classList.remove("hidden");
      for (const b of blocks) {
        const span = document.createElement("span");
        span.className = "piece-pill";
        span.textContent = b.replace(`${hit.spu}.`, "");
        piecesEl.appendChild(span);
      }
    }

    findSimilarBtn.classList.remove("hidden");
    findSimilarBtn.onclick = () => {
      App.savePendingQuery({
        query_spu: hit.spu,
        track: "track_b_hybrid",
        features_only: false,
        top_k: 6,
      });
      window.location.href = `/static/results.html?spu=${encodeURIComponent(hit.spu)}`;
    };

    const others = (allHits || []).filter((x) => x.spu !== hit.spu);
    if (others.length) {
      relatedSec.classList.remove("hidden");
      relatedGrid.innerHTML = "";
      for (const rel of others) {
        const a = document.createElement("a");
        a.className = "img-tile";
        a.href = `/static/garment.html?spu=${encodeURIComponent(rel.spu)}`;
        a.innerHTML = `
          <div class="img-tile-frame">
            <img src="${rel.urls.design}" alt="${App.escapeHtml(rel.spu)}" loading="lazy" />
          </div>
          <div class="tile-meta">
            <span class="tile-title">${App.escapeHtml(rel.title || (rel.tags || []).join(" · "))}</span>
            <span class="tile-sub">${App.escapeHtml((rel.tags || []).slice(0, 2).join(" · "))}</span>
          </div>
        `;
        relatedGrid.appendChild(a);
      }
    }
  }

  async function init() {
    const params = new URLSearchParams(window.location.search);
    App.renderHandoffBanner(handoffBanner, params);
    const spu = params.get("spu");
    try {
      let hits = App.loadResult()?.top_k || [];
      if (!hits.length || (spu && !hits.some((hit) => hit.spu === spu))) {
        const boot = await App.fetchBootstrap().catch(() => null);
        const sample = spu && boot?.samples?.find((item) =>
          item.cached_result?.top_k?.some((hit) => hit.spu === spu));
        hits = (spu ? sample?.cached_result : boot?.initial_result)?.top_k || [];
      }

      const hit = spu ? hits.find((item) => item.spu === spu) : hits[0];
      if (hit) {
        renderHit(hit, hits);
        return;
      }
      if (!spu) {
        subEl.textContent = "请从搜索结果中选择一款纸样查看详情";
        comparisonEl.innerHTML = `
          <div class="empty-state-card">
            <div class="empty-state-title">未指定款号 SPU</div>
            <div class="empty-state-sub">请先在检索结果中点选款号，或返回首页按工艺特征筛选。</div>
            <div class="empty-state-actions">
              <a class="g-btn primary" href="/static/results.html">浏览版型库</a>
              <a class="g-btn" href="/">返回首页</a>
            </div>
          </div>
        `;
        return;
      }

      const response = await fetch(`/api/garment/${encodeURIComponent(spu)}`);
      if (response.status === 404) {
        subEl.textContent = `未找到款号 ${spu}`;
        comparisonEl.innerHTML = `
          <div class="empty-state-card">
            <div class="empty-state-title">本地版型库未收录款号 ${App.escapeHtml(spu)}</div>
            <div class="empty-state-sub">可返回版型库浏览当前已收录的 10 款工厂样版。</div>
            <div class="empty-state-actions">
              <a class="g-btn primary" href="/static/results.html">浏览版型库</a>
              <a class="g-btn" href="/">返回首页</a>
            </div>
          </div>
        `;
        return;
      }
      if (!response.ok) throw new Error("读取纸样失败");
      renderHit(await response.json(), []);
    } catch (_) {
      subEl.textContent = "暂时无法读取纸样，请稍后重试";
    }
  }

  init();
})();
