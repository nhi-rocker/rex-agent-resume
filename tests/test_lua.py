"""Exercise the optional module with Rex's own Lua evaluator, without a server."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


LUA = Path(__file__).resolve().parents[1] / "lua"


@unittest.skipUnless(shutil.which("rex"), "requires Rex CLI")
class LuaModule(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copy(LUA / "agent_resume.lua", self.root)
        shutil.copy(LUA / "watch.lua", self.root)

    def check(self, code):
        config = self.root / "init.lua"
        config.write_text(code)
        proc = subprocess.run(
            ["rex", "config", "check", str(config), "--json"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertFalse(report["diagnostics"])
        return report

    def test_default_registers_only_the_status_action(self):
        before = self.check("")
        after = self.check('require("agent_resume").setup()')
        self.assertEqual(before["resume_rules"], after["resume_rules"])
        self.assertEqual([a["name"] for a in after["actions"]], ["agent_resume_status"])

    def test_detection_keeps_exact_matchers_and_native_rules(self):
        report = self.check("""require("agent_resume").setup {
            detect_agy=true, detect_opencode=true, codex_no_daemon=true,
        }""")
        rules = {entry["name"]: entry["rule"] for entry in report["resume_rules"]}
        for name, flag, kind in [
            ("agy", "--conversation", "uuid"),
            ("opencode", "--session", "id"),
        ]:
            self.assertTrue(rules[name]["detect"])
            self.assertEqual(rules[name]["command"], [name, flag, {"match": kind}])
        self.assertEqual(rules["opencode"]["env"]["OPENCODE_DB"], "keep")
        self.assertEqual(rules["codex"]["flags"]["--no-daemon"], "keep")
        self.assertEqual(rules["codex"]["env"]["CODEX_HOME"], "keep")

    def test_status_action_with_simulated_terminal_and_palette(self):
        self.check("""
local run, result, shown
rex.action = function(action) run = action.run end
rex.block.call = function(creator, method)
  assert(creator == "com.superlogical.terminal" and method == "program_resume_records")
  if not result then error("private error") end
  return result
end
rex.ui.pick = function(menu) shown = menu.items[1].title end
require("agent_resume").setup()
local function state() return run({origin="cli"}).state end
assert(state() == "unavailable")
result = {records={}}
assert(state() == "empty")
result.records[1] = {chosen=true, trusted=false}
assert(state() == "untrusted")
result.records[2] = {trusted=true, program="/private/bin/codex", command={"private"}}
assert(state() == "pending")
result.records[2].chosen = true
local summary = run({origin="palette"})
assert(shown == "Selected by Rex: codex")
assert(summary.state == "selected" and summary.command == nil)
result.records[2].program = "private"
assert(run({origin="cli"}).program == "other program")
""")

    def test_watch_uses_events_without_printing_commands(self):
        self.check("""
local callback, output
rex.on = function(name, handler)
  assert(name == "terminal.program_resume_changed")
  callback = handler
end
print = function(...) output = table.concat({...}, " ") end
require("watch")
local ctx = {block_id="block:test"}
callback(ctx,{reason="report",records={{chosen=true,trusted=true,command={"private"}}}})
assert(output == "block:test report trusted report selected")
callback(ctx,{reason="clear"})
assert(output == "block:test clear no selected report")
""")
