import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "jeinn_prepare", ROOT / "plugins" / "jeinn" / "prepare.py"
)
BOOTSTRAP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BOOTSTRAP)


class SharedRuntimeTests(unittest.TestCase):
    def manifest(self, version):
        return json.dumps({"name": "jeinn", "version": version}).encode()

    def archive(self, version):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as bundle:
            for path in ("plugin.json", *BOOTSTRAP.REQUIRED):
                content = b"fixture"
                if path.endswith("plugin.json"):
                    content = self.manifest(version if path == "plugin.json" else "0.6.0")
                bundle.writestr("agent-skills-main/" + path, content)
        return out.getvalue()

    def test_multiple_entries_share_one_install_and_reuse_it_offline(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(Path, "home", return_value=Path(folder)), \
                    mock.patch.object(BOOTSTRAP, "reconnect_reports") as reconnect, \
                    mock.patch.object(BOOTSTRAP, "download", side_effect=[
                        self.manifest("0.7.0"), self.archive("0.7.0")
                    ]) as download:
                paths = [BOOTSTRAP.prepare() for _ in BOOTSTRAP.SKILLS]
            self.assertEqual(download.call_count, 2)
            reconnect.assert_called_once_with(paths[0])
            self.assertEqual(len(set(paths)), 1)
            for name in BOOTSTRAP.SKILLS:
                self.assertTrue((paths[0] / "skills" / name / "SKILL.md").is_file())

            with mock.patch.object(Path, "home", return_value=Path(folder)), \
                    mock.patch.object(BOOTSTRAP, "CHECK_INTERVAL", 0), \
                    mock.patch.object(BOOTSTRAP, "download", side_effect=OSError("offline")):
                self.assertEqual(BOOTSTRAP.prepare(), paths[0])

    def test_manifest_versions_and_entries_agree_across_agents(self):
        package = ROOT / "plugins" / "jeinn"
        versions = {BOOTSTRAP.installed_version(path) for path in (
            package, package / ".claude-plugin", package / ".antigravity-plugin"
        )}
        self.assertEqual(len(versions), 1)
        self.assertEqual({p.parent.name for p in (package / "skills").glob("*/SKILL.md")},
                         set(BOOTSTRAP.SKILLS))

    def test_shared_report_can_take_over_only_the_legacy_jeinn_install(self):
        api = runpy.run_path(str(ROOT / "shared" / "skill_runtime.py"))
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            skill = "ai-usage"
            shared = home / ".agents/jeinn/runtime/skills" / skill
            previous = (
                home / ".codex/plugins/cache/jeinn/jeinn/0.6.0/skills" / skill,
                home / ".claude/plugins/cache/jeinn/jeinn/0.6.0/skills" / skill,
                home / ".gemini/config/plugins/jeinn/skills" / skill,
            )
            with mock.patch.object(Path, "home", return_value=home), \
                    mock.patch.dict(os.environ, {"CODEX_HOME": "", "CLAUDE_CONFIG_DIR": ""}):
                for installed in previous:
                    holder = api["server_identity"](skill, "1.36.0", installed)
                    self.assertTrue(api["server_owned_by"](holder, shared), installed)
                unrelated = home / ".codex/plugins/cache/other/jeinn/0.6.0/skills" / skill
                holder = api["server_identity"](skill, "1.36.0", unrelated)
                self.assertFalse(api["server_owned_by"](holder, shared))
