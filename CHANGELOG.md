# Changelog

本文件按北京时间（`Asia/Shanghai`）记录 `liush2yuxjtu/pattern-search` 主分支 `origin/main` 每个有提交的工作日变更。
所有日期分组均按 GitHub Activity API 记录的实际入 `main` 时间核对，无提交的自然日不单列。
每个工作日按 **UX（用户体验）**、**DX（开发者体验）** 与 **AX（Agent 体验，同时覆盖 Agent as Developer 与 Agent as User）** 讲清楚真实变化，并附当日去重提交直链。

## 2026-12-18（周五 · 5 次提交）

基线范围：[初始基线 `cf6ca2c`](https://github.com/liush2yuxjtu/pattern-search/commit/cf6ca2c9fe)。

### UX · 用户体验

- 版师和设计师不用配置私有库就能先用 10 款精选样衣直接体验 `纸样搜`；全新「大图少字」画册布局配合 44px 极简侧栏、快捷预设、跨应用 Atelier 导航和一键流转下游工作台，让看图选母版一气呵成。

### DX · 开发者体验

- 开发者有了独立的 `pattern-search` 开源/示范仓，配齐了 `DESIGN.md`、Atelier Design System 主题桥接、`/mockup` 评审画板、JSON `/health` 探针以及面向人类与 LLM 的双评测套件。

### AX · Agent 体验（Agent as Developer / Agent as User）

- **Agent as User**：任何支持 MCP 或 WebMCP 的 Agent 都能通过 Stdio MCP、Streamable HTTP `/mcp` 或浏览器 `navigator.modelContext` 直接查工艺分类、筛选避坑标签、按参考图找母版、读 DXF 预览并导出试版参考单，不用再去爬 HTML 页面。
- **Agent as Developer**：维护和联调该应用的 Agent 可以直接在页面内置的 MCP 实时调试器与 `SETUP.md` 指南下快速验证 6 个工具端点并做视觉对比。

### 提交清单

- [`cf6ca2c`](https://github.com/liush2yuxjtu/pattern-search/commit/cf6ca2c9fefd6cbe8162b9a64ae2582ba4463128) feat(ui): Big Visuals · Few Words editorial redesign, 44px rail, live lookbook, and /mockup artboard
- [`35d1478`](https://github.com/liush2yuxjtu/pattern-search/commit/35d1478e4ce4275c1beb948e2226893ed30d885f) feat: add cross-app Atelier nav, quick presets, downstream handoffs, MCP live inspector, and JSON /health
- [`4174473`](https://github.com/liush2yuxjtu/pattern-search/commit/4174473e98521fccd8beb22efb1f323b97e66d42) feat: add DESIGN.md, Atelier Design System theme bridge, and Human+LLM eval suite
- [`fe8de51`](https://github.com/liush2yuxjtu/pattern-search/commit/fe8de510603ce29d289a87e9443e8281314b3060) feat: add unified MCP (stdio + Streamable HTTP /mcp) and browser WebMCP support
- [`93c8aa0`](https://github.com/liush2yuxjtu/pattern-search/commit/93c8aa0eef26ac660df06abf1e0ffbfaf84e9561) feat: standalone pattern-search repo with 10 curated example garments and agent setup guide

## 验收

- 本文件覆盖 2026-12-18 至 2026-12-18 全部 1 个有提交的工作日（共 5 条去重非合并提交）。
- 每个工作日的起止范围均已对照 GitHub Activity API `refs/heads/main` 与本地真实 `git diff` 核验。
- 相关线上站点与外部服务实时状态未在本轮日志发布中复测（未验证）。
