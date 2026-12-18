# Pattern Search (纸样搜)

Pattern Search (纸样搜) 是一个面向服装制版与工艺研发的零向量库纸样检索与改版参考系统。本仓库为可独立运行的开源精简版，内置 **10 款精选真实样例服装**（含设计图、工厂车胚实拍与原版 AAMA DXF 纸样）。

## 三大核心任务

1. **给参考图像 → 得到相关的版**：上传或点选款式参考图，检索结构最接近的成衣方案，同屏查看设计图、车胚实拍图与摆正高对比度 AAMA DXF 裁片图。
2. **输入想要的工艺 → 得到相关的工艺**：在 **12 轴 · 278 标签**（统计演化、专家工艺、CLO3D 试版避坑）中点选或输入工艺需求，快速命中具备对应领型、袖型、省道、开合与避坑规则的款型。
3. **给参考图像 + 期望的新版 → 得到改版的制版建议**：结合参考图与改版意图，输出结构化 **参考改版点**、**CLO3D 试版避坑提示**，支持直接下载工厂原版 `.dxf` 与 `试版参考单`（Markdown / JSON）。

## 快速启动

详细自动化配置与全量数据接入请阅读 [SETUP.md](SETUP.md)（可直接交给 AI Agent 执行）。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python scripts/validate_dataset.py --expected-count 10
./run.sh
```

打开 `http://127.0.0.1:8501` 即可体验：
- **离线零 Key 模式**：12 轴标签筛选、4 组首页示例、10 款完整详情页、正向高对比度 DXF 预览、原版 DXF 下载与试版参考单导出均可直接运行。
- **在线 AI 搜版模式**：在 `.env` 中填入 `VERCEL_AI_GATEWAY_API_KEY` 后，可上传任意新设计图或输入自由文本需求调用实时视觉/工艺解析。

## 本地回归验收

运行 `python3 evals/run_evals.py`。验收使用 Python 3.10+、Node 18+ 和随附语料。结果写入 [evals/latest_receipt.json](evals/latest_receipt.json)。主题与 Human 和 LLM 共用的工具契约见 [DESIGN.md](DESIGN.md)。

## 内置 10 款样例清单

`LMZ2186G3QMY`、`YHZ1502D6ZYW`、`CNZ1151C5QYJ`、`MYZ0829A5XYS`、`ZMZ0396G7SWL`、`MYZ0694H1WJJ`、`FUZ1042J1YYT`、`FUZ1130I9QFR`、`GLZ2077J5CSY`、`MDA2196H8Y`（覆盖 12 轴下 140 个活跃标签与全部 11 类 CLO3D 试版避坑规则）。

## 三种 Agent / MCP 接入方式（MCP + WebMCP）

本仓库通过统一的 [pattern_search_tools.py](pattern_search_tools.py) 同时暴露 **Stdio MCP**、**Streamable HTTP MCP** 与 **浏览器 WebMCP**，让你的 Agent 既可以在终端/IDE 中直接调 MCP 工具，也可以在浏览器标签页中直接调网页工具：

1. **Stdio MCP**（适合 T3 Code / Claude Desktop / Cursor / Codex）：
   ```bash
   python3 mcp_server.py
   ```
2. **Streamable HTTP MCP**（随 `./run.sh` 同端口启动，适合远程或本地 HTTP MCP 客户端）：
   - JSON-RPC 2.0 端点：`POST http://127.0.0.1:8501/mcp`
   - 发现清单：`GET http://127.0.0.1:8501/.well-known/mcp.json`
3. **浏览器 WebMCP**（自动加载于首页、结果页与详情页）：
   - 通过 [public/webmcp.js](public/webmcp.js) 自动向 W3C/Chrome `navigator.modelContext` 注册全部 6 个数据/检索工具及 2 个页面导航工具，并提供 `window.patternSearchWebMCP` 调试桥。

### MCP 工具清单

| 工具名 | 离线可用 | 说明 |
|---|---|---|
| `pattern_search_list_taxonomy` | 是（0 LLM） | 查询 12 轴 · 278 标签与 CLO3D 避坑标签目录 |
| `pattern_search_filter_by_craft` | 是（0 LLM） | 按一个或多个工艺/避坑 `bucket_id` 筛选款型 |
| `pattern_search_by_reference` | 已知款号离线 / 新图与自由文本需 Key | 给参考图或改版意图，输出相似版型、参考改版点与避坑提示 |
| `pattern_search_get_garment` | 是（0 LLM） | 读取单款完整工艺、面料、裁片清单与图片/DXF 路径 |
| `pattern_search_get_dxf_preview` | 是（0 LLM） | 读取工厂 AAMA DXF 元数据、SHA-256 及可选正向 SVG |
| `pattern_search_export_brief` | 是（0 LLM） | 导出结构化 `试版参考单`（Markdown / JSON） |

## 目录结构

```text
pattern-search/
├── .env.example                     # 环境变量模板（不含真实密钥）
├── SETUP.md                         # AI Agent 自动化安装、配 Key、MCP 接入与数据挂载指南
├── requirements.txt                 # 轻量依赖（Pillow, requests）
├── run.sh                           # 一键启动 Web + HTTP MCP 服务
├── server.py                        # 独立 HTTP 服务（含 /mcp 与 /.well-known/mcp.json）
├── mcp_server.py                    # 标准 Stdio MCP 服务入口
├── pattern_search_tools.py          # MCP 与 WebMCP 共享工具注册表与 JSON-RPC 2.0 分发器
├── dxf_preview.py                   # DXF 预览入口
├── tools/shared/dxf_drafting.py     # 纯标准库 AAMA DXF 摆正与高对比度 SVG 渲染器
├── mcp/                             # 检索、V4 标签提取与 AI Gateway 客户端
├── public/                          # 前端静态页面 + webmcp.js 浏览器 WebMCP 适配层
├── scripts/validate_dataset.py      # 数据集与 DXF 完整性校验脚本
└── datasets/
    ├── qsn-tops-benchmark-v2/       # 10 款精简语料与四份索引
    └── sample-10-assets/            # 10 款对应的设计图、车胚图与原版 DXF
```
