"""Exercise the bundled dataset and offline Stdio tools without opening a socket."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "datasets/qsn-tops-benchmark-v2"
SPU = "LMZ2186G3QMY"
CRAFT = "pattern_search_filter_by_craft"
PREVIEW = "pattern_search_get_dxf_preview"
TOOLS = {CRAFT, PREVIEW, "pattern_search_list_taxonomy", "pattern_search_by_reference",
         "pattern_search_get_garment", "pattern_search_export_brief"}


def invoke(script, *args, stdin=None):
    return subprocess.run(
        [sys.executable, "-I", "-S", "-B", script, *map(str, args)], cwd=ROOT,
        input=stdin, capture_output=True, text=True, check=True, timeout=8,
    ).stdout


def frame(method, ident, **params):
    return {"jsonrpc": "2.0", "method": method, "id": ident, "params": params}


def call(ident, name, arguments):
    return frame("tools/call", ident, name=name, arguments=arguments)


class OfflineChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        craft_args = {"bucket_ids": ["t1_neck_crew"], "top_k": 2}
        messages = [
            frame("initialize", 1, protocolVersion="2025-03-26"),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            frame("tools/list", 2),
            call(3, CRAFT, craft_args),
            call(4, CRAFT, craft_args),
            call(5, CRAFT, {**craft_args, "exclude_spus": ["CNZ1151C5QYJ"]}),
            call(6, PREVIEW, {"spu": SPU, "width": 100, "include_svg": True}),
            call(7, CRAFT, []),
            call(8, PREVIEW, {"spu": "unknown-fixture"}),
            frame("ping", 9),
        ]
        wire = "{\n" + "\n".join(json.dumps(message) for message in messages) + "\n"
        output = invoke("mcp_server.py", "--data-dir", DATASET, "--asset-root", ROOT, stdin=wire)
        cls.frames = [json.loads(line) for line in output.splitlines()]
        cls.replies = {reply["id"]: reply for reply in cls.frames}

    def payload(self, ident):
        result = self.replies[ident]["result"]
        self.assertIs(result["isError"], False)
        output = result["structuredContent"]
        self.assertEqual(json.loads(result["content"][0]["text"]), output)
        return output

    def test_dataset_and_dxf_assets(self):
        output = invoke("scripts/validate_dataset.py", "--data-dir", DATASET, "--expected-count", 10)
        report = json.loads(output)
        self.assertIs(report["ok"], True, report["errors"])
        self.assertEqual(report["spu_count"], 10)
        self.assertEqual(report["assets"], dict.fromkeys(("design", "finished", "dxf", "dxf_svg_ok"), 10))

    def test_mcp_protocol_and_tool_schemas(self):
        self.assertEqual([reply["id"] for reply in self.frames], [None, *range(1, 10)])
        init = self.replies[1]["result"]
        self.assertEqual(init["protocolVersion"], "2025-03-26")
        self.assertEqual(init["serverInfo"]["name"], "pattern-search")
        tools = self.replies[2]["result"]["tools"]
        self.assertCountEqual([tool["name"] for tool in tools], TOOLS)
        self.assertTrue(all(tool["inputSchema"]["type"] == "object" for tool in tools))

    def test_craft_filter_is_repeatable_and_honors_exclusions(self):
        search = self.payload(3)
        self.assertEqual(search["mode"], "offline_craft_filter")
        self.assertEqual(search["total_calls"], 0)
        self.assertEqual(search["applied_filters"], ["bucket:t1_neck_crew"])
        self.assertEqual(len(search["top_k"]), 2)
        self.assertEqual(search["top_k"], self.payload(4)["top_k"])
        excluded = self.payload(5)
        self.assertEqual(excluded["total_calls"], 0)
        self.assertEqual(excluded["matched_count"], search["matched_count"] - 1)
        self.assertNotIn("CNZ1151C5QYJ", [hit["spu"] for hit in excluded["top_k"]])

    def test_preview_is_bound_to_the_bundled_dxf(self):
        preview = self.payload(6)
        expected = (ROOT / "datasets/sample-10-assets" / SPU / f"{SPU}.dxf").read_bytes()
        self.assertEqual(preview["factory_dxf_sha256"], sha256(expected).hexdigest())
        self.assertEqual(preview["factory_dxf_bytes"], len(expected))
        self.assertEqual(preview["piece_count"], len(preview["piece_names"]))
        self.assertGreater(preview["piece_count"], 0)
        svg = ElementTree.fromstring(preview["svg"])
        self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(svg.attrib["width"], "240")

    def test_invalid_requests_are_rejected_and_stdio_recovers(self):
        self.assertEqual(self.replies[None]["error"]["code"], -32700)
        self.assertEqual(self.replies[7]["error"]["code"], -32602)
        unknown = self.replies[8]["result"]
        self.assertIs(unknown["isError"], True)
        self.assertIn("Unknown SPU", unknown["structuredContent"]["error"])
        self.assertEqual(self.replies[9]["result"], {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
