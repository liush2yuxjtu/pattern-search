# Pattern Search

此目录是独立 Git 仓库。面向版师和 Agent 的界面契约见 [DESIGN.md](DESIGN.md)。

## 界面与工具

- 在 `public/atelier-theme.css` 中维护 Atelier 令牌别名及页眉样式。更新 `public/vendor/atelier-tokens.css` 时按上游版本逐字复制。
- 首页、结果页与详情页共用主题偏好。保留旧 `/static/results.html` 和 `/static/garment.html` 链接。
- `pattern_search_tools.py` 提供 Stdio MCP、Streamable HTTP MCP 与 WebMCP 共用的工具和输入契约。
- 以 SPU、`axis_id` 和 `bucket_id` 关联语料与工具。保留标签来源和工厂 DXF 文件引用。26 箱浏览规则见 [DESIGN.md](DESIGN.md)。

## 验收

运行 `python3 evals/run_evals.py`。该命令使用 Python 标准库、Node 与随附的 10 款语料。它在临时本地端口验证 Human UI 和 MCP 工具。读回 `evals/latest_receipt.json` 后确认全部通过。

离线验收调用 0-LLM 工具。浏览器视觉复核和在线网关验收需要各自的运行证据。操作步骤见 [verify](.agents/skills/verify/SKILL.md)。
