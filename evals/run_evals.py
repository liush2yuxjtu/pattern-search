#!/usr/bin/env python3
"""Exercise the public Pattern Search surfaces against the bundled sample corpus."""

from __future__ import annotations

from contextlib import closing, contextmanager
from functools import partial
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
DATA = ROOT / "datasets/qsn-tops-benchmark-v2"
HOST = "127.0.0.1"
SPU = "YHZ1502D6ZYW"
BAD_SPU = "EVAL-NO-SUCH-SPU"
DXF = Path(f"datasets/sample-10-assets/{SPU}/{SPU}.dxf")
DOWNLOAD = f"/api/download/{SPU}/factory_dxf"
BUCKETS = ["t1_neck_stand", "t1_sleeve_none"]
FOCUS = {f"bucket:{bucket}": True for bucket in BUCKETS}
PROTOCOL = "2025-03-26"
INIT = {
    "protocolVersion": PROTOCOL,
    "capabilities": {},
    "clientInfo": {"name": "pattern-search-evals", "version": "1.0"},
}
CORE_TOOLS = {
    "pattern_search_list_taxonomy",
    "pattern_search_filter_by_craft",
    "pattern_search_by_reference",
    "pattern_search_get_garment",
    "pattern_search_get_dxf_preview",
    "pattern_search_export_brief",
}
STYLES = ["/static/vendor/atelier-tokens.css", "/static/app.css", "/static/atelier-theme.css"]
SCRIPTS = ("webmcp.js", "shared.js", "landing.js", "results.js", "garment.js",
           "atelier-theme.js", "feature-icons.js")


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Eval:
    def __init__(self):
        self.checks = []

    def run(self, name, check, *args):
        try:
            value = check(*args)
        except Exception as exc:
            self.record(name, "FAIL", str(exc))
            return None
        self.record(name, "PASS")
        return value

    def record(self, name, status, error=None):
        entry = {"name": name, "status": status}
        if error:
            entry["error"] = error
        self.checks.append(entry)
        print(f"{status} {name}" + (f" ({error})" if error else ""), flush=True)


def command(args, *, env=None, input_text=None):
    proc = subprocess.run(args, cwd=ROOT, env=env, input=input_text, capture_output=True,
                          encoding="utf-8", timeout=25)
    require(proc.returncode == 0, (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}")
    return proc.stdout


def find_python():
    version_command = ["-B", "-S", "-c", "import sys; print(sys.version.split()[0])"]
    candidates = [
        sys.executable,
        ROOT / ".venv/bin/python",
        ROOT.parents[1] / "tools/pattern-retrieval-app/.venv/bin/python",
        *(shutil.which(f"python3.{minor}") for minor in range(14, 9, -1)),
    ]
    for candidate in dict.fromkeys(str(path) for path in candidates if path):
        try:
            version = command([candidate, *version_command]).strip()
            if tuple(map(int, version.split(".")[:2])) >= (3, 10):
                return [candidate, "-B", "-S", "-X", "utf8"], version
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    raise RuntimeError("Python 3.10+ required. Use python3.10+ or create the local .venv.")


def offline_env(work, port):
    gateway = f"http://{HOST}:{port}"
    return {
        "TMPDIR": str(work),
        "TMP": str(work),
        "TEMP": str(work),
        "NO_PROXY": "*",
        "PATTERN_SEARCH_DATA_DIR": str(DATA),
        "PATTERN_SEARCH_ASSET_ROOT": str(ROOT),
        "PATTERN_SEARCH_PORT": str(port),
        "PATTERN_SEARCH_CONFIDENCE_PROFILE": "G2_balanced_strict",
        "VERCEL_AI_GATEWAY_API_KEY": "offline-eval",
        "AI_GATEWAY_API_KEY": "offline-eval",
        "VERCEL_AI_GATEWAY_BASE_URL": gateway,
        "AI_GATEWAY_BASE_URL": gateway,
    }


def fetch(port, path, payload=None, *, status=200, mime=None, headers=None):
    request_headers = dict(headers or {})
    if payload is not None:
        request_headers["Content-Type"] = "application/json"
    with closing(HTTPConnection(HOST, port, timeout=4)) as conn:
        conn.request("GET" if payload is None else "POST", path,
                     body=None if payload is None else json.dumps(payload),
                     headers=request_headers)
        response = conn.getresponse()
        body = response.read()
    require(response.status == status, f"{path}: expected HTTP {status}, got {response.status}")
    if mime:
        require(mime in response.getheader("Content-Type", ""), f"{path}: expected {mime}")
    return body, response.headers


def get_json(request, path, payload=None, **kwargs):
    body, _ = request(path, payload, mime="application/json", **kwargs)
    return json.loads(body)


def check_health(request):
    body, headers = request("/health", mime="application/json")
    require(headers.get("X-Content-Type-Options") == "nosniff", "/health missing nosniff")
    data = json.loads(body)
    require(data.get("ok") is True, "/health did not return ok=true")
    require(data.get("service") == "pattern-search", f"/health unexpected service: {data.get('service')}")
    require(isinstance(data.get("version"), str) and bool(data["version"]), "/health missing version")
    require(isinstance(data.get("tools"), list) and CORE_TOOLS <= set(data["tools"]), "/health missing tools")
    require(data.get("mcp_endpoint") == "/mcp", f"/health unexpected mcp_endpoint: {data.get('mcp_endpoint')}")
    require(isinstance(data.get("uptime_s"), (int, float)) and data["uptime_s"] >= 0, "/health invalid uptime_s")
    return data


@contextmanager
def local_server(python, work):
    log = work / "server.log"
    for attempt in range(3):
        # Release the probe socket before passing its port to the server CLI.
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
        env = offline_env(work, port)
        with log.open("wb") as log_file:
            proc = subprocess.Popen([*python, "server.py", "--host", HOST, "--port", str(port)],
                                    cwd=ROOT, env=env, stdout=log_file, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        healthy = False
        try:
            deadline = time.monotonic() + 12
            startup_line = f"listening on http://{HOST}:{port}"
            while proc.poll() is None and time.monotonic() < deadline:
                if startup_line in log.read_text(encoding="utf-8", errors="replace"):
                    check_health(partial(fetch, port))
                    healthy = True
                    yield port
                    return
                time.sleep(0.05)

            output = log.read_text(encoding="utf-8", errors="replace").strip()
            if proc.poll() is not None and "Address already in use" in output and attempt < 2:
                continue
            raise RuntimeError(f"server did not become healthy: {output or 'no startup output'}")
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("server did not shut down after SIGINT")
            if healthy:
                require(proc.returncode == 0, f"server exited with status {proc.returncode}")


def check_design():
    design = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
    css = (ROOT / "public/vendor/atelier-tokens.css").read_text(encoding="utf-8")
    bridge = (ROOT / "public/atelier-theme.css").read_text(encoding="utf-8")
    require("atelier-design-system v1.0.0" in design and "Unified Design Tokens v1.0.0" in css,
            "Atelier v1.0.0 provenance missing")
    light = re.search(r":root\s*\{([^}]*)\}", css).group(1)
    dark = re.search(r'\[data-theme="dark"\]\s*\{([^}]*)\}', css).group(1)
    for token in ("bg-canvas", "surface", "action", "accent", "pass", "warn"):
        name = f"--at-{token}"
        row = re.search(rf"\| `{name}` \| `(#[0-9a-f]+)` \| `(#[0-9a-f]+)` \|", design, re.I)
        require(row, f"DESIGN.md does not document both values for {name}")
        for values, expected in zip((light, dark), row.groups()):
            require(re.search(rf"{name}:\s*{expected}\s*;", values, re.I), f"{name}: expected {expected}")
        require(f"var({name})" in bridge, f"{name} is not used by the theme")
    for alias, token in (("bg", "bg-canvas"), ("g-blue", "action")):
        require(f"--{alias}: var(--at-{token});" in bridge, f"incorrect bridge alias --{alias}")
    require("--at-action: #1a73e8;" in light.lower(), "Precision Blue changed in Studio Linen")
    require('[data-theme="dark"]' in bridge, "theme bridge has no dark mode")


class PageAssets(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.styles = []
        self.scripts = []
        self.ids = set()
        self.toggle = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.styles.append(attrs.get("href"))
        if tag == "script":
            self.scripts.append(attrs.get("src"))
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "button" and "data-at-theme-toggle" in attrs:
            self.toggle = attrs


def check_page(request, path, page, marker):
    body, _ = request(path, mime="text/html")
    html = body.decode("utf-8")
    assets = PageAssets(html)
    require(assets.styles == STYLES, f"{path}: expected vendor, app and theme styles in order")
    require({"/static/shared.js", f"/static/{page}.js", "/static/webmcp.js",
             "/static/atelier-theme.js"} <= set(assets.scripts), f"{path}: required scripts missing")
    require(marker in assets.ids, f"{path}: existing UI entry point #{marker} missing")
    require(all(label in html for label in ("at-studio-bar", "Atelier Suite", "02 · pattern-search",
                                           "Human · HTTP", "data-at-webmcp")),
            f"{path}: Atelier status header missing")
    require(assets.toggle and assets.toggle.get("aria-pressed") == "false", f"{path}: theme toggle missing")
    if page != "landing":
        old_body, _ = request(f"/static/{page}.html", mime="text/html")
        require(body == old_body, f"{path}: existing static URL serves a different page")


def check_static(request, asset, mime):
    body, headers = request(f"/static/{asset}", mime=mime)
    require(body == (ROOT / "public" / asset).read_bytes(), f"served {asset} differs from disk")
    require(headers.get("X-Content-Type-Options") == "nosniff", f"missing nosniff for {asset}")


def check_bootstrap(request):
    data = get_json(request, "/api/bootstrap")
    require(data["corpus_count"] == 10 and len(data["samples"]) == 4, "bundled examples changed")
    require((len(data["feature_axes"]), data["total_tag_count"], data["total_active_tag_count"]) ==
            (12, 278, 140), "12-axis and 278-tag catalog does not match the bundled corpus")
    return data


def check_craft(data):
    spus = [hit["spu"] for hit in data["top_k"]]
    require(data["total_calls"] == 0 and data["matched_count"] == 1 and spus == [SPU],
            f"expected offline high-neck sleeveless match {SPU}, got {spus}")
    return data


def check_svg(svg):
    ns = "{http://www.w3.org/2000/svg}"
    root = ElementTree.fromstring(svg)
    require(root.tag == ns + "svg" and root.find(f".//{ns}path[@class='cut']") is not None,
            "DXF SVG is missing its cut paths")
    require(root.find(f".//{ns}line[@class='grain']") is not None, "DXF SVG is missing grainlines")


def check_factory_views(request):
    garment = get_json(request, f"/api/garment/{SPU}")
    require(garment["spu"] == SPU and set(garment["available_views"]) == {"design", "finished", "dxf"},
            "garment page is missing factory evidence")
    urls = garment["urls"]
    for view in ("design", "finished"):
        body, _ = request(urls[view], mime="image/")
        require(len(body) > 1000, f"{view} photo is empty")
    svg, _ = request(urls["dxf_svg"], mime="image/svg+xml")
    check_svg(svg)
    body, headers = request(urls["dl_factory_dxf"], mime="application/dxf")
    require(body == (ROOT / DXF).read_bytes() and f"{SPU}.dxf" in headers["Content-Disposition"],
            "factory DXF download does not match the corpus")


def check_brief_json(data):
    require(data["schema_version"] == "sewproof.pattern_expert_handoff.v1", "invalid brief schema")
    require(data["telemetry"]["total_calls"] == 0, "brief reports paid model calls")
    candidate, = data["candidates"]
    factory = candidate["pattern_assets"]["factory_dxf"]
    require(candidate["spu"] == SPU and factory["exists"] and factory["path"] == DXF.as_posix(),
            "brief is missing the candidate's factory DXF reference")


def check_markdown(markdown):
    require(markdown.startswith("# ") and "## Human TL;DR" in markdown and
            f"| `{SPU}` | `{DXF.as_posix()}` |" in markdown, "missing Markdown factory DXF table row")
    spec = re.search(r"^```json\n(.*?)\n```$", markdown, re.M | re.S)
    require(spec, "missing embedded agent spec")
    check_brief_json(json.loads(spec.group(1)))


def check_human_handoff(request, result):
    require(result is not None, "craft search did not produce a result to export")
    md, headers = request("/api/handoff", {"format": "md", "result": result}, mime="text/markdown")
    require("PATTERN_EXPERT_BRIEF.md" in headers["Content-Disposition"], "wrong Markdown filename")
    check_markdown(md.decode("utf-8"))
    data = get_json(request, "/api/handoff", {"format": "json", "result": result})
    check_brief_json(data)


def check_bad_garment(request):
    error = get_json(request, f"/api/garment/{BAD_SPU}", status=404)
    require(error == {"error": "unknown spu"}, f"unexpected error: {error}")
    check_health(request)
    require(get_json(request, f"/api/garment/{SPU}")["spu"] == SPU, "server did not recover")


def rpc_message(msg_id, method, params=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if msg_id is not None:
        message["id"] = msg_id
    return message


def rpc_result(response, msg_id):
    require(response["jsonrpc"] == "2.0" and response["id"] == msg_id,
            f"wrong JSON-RPC envelope for request {msg_id}")
    require("error" not in response, f"RPC error: {response.get('error')}")
    return response["result"]


def tool_params(tool, **arguments):
    return {"name": f"pattern_search_{tool}", "arguments": arguments}


def tool_payload(result, *, is_error=False):
    data = result["structuredContent"]
    require(result["isError"] is is_error, f"unexpected tool status: {data.get('error', 'no error')}")
    text, = result["content"]
    require(text["type"] == "text" and json.loads(text["text"]) == data,
            "MCP text and structured content disagree")
    return data


def check_initialize(result):
    require(result["protocolVersion"] == PROTOCOL and result["serverInfo"]["name"] == "pattern-search",
            "unexpected server identity or protocol negotiation")
    require("tools" in result["capabilities"], "server did not advertise tools")


def check_tools(result):
    tools = {tool["name"]: tool for tool in result["tools"]}
    require(CORE_TOOLS <= tools.keys() and len(tools) == len(result["tools"]), "missing or duplicate tools")
    require(all(tool["inputSchema"]["type"] == "object" for tool in tools.values()), "invalid tool schema")
    return tools


def check_taxonomy(data):
    axes = data["axes"]
    buckets = {bucket["bucket_id"] for axis in axes for bucket in axis["buckets"]}
    require((data["corpus_count"], data["axes_returned"], data["tags_returned"]) == (10, 12, 278),
            "MCP taxonomy counts differ from the bundled catalog")
    require(len(axes) == 12 and len(buckets) == 278 and set(BUCKETS) <= buckets, "MCP taxonomy is incomplete")
    return data


def check_mcp_craft(data):
    check_craft(data)
    require(data["mode"] == "offline_craft_filter" and set(data["applied_filters"]) == FOCUS.keys(),
            "craft filters changed across transports")
    return data


def check_mcp_garment(data):
    require(data["spu"] == SPU and data["dxf_format"] == "aama_block", "wrong garment or DXF format")
    require(data["piece_names"] and set(BUCKETS) <= set(data["bucket_ids"]), "missing garment craft evidence")
    require(data["urls"]["factory_dxf"] == DOWNLOAD, "missing factory DXF URL")


def check_mcp_preview(data):
    original = (ROOT / DXF).read_bytes()
    require(data["spu"] == SPU and data["download_url"] == DOWNLOAD, "preview download URL changed")
    require(data["factory_dxf_bytes"] == len(original) and data["factory_dxf_sha256"] == sha256(original).hexdigest(),
            "preview is not tied to the original DXF")
    require(data["svg_bytes"] == len(data["svg"].encode("utf-8")), "SVG byte count mismatch")
    check_svg(data["svg"])


def check_mcp_brief(data):
    require(data["format"] == "md" and data["bytes"] == len(data["content"].encode("utf-8")),
            "wrong brief format or byte count")
    check_markdown(data["content"])


def check_reference(data):
    hits = data["top_k"]
    require(data["mode"] == "offline_spu_reference" and data["total_calls"] == 0 and
            len(hits) == 2 and all(hit["spu"] != SPU for hit in hits), "offline SPU lookup failed")


def check_unknown_spu(result):
    data = tool_payload(result, is_error=True)
    require(data["tool"] == "pattern_search_get_garment" and
            "Unknown SPU" in data["error"] and BAD_SPU in data["error"], "wrong MCP tool error")


def check_rpc_response(check, reply, msg_id):
    return check(rpc_result(reply, msg_id))


def stdio_exchange(python, env, messages):
    output = command([*python, "mcp_server.py"], env=env,
                     input_text="".join(json.dumps(msg) + "\n" for msg in messages))
    responses = [json.loads(line) for line in output.splitlines()]
    require(len(responses) == len(messages) - 1, "unexpected MCP output or response to notification")
    return responses


def run_stdio(ev, python, env):
    cases = [
        ("initialize", "initialize", INIT, check_initialize),
        ("tools/list", "tools/list", {}, check_tools),
        ("list_taxonomy", "tools/call", tool_params("list_taxonomy", active_only=False),
         lambda result: check_taxonomy(tool_payload(result))),
        ("filter_by_craft", "tools/call", tool_params("filter_by_craft", bucket_ids=BUCKETS, top_k=6),
         lambda result: check_mcp_craft(tool_payload(result))),
        ("unknown_spu", "tools/call", tool_params("get_garment", spu=BAD_SPU), check_unknown_spu),
        ("get_garment", "tools/call", tool_params("get_garment", spu=SPU),
         lambda result: check_mcp_garment(tool_payload(result))),
        ("get_dxf_preview", "tools/call", tool_params("get_dxf_preview", spu=SPU, include_svg=True),
         lambda result: check_mcp_preview(tool_payload(result))),
        ("export_brief", "tools/call", tool_params("export_brief", spus=[SPU], format="md"),
         lambda result: check_mcp_brief(tool_payload(result))),
        ("by_reference", "tools/call", tool_params("by_reference", spu=SPU, top_k=2, exclude_self=True),
         lambda result: check_reference(tool_payload(result))),
    ]
    messages = [rpc_message(i, method, params) for i, (_, method, params, _) in enumerate(cases, 1)]
    messages.insert(1, rpc_message(None, "notifications/initialized"))
    replies = ev.run("stdio.NDJSON exchange", stdio_exchange, python, env, messages)
    verified = {}
    if replies is not None:
        for msg_id, ((name, _, _, check), reply) in enumerate(zip(cases, replies), 1):
            verified[name] = ev.run(f"stdio.{name}", check_rpc_response, check, reply, msg_id)
    return verified


def check_discovery(request, port):
    manifest = get_json(request, "/.well-known/mcp.json")
    require(manifest["protocol"] == "mcp" and manifest["name"] == "pattern-search" and
            PROTOCOL in manifest["protocolVersions"], "invalid MCP discovery metadata")
    transports = manifest["transports"]
    require(transports["streamable_http"] == f"http://{HOST}:{port}/mcp" and
            "mcp_server.py" in transports["stdio"] and "navigator.modelContext" in transports["browser_webmcp"],
            "manifest is missing an MCP transport")
    return check_tools(manifest)


def http_session(request):
    headers = {"Accept": "application/json, text/event-stream"}
    body, received = request("/mcp", rpc_message(1, "initialize", INIT), mime="application/json", headers=headers)
    check_initialize(rpc_result(json.loads(body), 1))
    require(received.get("Mcp-Session-Id") and received.get("MCP-Protocol-Version") == PROTOCOL,
            "HTTP MCP session headers missing")
    headers.update({"Mcp-Session-Id": received["Mcp-Session-Id"], "MCP-Protocol-Version": PROTOCOL})
    body, _ = request("/mcp", rpc_message(None, "notifications/initialized"), status=202, headers=headers)
    require(body == b"", "HTTP MCP notifications must have an empty body")
    return headers


def http_rpc(request, headers, msg_id, method, params=None):
    reply = get_json(request, "/mcp", rpc_message(msg_id, method, params), headers=headers)
    return rpc_result(reply, msg_id)


def check_tool_parity(discovered, http_tools, stdio_tools):
    require(http_tools and http_tools == stdio_tools, "HTTP and stdio tool contracts differ")
    require(discovered and discovered.keys() == http_tools.keys() and
            all(discovered[name]["inputSchema"] == tool["inputSchema"] for name, tool in http_tools.items()),
            "discovery tool contracts differ from tools/list")


def check_data_parity(http_taxonomy, stdio_taxonomy, bootstrap, http_craft, stdio_craft, human_craft):
    require(http_taxonomy and http_taxonomy == stdio_taxonomy, "HTTP and stdio taxonomies differ")

    def axes_view(axes):
        return [(axis["axis_id"], axis["axis_mode"], axis["source_pillar"],
                 [(tag["bucket_id"], tag["short_label_zh"], tag["corpus_count"]) for tag in axis["buckets"]])
                for axis in axes]

    require(bootstrap and axes_view(bootstrap["feature_axes"]) == axes_view(http_taxonomy["axes"]),
            "human and MCP taxonomies differ")
    require(http_craft and stdio_craft and human_craft, "craft results missing for parity comparison")
    require(http_craft["top_k"] == stdio_craft["top_k"] and
            [hit["spu"] for hit in human_craft["top_k"]] == [hit["spu"] for hit in http_craft["top_k"]],
            "human and MCP craft matches differ")


def check_cross_app_nav(request):
    expected_links = (
        ("http://127.0.0.1:8900", "00 Hub"),
        ("http://127.0.0.1:8901", "01 Atelier Gate"),
        ("http://127.0.0.1:8902", "02 Pattern Search"),
        ("http://127.0.0.1:8903", "03 ET2CLO"),
        ("http://127.0.0.1:8904", "04 Design2CLO Pattern"),
        ("http://127.0.0.1:8905", "05 CLO Pattern2Garment"),
        ("http://127.0.0.1:8906", "06 Design2CLO Garment"),
    )
    for path in ("/", "/results.html", f"/garment.html?spu={SPU}"):
        body, headers = request(path, mime="text/html")
        require(headers.get("X-Content-Type-Options") == "nosniff", f"{path}: missing nosniff")
        html = body.decode("utf-8")
        require("at-suite-nav" in html, f"{path}: missing cross-app Atelier nav bar")
        for url, label in expected_links:
            require(url in html and label in html, f"{path}: missing nav link {label} ({url})")
        require('href="http://127.0.0.1:8902" aria-current="page"' in html,
                f"{path}: 02 Pattern Search link is not marked active")
        assets = PageAssets(html)
        for asset_url in (*assets.styles, *(s for s in assets.scripts if s)):
            require(not asset_url.startswith(("http://", "https://", "//")),
                    f"{path}: external CDN asset detected: {asset_url}")


def check_quick_presets(request, bootstrap):
    require(bootstrap and isinstance(bootstrap.get("quick_presets"), list), "bootstrap missing quick_presets")
    presets = bootstrap["quick_presets"]
    require(len(presets) >= 3, f"expected at least 3 quick presets, got {len(presets)}")
    for path in ("/", "/results.html"):
        body, _ = request(path, mime="text/html")
        html = body.decode("utf-8")
        require('id="quick-presets"' in html, f"{path}: missing #quick-presets container")
        require(html.count("data-preset=") >= 3, f"{path}: fewer than 3 preset chips in HTML")
    for preset in presets:
        buckets = preset.get("buckets") or []
        require(buckets, f"preset {preset.get('id')} has no buckets")
        focus = {f"bucket:{b}": True for b in buckets}
        res = get_json(request, "/api/search-by-feature", {"focus_features": focus, "top_k": 12})
        require(res["total_calls"] == 0, f"preset {preset['id']} made LLM calls")
        require(res["matched_count"] >= 1 and len(res["top_k"]) >= 1,
                f"preset {preset['id']} returned 0 hits")
        require(res["matched_count"] == preset["matched_count"],
                f"preset {preset['id']} count mismatch: {res['matched_count']} vs {preset['matched_count']}")


def check_downstream_handoffs(request):
    shared_js = request("/static/shared.js", mime="javascript")[0].decode("utf-8")
    results_js = request("/static/results.js", mime="javascript")[0].decode("utf-8")
    garment_js = request("/static/garment.js", mime="javascript")[0].decode("utf-8")
    landing_js = request("/static/landing.js", mime="javascript")[0].decode("utf-8")
    require("http://127.0.0.1:8904/?spu=" in shared_js and "from=pattern-search" in shared_js,
            "shared.js missing Bot 1 (:8904) handoff URL")
    require("http://127.0.0.1:8906/?spu=" in shared_js and "from=pattern-search" in shared_js,
            "shared.js missing 6-stage (:8906) handoff URL")
    for name, src in (("results.js", results_js), ("garment.js", garment_js)):
        for marker in ("送往 Bot 1 2D 打版 (:8904)", "送往六阶段编排 (:8906)", "复制 SPU", "复制 MCP 调用"):
            require(marker in src, f"{name}: missing downstream handoff/copy button '{marker}'")
    for param_check in ('params.get("q")', 'params.get("spu")', 'params.get("from")'):
        require(param_check in results_js or param_check in shared_js,
                f"missing URL query param support for {param_check}")
    require('incomingParams.get("q")' in landing_js and 'incomingParams.get("spu")' in landing_js,
            "landing.js missing ?q/?spu handoff forwarding")
    results_html = request("/results.html", mime="text/html")[0].decode("utf-8")
    garment_html = request(f"/garment.html?spu={SPU}", mime="text/html")[0].decode("utf-8")
    require('id="panel-handoff"' in results_html and 'id="handoff-banner"' in results_html,
            "results.html missing handoff containers")
    require('id="detail-handoff"' in garment_html and 'id="handoff-banner"' in garment_html,
            "garment.html missing handoff containers")


def check_mcp_inspector(request):
    for path in ("/", "/results.html", f"/garment.html?spu={SPU}"):
        html = request(path, mime="text/html")[0].decode("utf-8")
        require("data-at-mcp-toggle" in html and 'id="at-mcp-drawer"' in html,
                f"{path}: missing MCP inspector drawer trigger or container")
    shared_js = request("/static/shared.js", mime="javascript")[0].decode("utf-8")
    for marker in ("mountMcpInspector", "navigator.modelContext", "tools/list", "tools/call", "/health"):
        require(marker in shared_js, f"shared.js missing MCP inspector marker: {marker}")
    _, headers = request("/mcp", rpc_message(99, "tools/list"), mime="application/json",
                         headers={"Accept": "application/json, text/event-stream"})
    require(headers.get("X-Content-Type-Options") == "nosniff", "/mcp missing nosniff")


def check_mockup(request):
    body, headers = request("/mockup", mime="text/html")
    require(headers.get("X-Content-Type-Options") == "nosniff", "/mockup missing nosniff")
    html = body.decode("utf-8")
    require(body == (ROOT / "public/design-mockup.html").read_bytes(), "/mockup differs from public/design-mockup.html")
    for marker in ("data-mockup-artboard", "at-studio-bar", "at-suite-nav", "lookbook-grid", "/api/photo/", "/api/dxf-svg/"):
        require(marker in html, f"/mockup missing marker: {marker}")
    assets = PageAssets(html)
    for asset_url in (*assets.styles, *(s for s in assets.scripts if s)):
        require(not asset_url.startswith(("http://", "https://", "//")),
                f"/mockup: external CDN asset detected: {asset_url}")


def check_ephemeral_port_zero(python, work):
    log = work / "port0_server.log"
    env = offline_env(work, 0)
    with log.open("wb") as log_file:
        proc = subprocess.Popen([*python, "server.py", "--host", HOST, "--port", "0"],
                                cwd=ROOT, env=env, stdout=log_file, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    bound_port = None
    try:
        deadline = time.monotonic() + 12
        pattern = re.compile(rf"listening on http://{re.escape(HOST)}:(\d+)")
        while proc.poll() is None and time.monotonic() < deadline:
            m = pattern.search(log.read_text(encoding="utf-8", errors="replace"))
            if m:
                bound_port = int(m.group(1))
                break
            time.sleep(0.05)
        require(bound_port is not None and bound_port > 0, "server --port 0 did not report a bound ephemeral port")
        req = partial(fetch, bound_port)
        check_health(req)
        req("/", mime="text/html")
        check_craft(get_json(req, "/api/search-by-feature", {"focus_features": FOCUS}))
        mcp_reply = get_json(req, "/mcp", rpc_message(1, "tools/list"),
                             headers={"Accept": "application/json, text/event-stream"})
        check_tools(rpc_result(mcp_reply, 1))
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise RuntimeError("port 0 server did not shut down after SIGINT")
    require(proc.returncode == 0, f"port 0 server exited with status {proc.returncode}")


def run_http(ev, port, stdio):
    request = partial(fetch, port)
    ev.run("human.GET /health", check_health, request)
    for path, page, marker in (("/", "landing", "search-form"),
                               ("/results.html", "results", "img-grid"),
                               (f"/garment.html?spu={SPU}", "garment", "detail-comparison")):
        ev.run(f"human.GET {path}", check_page, request, path, page, marker)
    for asset, mime in (("vendor/atelier-tokens.css", "text/css"), ("atelier-theme.css", "text/css"),
                        ("atelier-theme.js", "javascript"), ("webmcp.js", "javascript")):
        ev.run(f"human.GET /static/{asset}", check_static, request, asset, mime)
    bootstrap = ev.run("human.GET /api/bootstrap", check_bootstrap, request)
    craft = ev.run("human.POST /api/search-by-feature",
                   lambda: check_craft(get_json(request, "/api/search-by-feature", {"focus_features": FOCUS})))
    ev.run("human.garment photos, grainline SVG, factory DXF", check_factory_views, request)
    ev.run("human.POST /api/handoff Markdown and JSON", check_human_handoff, request, craft)
    ev.run("human.unknown SPU returns 404 and service recovers", check_bad_garment, request)
    ev.run("human.cross-app Atelier nav bar and zero external CDNs", check_cross_app_nav, request)
    ev.run("human.quick search presets return real SPU hits", check_quick_presets, request, bootstrap)
    ev.run("human.downstream handoff links and copy controls", check_downstream_handoffs, request)
    ev.run("human.MCP & WebMCP live inspector drawer", check_mcp_inspector, request)
    ev.run("human.GET /mockup standalone design artboard", check_mockup, request)

    discovered = ev.run("http-mcp.GET /.well-known/mcp.json", check_discovery, request, port)
    headers = ev.run("http-mcp.initialize and notification", http_session, request)
    if headers is None:
        return
    rpc = partial(http_rpc, request, headers)
    tools = ev.run("http-mcp.tools/list", lambda: check_tools(rpc(2, "tools/list")))
    taxonomy = ev.run("http-mcp.list_taxonomy", lambda: check_taxonomy(tool_payload(
        rpc(3, "tools/call", tool_params("list_taxonomy", active_only=False)))))
    mcp_craft = ev.run("http-mcp.filter_by_craft", lambda: check_mcp_craft(tool_payload(
        rpc(4, "tools/call", tool_params("filter_by_craft", bucket_ids=BUCKETS, top_k=6)))))
    ev.run("http-mcp.unknown SPU returns a tool error", lambda: check_unknown_spu(
        rpc(5, "tools/call", tool_params("get_garment", spu=BAD_SPU))))
    ev.run("http-mcp.tool schema parity", check_tool_parity, discovered, tools, stdio.get("tools/list"))
    ev.run("human and MCP taxonomy and craft parity", check_data_parity,
           taxonomy, stdio.get("list_taxonomy"), bootstrap, mcp_craft, stdio.get("filter_by_craft"), craft)


def validate_corpus(python, env):
    report = json.loads(command([*python, "scripts/validate_dataset.py", "--expected-count", "10"], env=env))
    require(report["ok"] and report["assets"] == {"design": 10, "finished": 10, "dxf": 10, "dxf_svg_ok": 10},
            "bundled corpus incomplete")


def main():
    ev = Eval()
    runtime = ev.run("Python 3.10+ stdlib interpreter", find_python)
    ev.run("design.Atelier v1.0.0 token parity", check_design)
    node = shutil.which("node") or "node"
    node_command = partial(command, env={"NO_PROXY": "*"})
    for script in SCRIPTS:
        ev.run(f"node --check public/{script}", node_command, [node, "--check", f"public/{script}"])

    with tempfile.TemporaryDirectory(dir=EVALS, prefix=".pattern-search-eval-") as temp:
        work = Path(temp)
        if runtime:
            python, _ = runtime
            env = offline_env(work, 1)
            ev.run("corpus.all 10 garments and their factory evidence", validate_corpus, python, env)
            stdio = run_stdio(ev, python, env)
            try:
                with local_server(python, work) as port:
                    run_http(ev, port, stdio)
                    ev.run("WebMCP and theme via served scripts in Node", node_command,
                           [node, "evals/check_webmcp.cjs", f"http://{HOST}:{port}"])
                ev.record("server.clean shutdown", "PASS")
            except Exception as exc:
                ev.record("server.lifecycle", "FAIL", str(exc))
            except KeyboardInterrupt:
                ev.record("server.lifecycle", "FAIL", "interrupted")
            ev.run("server.ephemeral --port 0 live check", check_ephemeral_port_zero, python, work)

        passed = sum(check["status"] == "PASS" for check in ev.checks)
        total = len(ev.checks)
        receipt = {
            "status": "PASS" if passed == total else "FAIL",
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "python": runtime[1] if runtime else None,
            "scope": "bundled corpus, loopback HTTP and stdio, Node DOM/WebMCP shims",
            "checks": ev.checks,
        }
        receipt_path = work / "receipt.json"
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        receipt_path.replace(EVALS / "latest_receipt.json")
    print(f"{passed}/{total} PASS · evals/latest_receipt.json")
    return int(passed != total)


if __name__ == "__main__":
    raise SystemExit(main())
