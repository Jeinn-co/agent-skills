"""Regression for the model choices users see in the rendered daily-use guide."""
import unittest
import contextlib
import io
import copy
from unittest.mock import patch

import runpy
import tempfile
from pathlib import Path

import html_report
import cursorbench


class LiveChoicesTests(unittest.TestCase):
    """refresh_live swaps in the published Notion choices only when they validate."""

    def setUp(self):
        import guidance_data
        self.data = guidance_data
        saved = (dict(guidance_data.DAILY_CHOICES), list(guidance_data.ROLE_ASSIGNMENTS),
                 set(guidance_data.EXCLUDED_GEMINI_PICKS), copy.deepcopy(guidance_data.KEY_SHARE))

        def restore():
            daily, roles, excluded, key_share = saved
            guidance_data.DAILY_CHOICES.clear(); guidance_data.DAILY_CHOICES.update(daily)
            guidance_data.ROLE_ASSIGNMENTS[:] = roles
            guidance_data.EXCLUDED_GEMINI_PICKS.clear(); guidance_data.EXCLUDED_GEMINI_PICKS.update(excluded)
            guidance_data.KEY_SHARE.clear(); guidance_data.KEY_SHARE.update(key_share)
        self.addCleanup(restore)

    def serve(self, body):
        response = io.BytesIO(body.encode('utf-8'))
        return patch('urllib.request.urlopen', return_value=contextlib.nullcontext(response))

    def test_valid_published_choices_replace_the_bundled_ones_in_the_report(self):
        import json
        live = json.loads((Path(self.data.__file__).with_name('data') / 'personal-choices.json').read_text(encoding='utf-8'))
        live['daily'][1] = {'provider': 'codex', 'model': 'GPT-9 Sol', 'effort': 'low'}
        live['keyShare'] = {
            'tag': {'en': '2026-12-08 · Live Note', 'zh': '2026-12-08 · 即時提示'},
            'items': [{'lead': {'en': 'Test <x>', 'zh': '測試'}, 'body': {'en': 'Run `/compact`.', 'zh': '跑 `/compact`。'}}],
            'sources': [{'label': {'en': 'Ref', 'zh': '來源'}, 'url': 'https://example.com/ref'}],
        }
        with self.serve(json.dumps(live)):
            self.assertTrue(self.data.refresh_live())
        page = html_report.render('')
        self.assertIn('Codex GPT-9 Sol / low.', page)
        self.assertIn('2026-12-08 · 即時提示', page)
        self.assertIn('<b>Test &lt;x&gt;</b> · Run <code>/compact</code>.', page)
        self.assertIn('https://example.com/ref', page)
        self.assertNotIn('CLI defaults', page)

    def test_invalid_or_unreachable_choices_keep_the_bundled_ones(self):
        import json
        before = dict(self.data.DAILY_CHOICES)
        with self.serve('{"daily": [{"provider": "codex", "model": "x", "effort": "low"}]}'):
            self.assertFalse(self.data.refresh_live())
        base = json.loads((Path(self.data.__file__).with_name('data') / 'personal-choices.json').read_text(encoding='utf-8'))
        missing_reviewer = copy.deepcopy(base)
        missing_reviewer['roles'].pop('reviewer')
        missing_security = copy.deepcopy(base)
        missing_security['roles'].pop('security')
        missing_claude = copy.deepcopy(base)
        missing_claude['daily'] = [c for c in missing_claude['daily'] if c['provider'] != 'claude']
        bad_share = copy.deepcopy(base)
        bad_share['keyShare']['sources'] = [{'label': {'en': 'Bad', 'zh': '壞'}, 'url': 'javascript:alert(1)'}]
        for broken in (missing_reviewer, missing_security, missing_claude, bad_share):
            with self.serve(json.dumps(broken)):
                self.assertFalse(self.data.refresh_live())
        with patch('urllib.request.urlopen', side_effect=OSError('offline')):
            self.assertFalse(self.data.refresh_live())
        self.assertEqual(self.data.DAILY_CHOICES, before)


class UsageGuidanceTests(unittest.TestCase):
    def test_now_line_shows_model_and_bold_effort_without_age(self):
        card = html_report.card_html(
            '### CLAUDE\nsession local (6h34m ago)\nmodel claude-opus-5-5\neffort high\n')
        self.assertIn('<code>claude-opus-5-5</code> / <strong>high</strong>', card)
        self.assertNotIn('6h34m', card)
        self.assertNotIn(' · effort ', card)

    def test_my_usage_paragraph_keeps_daily_choices_separate_from_roles(self):
        page = html_report.render("")
        usage = page.split('<h2><span class="l-en">My usage &amp; workflow</span>', 1)[1].split('</section>', 1)[0]
        self.assertIn('Claude Code mainly Opus 5.6 / high', usage)
        self.assertIn('Codex GPT-6.3 Astra / high', usage)
        self.assertIn('Claude Code 主要用 Opus 5.6 / high', usage)
        self.assertIn('Codex GPT-6.3 Astra / high.<br>Antigravity uses Gemini Neon / high.', usage)
        self.assertIn('Codex 用 GPT-6.3 Astra / high。<br>Antigravity 用 Gemini Neon / high。', usage)
        self.assertIn('Gemini Carbon / high', usage)

    def test_qualified_claude_pick_never_uses_fable(self):
        rows = [
            {'model': 'Fable 5.2', 'effort': 'Low', 'score': 54, 'cost': 1},
            {'model': 'Fable 5.2', 'effort': 'Medium', 'score': 57, 'cost': 3},
            {'model': 'Fable 5.2', 'effort': 'High', 'score': 60, 'cost': 4},
            {'model': 'Opus 5.5', 'effort': 'Low', 'score': 48, 'cost': 1},
        ]
        self.assertEqual(cursorbench.pick(rows, 'claude')[0], 'Opus 5.5 Low')
        rows[-1]['score'] = 51
        self.assertEqual(cursorbench.pick(rows, 'claude')[0], 'Opus 5.5 Low')

    def test_hydrogen_all_levels_and_missing_benchmarks(self):
        self.assertEqual(cursorbench.GEMINI_EFFORTS['gemini-4-hydrogen'],
                         ('low', 'medium', 'high', 'xhigh'))
        self.assertEqual(cursorbench.name('agy', 'gemini/gemini-4-hydrogen'), 'Gemini Hydrogen')
        # Empty and null-score source rows must never invent an AA score or a pick.
        for rows in ([], [{'model': 'Gemini Hydrogen', 'effort': 'High', 'score': None, 'cost': None}]):
            with patch.object(cursorbench, 'published', return_value=rows), \
                    patch.object(cursorbench.guidance_data, 'refresh_live', return_value=False):
                self.assertEqual(cursorbench.aa_rows('Gemini Hydrogen'), {})
                self.assertIsNone(cursorbench.pick(rows, 'agy'))
                for effort in cursorbench.GEMINI_EFFORTS['gemini-4-hydrogen']:
                    output = io.StringIO()
                    with patch('sys.argv', ['cursorbench.py', f'agy=gemini-4-hydrogen:{effort}']), contextlib.redirect_stdout(output):
                        self.assertEqual(cursorbench.main(), 0)
                    self.assertIn(f'Gemini Hydrogen  {effort}  not listed', output.getvalue())
                    page = html_report.render('### GEMINI\nmodel   gemini-4-hydrogen\neffort  ' + effort + '\n' + output.getvalue())
                    self.assertIn('gemini-4-hydrogen', page)

    def test_hydrogen_effort_labels_and_known_gemini_constraints(self):
        with tempfile.TemporaryDirectory() as folder, patch('pathlib.Path.home', return_value=Path(folder)), \
                patch('sys.argv', ['session_info.py', 'agy']), contextlib.redirect_stdout(io.StringIO()):
            parse_model = runpy.run_path(str(Path(__file__).with_name('session_info.py')))['agy_model_id']
        for effort, label in (('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('xhigh', 'Extra High')):
            self.assertEqual(parse_model(f'Gemini 4 Hydrogen ({label})'),
                             ('gemini-4-hydrogen', effort))
        row = {'model': 'Gemini Carbon', 'effort': 'Extra High', 'score': 1, 'cost': 1}
        with patch.object(cursorbench, 'published', return_value=[row]):
            self.assertEqual(cursorbench.aa_rows('Gemini Carbon'), {})
            self.assertIsNone(cursorbench.pick([row], 'agy'))
        page = html_report.render('')
        self.assertIn('Gemini Neon / high', page)

    def test_daily_choices_and_roles_render_without_template_edits(self):
        roles = copy.deepcopy(html_report.ROLE_ASSIGNMENTS)
        reviewer = next(role for role in roles if role['role'] == 'Reviewer')
        reviewer['models']['gemini'] = ('Gemini Fixture <script>', 'xhigh')
        choices = {
            'claude': ('Claude Fixture <script>', 'low'),
            'codex': ('Codex Fixture', 'medium'),
            'gemini': ('Gemini Fixture', 'xhigh'),
        }
        with patch.object(html_report, 'ROLE_ASSIGNMENTS', roles), \
                patch.object(html_report, 'DAILY_CHOICES', choices):
            page = html_report.render('')
        self.assertIn('Gemini Fixture &lt;script&gt; / xhigh', page)
        for text in (
            'Claude Code mainly Claude Fixture &lt;script&gt; / low.',
            'Claude Code 主要用 Claude Fixture &lt;script&gt; / low。',
            'Codex Codex Fixture / medium.',
            'Codex 用 Codex Fixture / medium。',
            'Antigravity uses Gemini Fixture / xhigh.',
            'Antigravity 用 Gemini Fixture / xhigh。',
        ):
            with self.subTest(text=text):
                self.assertIn(text, page)
        self.assertNotIn('@@daily_', page)
        self.assertNotIn('@@roles@@', page)

    def test_personal_gemini_policy_excludes_argon_but_keeps_security_carbon(self):
        # Synthetic benchmark rows: even an attractive Argon result is not a personal pick.
        argon = {'model': 'Gemini Argon', 'effort': 'High', 'score': 99, 'cost': 0.01}
        hydrogen = {'model': 'Gemini Hydrogen', 'effort': 'High', 'score': 51, 'cost': 1}
        self.assertEqual(cursorbench.pick([argon, hydrogen], 'agy')[0], 'Gemini Hydrogen High')
        self.assertIsNone(cursorbench.pick([argon], 'agy'))
        by_role = {role['role']: role['models'] for role in html_report.ROLE_ASSIGNMENTS}
        self.assertEqual(by_role['Reviewer']['gemini'], ('Gemini Neon', 'high'))
        self.assertEqual(by_role['Security']['gemini'], ('Gemini Carbon', 'high'))
        page = html_report.render('')
        self.assertNotIn('本機選型草案', page)
        self.assertNotIn('尚未同步 Notion', page)
        workflow = page.split('<h2><span class="l-en">My usage &amp; workflow</span>', 1)[1].split('</section>', 1)[0]
        self.assertNotIn('Antigravity 選型：', workflow)
        self.assertNotIn('Antigravity: daily', workflow)
        self.assertIn('Gemini Neon / high', workflow)
        self.assertIn('Gemini Carbon / high', workflow)
        self.assertIn('data-provider="Claude Code"', workflow)
        self.assertIn('data-provider="Codex"', workflow)
        self.assertIn('data-provider="Antigravity"', workflow)
        self.assertEqual(workflow.count('<tr>'), 5)  # 1 header + 4 workflow rows
        self.assertIn('frontend-design', workflow)
        self.assertIn('impeccable', workflow)
        self.assertIn('ui-ux-pro-max', workflow)
        self.assertIn('playwright-cli', workflow)

    def test_only_fable_has_no_qualified_pick(self):
        rows = [{'model': 'Fable 5.2', 'effort': 'High', 'score': 60, 'cost': 4}]
        self.assertIsNone(cursorbench.pick(rows, 'claude'))


if __name__ == '__main__':
    unittest.main()
