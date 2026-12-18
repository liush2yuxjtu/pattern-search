# Atelier Suite 02 · pattern-search

纸样搜帮助版师查找工厂纸样和工艺证据。

## Atelier Design System v1.0.0

本产品沿用 [atelier-design-system v1.0.0](../atelier-design-system/DESIGN.md) 的 Studio Linen 与 Night Atelier。`public/vendor/atelier-tokens.css` 逐字复制上游令牌。`public/atelier-theme.css` 在 `app.css` 之后将令牌接到现有搜索框、筛选标签、结果与详情界面。

| 令牌 | Studio Linen | Night Atelier | 用途 |
| --- | --- | --- | --- |
| `--at-bg-canvas` | `#f5f4f0` | `#111214` | 工作区底色 |
| `--at-surface` | `#ffffff` | `#1b1d21` | 搜索框、卡片和页眉 |
| `--at-action` | `#1a73e8` | `#5b9bff` | Precision Blue 搜索、链接和选中状态 |
| `--at-accent` | `#d9381e` | `#f0563c` | Atelier Suite 产品标记 |
| `--at-pass` | `#0f7b4f` | `#34d399` | 已确认状态 |
| `--at-warn` | `#b4690e` | `#fbbf24` | 试版风险和待处理状态 |

Precision Blue 保留以图搜版和按工艺筛选的主要操作层级。产品页眉显示 `Atelier Suite`、`02 · pattern-search` 与 `Human · HTTP`。WebMCP 状态区分工具已注册、HTTP 桥接和工具不可用。首次打开时主题跟随系统设置。三个页面读取同一站点保存的主题偏好。

保留搜索框、结果网格、侧边预览与详情对照的布局。三个页面共用系统字体。SPU 和数量使用等宽字体或等宽数字。工厂 AAMA DXF 预览保留自身的高对比底色、裁片方向和纱向线。

## 26 箱浏览与 12 轴检索

- 26 箱是浏览分类。每个箱显示短名称、样图与当前语料件数。点击箱后进入相应结果。
- 12 轴是检索契约。随附的 V4 目录定义 278 个标签。界面按统计演化、专家规范与 CLO3D 试版避坑组织标签。
- 接入 26 箱时，使用上游提供的分类映射连接 `bucket_id`。每个箱按匹配到的 SPU 去重计数。显示当前语料中的数量。
- 用 `axis_id` 和 `bucket_id` 传递筛选条件。显示短中文标签和数量。更多筛选区提供定义和来源。单选轴接受一项。多选轴内取并集。跨轴取交集。
- 纸样详情显示同一 SPU 的设计图、车胚实拍与工厂 AAMA DXF。工艺证据保留来源。试版避坑按警示显示。

随附语料启用 12 轴筛选。26 箱入口采用提供该分类映射的目录。

## Human 与 LLM

| 任务 | Human UI | Stdio MCP、HTTP MCP 和 WebMCP |
| --- | --- | --- |
| 查标签和筛选工艺 | 首页与结果页 | `pattern_search_list_taxonomy`、`pattern_search_filter_by_craft` |
| 找参考纸样 | 搜索框与样例 | `pattern_search_by_reference` |
| 核对工厂纸样 | 详情页、DXF 预览与下载 | `pattern_search_get_garment`、`pattern_search_get_dxf_preview` |
| 导出试版参考单 | 结果页导出 | `pattern_search_export_brief` |

Stdio MCP 通过 `python3 mcp_server.py` 接收 JSON-RPC 2.0。HTTP MCP 通过 `POST /mcp` 接收同一工具调用。`GET /.well-known/mcp.json` 提供发现清单。WebMCP 使用同一 HTTP 工具契约。支持 `navigator.modelContext` 的浏览器还会注册打开详情与跳转筛选的工具。

本地语料支持标签查询、工艺筛选、已知 SPU 搜索、详情、DXF 与试版参考单。新图与自由文本检索使用已配置的在线网关。

## 验收

`python3 evals/run_evals.py` 在本机启动真实服务。它对照主题令牌、页面和静态资源。它通过 HTTP 检查工艺筛选、工厂 DXF 和试版参考单。它通过 Stdio MCP、HTTP MCP 与 Node WebMCP 适配器检查同一语料。结果写入 `evals/latest_receipt.json`。
