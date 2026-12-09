import importlib.util
import io
import contextlib
import os
import shutil
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "ai-cli-version" / "run.py"


def load():
    spec = importlib.util.spec_from_file_location("ai_cli_version_run", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ParallelCheckTests(unittest.TestCase):
    def test_all_tools_start_together_and_output_stays_in_tool_order(self):
        run = load()
        barrier = threading.Barrier(5, timeout=3)

        def check(name):
            barrier.wait()
            return name + "\tchecked\n"

        out = io.StringIO()
        with mock.patch.object(run, "check_tool", side_effect=check), \
                mock.patch.object(sys, "argv", [str(SCRIPT)]), \
                mock.patch.object(run, "output_format", return_value="md"), \
                mock.patch.object(run, "selected_tools", return_value=list(run.CHECKS)), \
                contextlib.redirect_stdout(out):
            run.main()
        lines = out.getvalue().splitlines()
        rows = lines[1:lines.index("### SUMMARY")]
        self.assertEqual(rows, [name + "\tchecked" for name in run.CHECKS])


class SavedReportTests(unittest.TestCase):
    def test_reload_uses_saved_lines_instead_of_stale_html_without_checking_tools(self):
        run = load()
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / 'report.html'
            lines = Path(folder) / 'report.lines'
            page.write_text('obsolete presentation')
            lines.write_text('["### ai-cli-version old", "codex\\tinstalled=1\\tlatest=1\\tstatus=up to date"]')
            with mock.patch.object(run, 'PAGE', str(page)), mock.patch.object(run, 'LINES', str(lines)), \
                    mock.patch.object(run, 'check_tool', side_effect=AssertionError('reload must not check tools')):
                rendered = run.saved_page()
            self.assertNotIn('obsolete presentation', rendered)
            self.assertIn('Codex', rendered)
            self.assertIn('ai-cli-version ' + run.VERSION, rendered)


class InvalidatedReportTests(unittest.TestCase):
    def test_warns_for_changed_report_files_or_a_removed_running_copy(self):
        run = load()
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "plugins/cache/jeinn/jeinn"
            usage = cache / "0.5.0/skills/ai-usage"
            checker = cache / "0.5.0/skills/ai-cli-version"
            updated_usage = cache / "0.5.1/skills/ai-usage"
            for source in (usage, checker):
                source.mkdir(parents=True)
                (source / "run.py").write_text("# original\n", encoding="utf-8")
                (source / "SKILL.md").write_text(
                    '---\nmetadata:\n  version: "1.0.0"\n---\n', encoding="utf-8")
            usage_ping = run.server_identity("ai-usage", "1.0.0", usage)
            checker_ping = run.server_identity("ai-cli-version", "1.0.0", checker)
            with mock.patch.object(run, "ping", return_value=usage_ping), \
                    mock.patch.object(run, "PING", checker_ping):
                before = run.report_page_sources()
            shutil.copytree(usage, updated_usage)
            self.assertEqual(run.report_update_effects(before), ([], {}))

            (updated_usage / "run.py").write_text("# changed\n", encoding="utf-8")
            with mock.patch.object(Path, "home", return_value=Path(folder)):
                invalidated, replacements = run.report_update_effects(before)
            self.assertEqual(invalidated, ["ai-usage"])
            self.assertEqual(replacements, {"ai-usage": (
                (updated_usage / "run.py").resolve(),
                run.report_token(run.server_identity("ai-usage", "1.0.0", updated_usage)),
            )})

            (checker / "run.py").unlink()
            with mock.patch.object(Path, "home", return_value=Path(folder)):
                invalidated, replacements = run.report_update_effects(before)
            self.assertEqual(invalidated, ["ai-usage", "ai-cli-version"])
            self.assertEqual(set(replacements), {"ai-usage"})


class SummaryTests(unittest.TestCase):
    def summary(self, text):
        spec = importlib.util.spec_from_file_location("ai_cli_version_html", SCRIPT.parent / "html_report.py")
        html_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(html_report)
        return html_report.summary(text.splitlines())

    def test_outdated_tools_get_summary_and_prompt(self):
        self.assertEqual(self.summary(
            "### skipped grok\n"
            "claude\tinstalled=1\tstatus=up to date\n"
            "codex\tinstalled=1\tstatus=update available\n"
            "muse\tinstalled=1\tstatus=update available\n"), [
            "> **→ 2 updates available:** Codex, Muse Code.",
            "_Not checked (setup): Grok Build_",
            "",
            "**Update the 2 outdated CLIs now?**",
            "`[y]` Update all · `[Esc]` Skip"])

    def test_all_current_has_no_prompt(self):
        self.assertEqual(self.summary("claude\tinstalled=1\tstatus=up to date\nagy\tnot installed\n"),
                         ["> **All up to date.**"])

    def test_served_page_decides_so_chat_has_no_prompt(self):
        spec = importlib.util.spec_from_file_location("ai_cli_version_html", SCRIPT.parent / "html_report.py")
        html_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(html_report)
        self.assertEqual(html_report.summary(["codex\tinstalled=1\tstatus=update available"], prompt=False),
                         ["> **→ 1 update available:** Codex."])


class CodexDaemonTests(unittest.TestCase):
    def check(self, installed, latest, daemon):
        run = load()
        out = io.StringIO()
        with mock.patch.object(run, "argv", return_value=["codex", "--version"]), \
                mock.patch.object(run, "run", return_value="codex-cli " + installed), \
                mock.patch.object(run, "npm_package", return_value=({"latest": latest}, {})), \
                mock.patch.object(run, "codex_daemon", return_value=run.parse_version(daemon)), \
                contextlib.redirect_stdout(out):
            run.check_codex()
        return out.getvalue().strip()

    def test_stale_daemon_alone_is_an_update(self):
        line = self.check("0.170.0", "0.170.0", "0.160.1")
        self.assertIn("status=update available", line)
        self.assertIn("update_cmd=codex app-server daemon update", line)
        self.assertIn("daemon=0.160.1", line)

    def test_outdated_cli_updates_cli_then_daemon(self):
        line = self.check("0.160.1", "0.170.0", "0.160.1")
        self.assertIn("update_cmd=codex update; codex app-server daemon update", line)

    def test_current_daemon_changes_nothing(self):
        line = self.check("0.170.0", "0.170.0", "0.170.0")
        self.assertIn("status=up to date", line)
        self.assertIn("update_cmd=codex update", line)

    def test_rows_render_with_and_without_a_lagging_daemon(self):
        spec = importlib.util.spec_from_file_location("ai_cli_version_html", SCRIPT.parent / "html_report.py")
        html_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(html_report)
        page = html_report.render([
            "claude\tinstalled=1.0.0\tlatest=1.0.0\tstatus=up to date",
            "codex\tinstalled=0.170.0\tlatest=0.170.0\tstatus=update available\tdaemon=0.160.1"])
        self.assertIn("daemon 0.160.1", page)

    def test_update_plan_runs_only_known_codex_steps_in_order(self):
        run = load()
        with mock.patch.object(run, "argv", side_effect=lambda *a: list(a)):
            plan = run.update_plan("codex", "codex update; codex app-server daemon update; rm -rf x")
        self.assertEqual([args for args, _ in plan],
                         [["codex", "update"], ["codex", "app-server", "daemon", "update"]])

    def test_windows_breakaway_error_prompts_user_to_run_in_powershell(self):
        run = load()
        calls = []

        def fake_run_cmd(args, timeout, extra_env=None, on_line=lambda line: None):
            calls.append(args)
            on_line("Error: failed to spawn detached app-server process (the Windows host job must allow breakaway)")
            on_line("Access is denied. (os error 5)")
            return {"ok": False, "error": "Access is denied. (os error 5)"}

        with mock.patch.object(run.os, "name", "nt"), \
                mock.patch.object(run, "run_cmd", side_effect=fake_run_cmd):
            res = run.run_step(["codex.exe", "app-server", "daemon", "update"], {}, lambda _: None)
        self.assertFalse(res["ok"])
        self.assertEqual(calls, [["codex.exe", "app-server", "daemon", "update"]])
        self.assertIn("codex app-server daemon update", res["error"])
        self.assertIn("PowerShell", res["error"])
        self.assertEqual(res.get("manual_command"), "codex app-server daemon update")

    def test_non_windows_and_other_daemon_errors_keep_original_message(self):
        run = load()

        def fake_run_cmd(args, timeout, extra_env=None, on_line=lambda line: None):
            on_line("must allow breakaway")
            return {"ok": False, "error": "Access is denied. (os error 5)"}

        with mock.patch.object(run.os, "name", "posix"), \
                mock.patch.object(run, "run_cmd", side_effect=fake_run_cmd):
            res = run.run_step(["codex", "app-server", "daemon", "update"], {}, lambda _: None)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "Access is denied. (os error 5)")
        self.assertNotIn("manual_command", res)

        with mock.patch.object(run.os, "name", "nt"), \
                mock.patch.object(run, "run_cmd", return_value={"ok": False, "error": "network timeout"}):
            res = run.run_step(["codex.exe", "app-server", "daemon", "update"], {}, lambda _: None)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "network timeout")
        self.assertNotIn("manual_command", res)


@unittest.skipIf(os.name == "nt", "POSIX fake executables are used")
class AntigravityCheckTests(unittest.TestCase):
    PAGE = "Antigravity CLI auto updater is running! Stable Version: 1.2.15. Rolled out to 40%"

    def check(self, agy_source=None, page=PAGE):
        run = load()
        with tempfile.TemporaryDirectory() as home:
            if agy_source is not None:
                cli = Path(home) / ".gemini" / "bin" / "agy"
                cli.parent.mkdir(parents=True)
                cli.write_text("#!%s\n%s" % (sys.executable, agy_source), encoding="utf-8")
                cli.chmod(cli.stat().st_mode | stat.S_IXUSR)
            fetch = (mock.patch.object(run, "get_text", side_effect=page) if isinstance(page, Exception)
                     else mock.patch.object(run, "get_text", return_value=page))
            release = mock.patch.object(run, "get_json", side_effect=OSError("release unavailable"))
            out = io.StringIO()
            with mock.patch.object(run, "HOME", home), fetch, release, contextlib.redirect_stdout(out):
                run.check_agy()
            return out.getvalue().strip()

    def test_not_installed_when_only_the_ide_launcher_exists(self):
        self.assertEqual(self.check(None), "agy\tnot installed")

    def test_update_available_uses_the_full_path(self):
        line = self.check('import os\nassert os.environ.get("AGY_CLI_DISABLE_AUTO_UPDATE") == "1"\nprint("1.2.14")\n')
        self.assertIn("installed=1.2.14", line)
        self.assertIn("latest=1.2.15", line)
        self.assertIn("status=update available", line)
        self.assertIn("released=?", line)
        self.assertIn("rolled out to 40%", line)
        self.assertRegex(line, r"update_cmd=/\S+/\.gemini/bin/agy update")

    def test_updater_down_is_a_failed_row(self):
        line = self.check('print("1.2.14")\n', page=OSError("network down"))
        self.assertTrue(line.startswith("agy\tcheck failed ("), line)

    def test_unrecognised_version_is_a_failed_row(self):
        line = self.check('print("garbage")\n')
        self.assertTrue(line.startswith("agy\tcheck failed ("), line)


class UpstreamPluginDetectionTests(unittest.TestCase):
    def test_detects_nested_plugin_manifests_from_marketplace_sources(self):
        skill_dir = str(SCRIPT.parent)
        if skill_dir not in sys.path:
            sys.path.insert(0, skill_dir)
        spec = importlib.util.spec_from_file_location("ai_cli_version_standalone", SCRIPT.parent / "standalone_skills.py")
        standalone = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(standalone)

        files = {
            ".claude-plugin/marketplace.json": {"plugins": [{"name": "obsidian", "source": "./plugins/obsidian"}]},
            ".agents/plugins/marketplace.json": {"plugins": [{"name": "obsidian", "source": {"source": "local", "path": "./plugins/obsidian"}}]},
            "plugins/obsidian/.antigravity-plugin/plugin.json": {"name": "obsidian"},
        }

        class FakeClient:
            def exists(self, _repo, rel):
                return rel in files

            def fetch_json(self, _repo, rel):
                return (files.get(rel), None)

        self.assertEqual(
            standalone._detect_upstream_plugins(FakeClient(), "obsidianmd/obsidian-skills"),
            ["claude", "codex", "agy"],
        )


if __name__ == "__main__":
    unittest.main()
