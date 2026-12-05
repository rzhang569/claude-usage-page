"""The optional Claude Desktop sidebar card: its build, its extension and its loader."""
import hashlib
import http.server
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "sidebar" / "server" / "index.js"
HARNESS = ROOT / "tests" / "sidebar_harness.js"
NODE = shutil.which("node")


OTHER = {"name": "Windows PC", "platform": "win32", "generatedAt": "2026-12-04T13:18:04",
         "data": {"today": "2026-12-04", "days": {"2026-12-04": {"m": 3, "tm": {"claude-opus-5-5": 10}, "sc": 1}},
                  "hours": {}, "models": {"claude-opus-5-5": [1, 2, 3, 4]}, "totals": {"sessions": 1, "messages": 3},
                  "tasks": {}, "estimated": False, "partialBefore": None}}


def built():
    temp = tempfile.TemporaryDirectory()
    subprocess.run([sys.executable, str(ROOT / "sidebar" / "make.py"), temp.name], check=True,
                   capture_output=True, timeout=30)
    return temp


class BuildTests(unittest.TestCase):
    def test_card_embeds_the_template_without_its_self_reload(self):
        with built() as out:
            card = (Path(out) / "sidebar.html").read_text(encoding="utf-8")
        literal = re.search(r"const PAGE = (\".*?\");\n", card, re.S).group(1)
        page = json.loads(literal)
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        self.assertEqual(page, template.replace('<meta http-equiv="refresh" content="600">\n', ""))
        self.assertIn("/*__DATA__*/null", page)
        # The embedded template can't end the loader's own script early.
        self.assertNotIn("</script", literal)
        self.assertEqual(card.count("</script>"), 1)

    def test_build_says_how_to_install_the_extension_on_each_system(self):
        temp = tempfile.TemporaryDirectory()
        with temp as out:
            result = subprocess.run([sys.executable, str(ROOT / "sidebar" / "make.py"), out], check=True,
                                    capture_output=True, text=True, encoding="utf-8", timeout=30,
                                    env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            package = str(Path(out).resolve() / "claude-usage-page.mcpb")
        self.assertIn(f'"{package}"', result.stdout)
        spec = importlib.util.spec_from_file_location("make", ROOT / "sidebar" / "make.py")
        make = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(make)
        self.assertIn('open -a Claude "/x/claude-usage-page.mcpb"', make.install_hint("/x/claude-usage-page.mcpb", "darwin"))
        # Double-clicking a .mcpb doesn't reach the Windows app; its command-line entry point does.
        windows = make.install_hint(r"C:\新建文件夹\claude-usage-page.mcpb", "win32")
        self.assertIn(r'& "$env:LOCALAPPDATA\Microsoft\WindowsApps\claude-desktop.exe" "C:\新建文件夹\claude-usage-page.mcpb"',
                      windows)
        self.assertIn("Claude running", windows)
        self.assertIn("Claude app", make.install_hint("/x/claude-usage-page.mcpb", "linux"))

    def test_extension_package_holds_exactly_the_manifest_icon_and_server(self):
        with built() as out, zipfile.ZipFile(Path(out) / "claude-usage-page.mcpb") as z:
            self.assertEqual(sorted(z.namelist()), ["icon.png", "manifest.json", "server/index.js"])
            self.assertEqual(z.read("server/index.js"), SERVER.read_bytes())
            manifest = json.loads(z.read("manifest.json"))
            icon = z.read(manifest["icon"])
        self.assertEqual(icon[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(icon[16:20], "big"), 512)  # width, from the PNG header
        self.assertEqual(manifest["server"]["entry_point"], "server/index.js")
        self.assertEqual([t["name"] for t in manifest["tools"]], ["get_usage", "save_devices"])
        # The card addresses the extension as host:<display name with spaces as underscores>.
        loader = (ROOT / "sidebar" / "loader.html").read_text(encoding="utf-8")
        self.assertIn(f'"host:{manifest["display_name"].replace(" ", "_")}"', loader)


class VersionTests(unittest.TestCase):
    """An installed extension updates only to a higher version: one that changes must say so."""

    def test_a_changed_extension_has_a_new_version(self):
        manifest = json.loads((ROOT / "sidebar" / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn(f'const VERSION = "{manifest["version"]}";', SERVER.read_text(encoding="utf-8"))
        lock = json.loads((ROOT / "sidebar" / "version.lock.json").read_text(encoding="utf-8"))
        shipped = hashlib.sha256()
        for name in ("manifest.json", "icon.png", "server/index.js"):
            raw = (ROOT / "sidebar" / name).read_bytes()
            # Git on Windows may check text files out with CRLF line ends: the same file either way.
            shipped.update(raw if name.endswith(".png") else raw.replace(b"\r\n", b"\n"))
        if shipped.hexdigest() != lock["sha256"]:
            self.assertNotEqual(manifest["version"], lock["version"],
                                "the extension changed: raise its version in manifest.json and server/index.js")
            self.fail("new version: record it in sidebar/version.lock.json with "
                      f'{{"version": "{manifest["version"]}", "sha256": "{shipped.hexdigest()}"}}')
        self.assertEqual(manifest["version"], lock["version"], "the version changed: record it in sidebar/version.lock.json")


@unittest.skipUnless(NODE, "needs Node to run the extension")
class ExtensionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "port").write_text("1\n", encoding="ascii")  # nothing listens there

    def talk(self, *requests):
        lines = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
        run = subprocess.run([NODE, str(SERVER)], input=lines, capture_output=True, text=True, encoding="utf-8", timeout=30,
                             env={**os.environ, "CLAUDE_USAGE_PAGE_DIR": str(self.home)})
        self.assertEqual(run.returncode, 0, run.stderr)
        return {r["id"]: r for r in map(json.loads, run.stdout.splitlines())}

    def call(self):
        return self.talk({"id": 1, "method": "tools/call", "params": {"name": "get_usage", "arguments": {}}})[1]["result"]

    def payload(self):
        result = self.call()
        self.assertEqual(len(result["content"]), 1)  # one copy only
        self.assertNotIn("structuredContent", result)
        return json.loads(result["content"][0]["text"])

    def test_lists_a_read_only_tool_and_the_one_that_saves(self):
        replies = self.talk({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                            {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"})
        self.assertEqual(replies[1]["result"]["serverInfo"]["name"], "claude-usage-page")
        tools = replies[2]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["get_usage", "save_devices"])
        self.assertEqual(tools[0]["annotations"], {"readOnlyHint": True, "openWorldHint": False})
        # Saving changes a file, so Claude asks before the card's first save (the user can say "don't ask again").
        self.assertFalse(tools[1]["annotations"]["readOnlyHint"])
        self.assertFalse(tools[1]["annotations"]["destructiveHint"])

    def save(self, devices):
        reply = self.talk({"id": 1, "method": "tools/call", "params": {"name": "save_devices", "arguments": {"devices": devices}}})
        return reply[1]["result"]

    def test_saves_the_other_computers_for_the_browser_page(self):
        result = self.save({"0123456789abcdef": OTHER})
        self.assertNotIn("isError", result)
        self.assertEqual(json.loads(result["content"][0]["text"]), {"saved": 1})
        saved = json.loads((self.home / "devices.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["devices"], {"0123456789abcdef": OTHER})
        self.assertEqual([p.name for p in self.home.iterdir() if p.suffix == ".tmp"], [])
        self.save({})  # sync turned off: nothing left
        self.assertEqual(json.loads((self.home / "devices.json").read_text(encoding="utf-8"))["devices"], {})

    def test_saves_only_device_usage_in_the_expected_shape(self):
        bad = {
            "not an id": {"0123": OTHER},
            "no data": {"0123456789abcdef": {"name": "Mac"}},
            "a list": {"0123456789abcdef": {"name": "Mac", "data": {**OTHER["data"], "days": []}}},
            "too many": {f"{i:016x}": OTHER for i in range(33)},
        }
        for why, devices in bad.items():
            result = self.save(devices)
            self.assertTrue(result.get("isError"), why)
        result = self.talk({"id": 1, "method": "tools/call", "params": {"name": "save_devices", "arguments": {}}})[1]["result"]
        self.assertTrue(result["isError"])
        self.assertFalse((self.home / "devices.json").exists())

    def test_saves_nothing_where_the_page_isnt_installed(self):
        shutil.rmtree(self.home)
        self.assertTrue(self.save({})["isError"])
        self.assertFalse(self.home.exists())

    def test_hands_over_data_json_whole_even_past_the_pipe_buffer(self):
        data = {"generatedAt": "2026-11-20T12:00:00", "days": {f"d{i}": {"m": i, "pad": "x" * 200} for i in range(600)}}
        (self.home / "data.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.payload(), {"data": data, "refreshed": False, "page": None})

    def test_missing_data_says_to_install_the_page(self):
        result = self.call()
        self.assertTrue(result["isError"])
        self.assertIn("Install Claude Usage Page first", result["content"][0]["text"])

    def test_a_snapshot_left_behind_by_an_older_page_is_not_served(self):
        (self.home / "data.json").write_text('{"generatedAt": "old", "days": {}}', encoding="utf-8")
        (self.home / "index.html").write_text("page", encoding="utf-8")
        self.assertEqual(self.payload()["data"]["generatedAt"], "old")  # built together: fine
        past = (self.home / "index.html").stat().st_mtime - 3600
        os.utime(self.home / "data.json", (past, past))  # the page moved on without it
        result = self.call()
        self.assertTrue(result["isError"])
        self.assertIn("Reinstall the current Claude Usage Page", result["content"][0]["text"])

    def test_hands_over_the_installed_page_with_the_data(self):
        (self.home / "data.json").write_text('{"generatedAt": "a", "days": {}}', encoding="utf-8")
        (self.home / "template.html").write_text("<p>page /*__DATA__*/null</p>", encoding="utf-8")
        self.assertEqual(self.payload()["page"], "<p>page /*__DATA__*/null</p>")

    def test_unknown_tools_and_methods_are_errors(self):
        replies = self.talk({"id": 1, "method": "tools/call", "params": {"name": "rm", "arguments": {}}},
                            {"id": 2, "method": "resources/list"})
        self.assertEqual(replies[1]["error"]["code"], -32602)
        self.assertEqual(replies[2]["error"]["code"], -32601)

    def test_asks_the_page_server_to_rebuild_before_reading(self):
        hits = []

        class Page(http.server.BaseHTTPRequestHandler):
            status = 200

            def do_GET(self):
                hits.append(self.path)
                (Path(self.server.home) / "data.json").write_text('{"generatedAt": "fresh", "days": {}}', encoding="utf-8")
                self.send_response(self.status)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Page)
        server.home = self.home
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        (self.home / "port").write_text(str(server.server_address[1]), encoding="ascii")
        (self.home / "data.json").write_text('{"generatedAt": "stale", "days": {}}', encoding="utf-8")
        self.assertEqual(self.payload(), {"data": {"generatedAt": "fresh", "days": {}}, "refreshed": True, "page": None})
        self.assertEqual(hits, ["/"])
        Page.status = 503
        self.assertFalse(self.payload()["refreshed"])


@unittest.skipUnless(NODE, "needs Node to run the card's script")
class LoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with built() as out:
            cls.card = (Path(out) / "sidebar.html").read_text(encoding="utf-8")

    def show(self, mcp, store=None):
        run = subprocess.run([NODE, str(HARNESS)], input=json.dumps({"html": self.card, "mcp": mcp, "store": store}),
                             capture_output=True, text=True, timeout=30, encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_data_fills_the_template_and_watches_every_ten_minutes(self):
        data = {"generatedAt": "2026-11-20T12:00:00", "days": {}, "note": "</script><b>$&"}
        shown = self.show({"events": [{"data": {"data": data, "refreshed": True}}]})
        self.assertFalse(shown["page"]["hidden"])
        self.assertTrue(shown["note"]["hidden"])
        doc = shown["page"]["srcdoc"]
        self.assertIn('"generatedAt":"2026-11-20T12:00:00"', doc)
        self.assertNotIn("/*__DATA__*/null", doc)
        self.assertIn("\\u003c/script>\\u003cb>$&", doc)  # escaped like build.py, and "$&" kept as is
        self.assertEqual(shown["watches"], [{"server": "host:Claude_Usage_Page", "tool": "get_usage", "args": None,
                                             "options": {"cache": {"staleTime": 60000, "gcTime": 604800000},
                                                         "refetchInterval": 600000}}])

    def test_the_card_draws_the_page_the_extension_sends_else_its_own(self):
        data = {"generatedAt": "a", "days": {}}
        sent = '<meta http-equiv="refresh" content="600">\n<p>newer page</p><script>const ALL = /*__DATA__*/null;</script>'
        newer = self.show({"events": [{"data": {"data": data, "page": sent}}]})["page"]["srcdoc"]
        self.assertTrue(newer.startswith("<p>newer page</p>"))  # its self-reload taken out
        self.assertIn('const ALL = {"generatedAt":"a","days":{}};', newer)
        for page in (None, "not a page"):  # an extension from before, or something else: the built-in copy
            own = self.show({"events": [{"data": {"data": data, "page": page}}]})["page"]["srcdoc"]
            self.assertNotIn("newer page", own)
            self.assertIn('"generatedAt":"a"', own)

    def test_each_failure_says_what_to_do(self):
        cases = {
            "server_not_connected": "Claude Usage Page extension installed and turned on here",
            "approval_required": "needs your OK",
            "not_in_manifest": "Permissions menu",
            "server_unavailable": "didn't answer just now (server_unavailable)",
        }
        for code, words in cases.items():
            shown = self.show({"events": [{"error": {"code": code}}]})
            self.assertTrue(shown["page"]["hidden"], code)
            self.assertIn(words, shown["note"]["text"], code)
        other = self.show({"events": [{"error": {"code": "server_not_connected"}}]})["note"]["text"]
        self.assertIn("card opens only where the page and the extension are installed", other)  # pins sync, the extension doesn't
        data = {"data": {"generatedAt": "a", "days": {}}}
        allowed = self.show({"events": [{"error": {"code": "approval_required"}}, {"click": "Allow and load"}, {"answer": data}]})
        self.assertFalse(allowed["page"]["hidden"])
        # Access ends while that call is still on its way: its answer must not bring the data back.
        for code in ("not_in_manifest", "server_not_connected"):  # access ended, or the extension went away
            late = self.show({"events": [{"error": {"code": "approval_required"}}, {"click": "Allow and load"},
                                         {"error": {"code": code}}, {"answer": data}]})
            self.assertTrue(late["page"]["hidden"], code)
            self.assertEqual(late["page"]["srcdoc"], "", code)
        org = self.show({"events": [{"error": {"code": "org_mcp_disabled"}}]})["note"]["text"]
        self.assertIn("administrator", org)
        tool = self.show({"events": [{"error": {"code": "tool_error", "message": "No usage data yet."}}]})
        self.assertEqual(tool["note"]["text"], "No usage data yet.")

    def test_a_passing_hiccup_keeps_the_last_data(self):
        data = {"generatedAt": "a", "days": {}}
        shown = self.show({"events": [{"data": {"data": data}}, {"error": {"code": "server_unavailable"}}]})
        self.assertFalse(shown["page"]["hidden"])
        self.assertEqual(shown["page"]["loads"], 1)  # left as it was, not reloaded with the same data
        again = self.show({"events": [{"data": {"data": data}}, {"data": {"data": data}}]})
        self.assertEqual(again["page"]["loads"], 1)  # a refetch with the same snapshot doesn't reload either
        newer = self.show({"events": [{"data": {"data": data}}, {"data": {"data": {**data, "generatedAt": "b"}}}]})
        self.assertEqual(newer["page"]["loads"], 2)
        # but losing access takes it down
        for code in ("not_in_manifest", "needs_reauth", "blocked_by_policy", "org_mcp_disabled", "consent_denied",
                     "approval_required", "user_changed"):
            gone = self.show({"events": [{"data": {"data": data}}, {"error": {"code": code}}]})
            self.assertTrue(gone["page"]["hidden"], code)
            self.assertEqual(gone["page"]["srcdoc"], "", code)  # unloaded, not just hidden
        switched = self.show({"events": [{"error": {"code": "user_changed"}}, {"data": {"data": data}}]})
        self.assertEqual(switched["stopped"], 1)
        self.assertTrue(switched["page"]["hidden"])  # nothing arrives once the watch is stopped
        self.assertIn("this computer's usage", switched["note"]["text"])

    def test_outside_the_claude_app_it_points_to_setup(self):
        shown = self.show("none")
        self.assertIn("pinned artifact in the Claude desktop app", shown["note"]["text"])
        self.assertTrue(shown["page"]["hidden"])
        self.assertEqual(shown["watches"], [])


ME, WIN, OLD = "aaaaaaaaaaaaaaaa", "0123456789abcdef", "bbbbbbbbbbbbbbbb"


def local(**changes):
    """This computer's data.json as a build with device sync writes it."""
    return {"generatedAt": "2026-12-04T12:00:00", "today": "2026-12-04", "claude": True,
            "device": {"id": ME, "name": "Mac", "platform": "darwin"}, "devices": {},
            "days": {"2026-11-30": {"m": 1, "tm": {"claude-opus-5-5": 5}, "sc": 1},
                     "2026-12-04": {"m": 2, "tm": {"claude-opus-5-5": 7}, "sc": 1}},
            "hours": {"2026-12-04": [1] * 24}, "models": {"claude-opus-5-5": [1, 1, 1, 9]},
            "totals": {"sessions": 2, "messages": 3}, "tasks": {"2026-11-30": 60}, "estimated": False,
            "pricing": {"partialBefore": "2026-10-23"}, **changes}


def stable(v):
    """The card's stable(): JSON with sorted keys."""
    if isinstance(v, list):
        return "[" + ",".join(stable(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join(json.dumps(k) + ":" + stable(v[k]) for k in sorted(v)) + "}"
    return json.dumps(v)


def mark(chunk):
    """The card's hash() of a month: 32-bit FNV-1a over the text."""
    h = 0x811c9dc5
    for c in stable(chunk).encode("utf-16-le").decode("utf-16-le"):
        h = ((h ^ ord(c)) * 0x01000193) & 0xffffffff
    return format(h, "x")


def stored(device_id, entry):
    """A computer's usage as the card keeps it in the user's data: a summary plus a document per month."""
    data = entry["data"]
    months = {}
    for part in ("days", "hours", "tasks"):
        for k, v in data[part].items():
            months.setdefault(k[:7], {"days": {}, "hours": {}, "tasks": {}})[part][k] = v
    for c in months.values():
        c["h"] = mark(c)
    docs = {f"dev-{device_id}~{m}": c for m, c in months.items()}
    docs[f"dev-{device_id}"] = {"v": 1, "name": entry["name"], "platform": entry["platform"],
                                "generatedAt": entry["generatedAt"], "today": data["today"], "models": data["models"],
                                "totals": data["totals"], "estimated": data["estimated"],
                                "partialBefore": data["partialBefore"], "months": {m: c["h"] for m, c in months.items()}}
    return docs


@unittest.skipUnless(NODE, "needs Node to run the card's script")
class SyncTests(unittest.TestCase):
    setUpClass = LoaderTests.__dict__["setUpClass"]
    show = LoaderTests.show

    def drawn(self, shown):
        return json.loads(re.search(r"const ALL = (\{.*?\});\n", shown["page"]["srcdoc"], re.S).group(1))

    def test_shares_this_computer_by_month_and_draws_the_others(self):
        shown = self.show({"events": [{"data": {"data": local()}}]}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        docs = shown["store"]["docs"]
        self.assertEqual(sorted(k for k in docs if k.startswith(f"dev-{ME}")),
                         [f"dev-{ME}", f"dev-{ME}~2026-11", f"dev-{ME}~2026-12"])
        december = {"days": {"2026-12-04": local()["days"]["2026-12-04"]}, "hours": local()["hours"], "tasks": {}}
        self.assertEqual(docs[f"dev-{ME}~2026-12"], {**december, "h": mark(december)})
        self.assertEqual(docs[f"dev-{ME}"]["months"], {"2026-11": docs[f"dev-{ME}~2026-11"]["h"], "2026-12": mark(december)})
        self.assertEqual(docs[f"dev-{ME}"]["partialBefore"], "2026-10-23")
        self.assertNotIn("user", json.dumps(docs[f"dev-{ME}"]))  # no computer user name leaves
        page = self.drawn(shown)
        self.assertEqual(page["devices"], {WIN: OTHER})
        self.assertEqual(shown["page"]["loads"], 2)  # this computer at once, then with the others
        self.assertEqual(json.loads(re.search(r"const ALL = (\{.*?\});\n", shown["first"], re.S).group(1))["devices"], {})
        # The browser page gets them too, through the extension's one saving tool.
        self.assertEqual(shown["called"], [{"server": "host:Claude_Usage_Page", "tool": "save_devices",
                                            "args": {"devices": {WIN: OTHER}}}])

    def test_a_later_sync_rewrites_only_what_changed(self):
        mine = stored(ME, {"name": "Mac", "platform": "darwin", "generatedAt": "2026-12-04T11:00:00",
                           "data": {**local(), "partialBefore": "2026-10-23"}})
        mine[f"dev-{ME}~2026-12"]["days"]["2026-12-04"] = {"m": 1, "tm": {"claude-opus-5-5": 3}, "sc": 1}  # older
        shown = self.show({"events": [{"data": {"data": local(devices={WIN: OTHER})}}]},
                          {"uid": "u1", "docs": {**mine, **stored(WIN, OTHER)}})
        self.assertEqual(shown["store"]["writes"], [["set", f"dev-{ME}~2026-12"], ["set", f"dev-{ME}"]])
        self.assertEqual(shown["called"], [])  # the browser page already has the same others
        self.assertEqual(shown["page"]["loads"], 2)  # once more only to show the sync switch
        later = self.show({"events": [{"data": {"data": local(devices={WIN: OTHER})}},
                                      {"data": {"data": local(devices={WIN: OTHER}, generatedAt="2026-12-04T12:10:00")}}]},
                          {"uid": "u1", "docs": {**mine, **stored(WIN, OTHER)}})
        self.assertEqual(later["page"]["loads"], 3)  # the newer snapshot, and no extra draw for an unchanged sync

    def test_a_computer_set_up_again_replaces_its_old_copy(self):
        here = local(days={**local()["days"], "2026-12-01": {"m": 4, "tm": {"claude-opus-5-5": 9}, "sc": 1}})
        # This computer's own history as it stood on 12/1: the same finished days, a quieter last day.
        past = {"2026-11-30": here["days"]["2026-11-30"], "2026-12-01": here["days"]["2026-12-01"],
                "2026-12-04": {"m": 1, "tm": {"claude-opus-5-5": 2}, "sc": 1}}
        again = {**OTHER, "name": "Another name", "platform": "darwin", "generatedAt": "2026-12-01T09:00:00",
                 "data": {**OTHER["data"], "days": past, "hours": {"2026-12-04": [1] * 24}}}
        shown = self.show({"events": [{"data": {"data": here}}]},
                          {"uid": "u1", "docs": {**stored(OLD, again), **stored(WIN, OTHER)}})
        self.assertFalse([k for k in shown["store"]["docs"] if k.startswith(f"dev-{OLD}")])
        self.assertEqual(list(self.drawn(shown)["devices"]), [WIN])
        # The same dates, but one finished day with other tokens: another computer, kept.
        other = {**again, "data": {**again["data"], "days": {**past, "2026-11-30": {"m": 1, "tm": {"claude-opus-5-5": 6}, "sc": 1}}}}
        shown = self.show({"events": [{"data": {"data": here}}]}, {"uid": "u1", "docs": stored(OLD, other)})
        self.assertEqual(list(self.drawn(shown)["devices"]), [OLD])
        # Built a day later than its last active day, with more tokens that day: not this computer's past.
        later = {**again, "data": {**again["data"], "today": "2026-12-05",
                 "days": {**past, "2026-12-04": {"m": 2, "tm": {"claude-opus-5-5": 99}, "sc": 1}}}}
        shown = self.show({"events": [{"data": {"data": here}}]}, {"uid": "u1", "docs": stored(OLD, later)})
        self.assertEqual(list(self.drawn(shown)["devices"]), [OLD])
        # A summary the store won't delete stays whole, months included, and keeps counting.
        shown = self.show({"events": [{"data": {"data": here}}, {"answer": {"saved": 1}}]},
                          {"uid": "u1", "docs": {**stored(OLD, again), **stored(WIN, OTHER)}, "failDelete": [f"dev-{OLD}"]})
        self.assertEqual(sorted(k for k in shown["store"]["docs"] if k.startswith(f"dev-{OLD}")),
                         [f"dev-{OLD}", f"dev-{OLD}~2026-11", f"dev-{OLD}~2026-12"])
        self.assertEqual(sorted(shown["called"][0]["args"]["devices"]), sorted([OLD, WIN]))
        # Busier than this computer in one hour of its last day: kept too.
        busy = {**again, "data": {**again["data"], "hours": {"2026-12-04": [0] * 23 + [5]}}}
        shown = self.show({"events": [{"data": {"data": here}}]}, {"uid": "u1", "docs": stored(OLD, busy)})
        self.assertEqual(list(self.drawn(shown)["devices"]), [OLD])

    def test_two_live_computers_with_one_name_both_stay(self):
        twin = {**OTHER, "name": "Mac", "platform": "darwin", "generatedAt": "2026-12-03T09:00:00"}
        shown = self.show({"events": [{"data": {"data": local()}}]}, {"uid": "u1", "docs": stored(OLD, twin)})
        self.assertIn(f"dev-{OLD}", shown["store"]["docs"])
        self.assertEqual(list(self.drawn(shown)["devices"]), [OLD])
        # Days old, but with days this computer never had: another computer, kept.
        away = {**twin, "generatedAt": "2026-11-20T09:00:00"}
        shown = self.show({"events": [{"data": {"data": local()}}]}, {"uid": "u1", "docs": stored(OLD, away)})
        self.assertIn(f"dev-{OLD}", shown["store"]["docs"])
        self.assertEqual(list(self.drawn(shown)["devices"]), [OLD])

    def test_a_computer_caught_mid_write_waits_for_the_next_sync(self):
        half = stored(WIN, OTHER)
        del half[f"dev-{WIN}~2026-12"]
        shown = self.show({"events": [{"data": {"data": local()}}]}, {"uid": "u1", "docs": half})
        self.assertEqual(self.drawn(shown)["devices"], {})
        self.assertIn(f"dev-{WIN}", shown["store"]["docs"])  # left alone, not removed
        # A month already rewritten while the summary is still the old one.
        newer = stored(WIN, OTHER)
        newer[f"dev-{WIN}~2026-12"] = {**newer[f"dev-{WIN}~2026-12"], "days": {"2026-12-04": {"m": 9, "tm": {}, "sc": 2}}}
        newer[f"dev-{WIN}~2026-12"]["h"] = mark({k: v for k, v in newer[f"dev-{WIN}~2026-12"].items() if k != "h"})
        shown = self.show({"events": [{"data": {"data": local(devices={WIN: OTHER})}}]}, {"uid": "u1", "docs": newer})
        self.assertEqual(self.drawn(shown)["devices"], {})  # the extension's copy may be another account's
        self.assertEqual(shown["called"], [])  # but the browser page's copy isn't cut short
        # The copy this card read from the account a moment ago stands in until the write finishes.
        later = self.show({"events": [{"data": {"data": local()}}, {"answer": {"saved": 1}}, {"docs": newer},
                                      {"data": {"data": local(generatedAt="2026-12-04T12:10:00")}}]},
                          {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(self.drawn(later)["devices"], {WIN: OTHER})

    def test_a_save_claude_cancelled_waits_for_a_click(self):
        # Claude cancels a save the card starts on its own until the user has said "always allow".
        events = [{"data": {"data": local()}}, {"refuse": {"code": "cancelled"}}]
        shown = self.show({"events": events}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(len(shown["called"]), 1)
        self.assertEqual(shown["ask"], {"hidden": False, "text": "Show your other computers on the browser page too", "button": "Allow"})
        clicked = self.show({"events": events + [{"press": "askbtn"}, {"answer": {"saved": 1}}]},
                            {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual([c["args"] for c in clicked["called"]], [{"devices": {WIN: OTHER}}] * 2)
        self.assertTrue(clicked["ask"]["hidden"])
        # A "no" from the user isn't asked again, by line or by the next refresh.
        no = self.show({"events": [{"data": {"data": local()}}, {"refuse": {"code": "approval_denied"}},
                                   {"data": {"data": local(generatedAt="2026-12-04T12:10:00")}}]},
                       {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(len(no["called"]), 1)
        self.assertTrue(no["ask"]["hidden"])

    def test_once_saved_before_a_touch_in_the_card_catches_the_browser_page_up(self):
        # The browser page already has this computer list, only older: no line, the next touch saves.
        older = {**OTHER, "data": {**OTHER["data"], "totals": {"sessions": 1, "messages": 2}}}
        newer = stored(WIN, OTHER)
        events = [{"data": {"data": local(devices={WIN: older})}}, {"refuse": {"code": "cancelled"}}]
        shown = self.show({"events": events}, {"uid": "u1", "docs": newer})
        self.assertTrue(shown["ask"]["hidden"])
        touched = self.show({"events": events + [{"message": {"cu": "touch"}}, {"answer": {"saved": 1}}]},
                            {"uid": "u1", "docs": newer})
        self.assertEqual([c["args"] for c in touched["called"]], [{"devices": {WIN: OTHER}}] * 2)
        # Only the drawn page counts, and a touch with nothing to save sends nothing.
        stray = self.show({"events": events + [{"message": {"cu": "touch"}, "from": "elsewhere"}]}, {"uid": "u1", "docs": newer})
        self.assertEqual(len(stray["called"]), 1)
        again = self.show({"events": events + [{"message": {"cu": "touch"}}, {"answer": {"saved": 1}},
                                               {"message": {"cu": "touch"}}]}, {"uid": "u1", "docs": newer})
        self.assertEqual(len(again["called"]), 2)

    def test_a_touch_claude_turned_away_leaves_it_to_the_button(self):
        older = {**OTHER, "data": {**OTHER["data"], "totals": {"sessions": 1, "messages": 2}}}
        events = [{"data": {"data": local(devices={WIN: older})}}, {"refuse": {"code": "cancelled"}},
                  {"message": {"cu": "touch"}}, {"refuse": {"code": "cancelled"}}, {"message": {"cu": "touch"}}]
        shown = self.show({"events": events}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(len(shown["called"]), 2)
        self.assertFalse(shown["ask"]["hidden"])
        pressed = self.show({"events": events + [{"press": "askbtn"}]}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(len(pressed["called"]), 3)

    def test_copies_found_during_a_save_go_with_the_next_touch(self):
        older = {**OTHER, "data": {**OTHER["data"], "totals": {"sessions": 1, "messages": 2}}}
        later = {**OTHER, "data": {**OTHER["data"], "totals": {"sessions": 9, "messages": 99}}}
        events = [{"data": {"data": local(devices={WIN: older})}}, {"refuse": {"code": "cancelled"}},
                  {"message": {"cu": "touch"}}, {"docs": stored(WIN, later)},
                  {"data": {"data": local(generatedAt="2026-12-04T12:05:00", devices={WIN: older})}}, {"wait": 50},
                  {"answer": {"saved": 1}}, {"message": {"cu": "touch"}}, {"answer": {"saved": 1}}]
        shown = self.show({"events": events}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual([c["args"]["devices"][WIN]["data"]["totals"]["messages"] for c in shown["called"]][-1], 99)
        self.assertEqual(len(shown["called"]), 3)

    def test_a_touch_never_starts_the_first_question(self):
        # Never saved on this computer: Claude would ask, so only the line's button does that.
        events = [{"data": {"data": local()}}, {"refuse": {"code": "cancelled"}}, {"message": {"cu": "touch"}}]
        shown = self.show({"events": events}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(len(shown["called"]), 1)
        self.assertFalse(shown["ask"]["hidden"])

    def test_a_rebuild_with_nothing_new_isnt_saved_again(self):
        rebuilt = {**OTHER, "generatedAt": "2026-12-04T14:00:00"}
        shown = self.show({"events": [{"data": {"data": local(devices={WIN: OTHER})}}]},
                          {"uid": "u1", "docs": stored(WIN, rebuilt)})
        self.assertEqual(self.drawn(shown)["devices"], {WIN: rebuilt})
        self.assertEqual(shown["called"], [])  # no question from Claude for the same numbers

    def test_without_the_data_capability_the_card_shows_this_computer(self):
        shown = self.show({"events": [{"data": {"data": local(devices={WIN: OTHER})}}]})
        page = self.drawn(shown)
        self.assertEqual(page["devices"], {})  # the extension's copy may be another Claude account's
        self.assertNotIn("sync", page)
        self.assertEqual(shown["called"], [])

    def test_a_page_from_before_device_sync_shares_nothing(self):
        old = {k: v for k, v in local().items() if k not in ("device", "devices")}
        shown = self.show({"events": [{"data": {"data": old}}]}, {"uid": "u1", "docs": stored(WIN, OTHER)})
        self.assertEqual(shown["store"]["writes"], [])
        self.assertEqual(shown["called"], [])
