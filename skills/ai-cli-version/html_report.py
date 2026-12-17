"""Render run.py's check lines and plugin inventory as one self-contained HTML page.

No external requests: the page only shows what run.py and plugins.py collected.
"""
import datetime
import html
import re
import sys
from pathlib import Path
import json

SKILL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_DIR))
from _proc import TOOL_NAMES
from plugins import jeinn_runtime_versions
from report_i18n import ReportI18n

I18N = ReportI18n(SKILL_DIR, "ai-cli-version-lang")

NAMES = {"claude": "Claude Code", "codex": "Codex", "grok": "Grok Build", "muse": "Muse Code",
         "agy": "Antigravity", **TOOL_NAMES}
# Product marks from AI Model Compare (src/logos.ts).
LOGOS = json.loads((SKILL_DIR / "data/logos.json").read_text(encoding="utf-8"))
COMPARE = "https://jeinn-co.github.io/ai-model-compare/"


def esc(text):
    return html.escape(str(text), quote=True)


bi = I18N.bi


def parse(lines):
    version, skipped, rows = "?", [], []
    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("### ai-cli-version "):
            version = line.split()[-1]
        elif line.startswith("### skipped "):
            skipped = [NAMES.get(n, n) for n in line.split()[-1].split(",")]
        elif "\t" in line:
            name, _, rest = line.partition("\t")
            if name not in NAMES:
                continue
            if "=" not in rest:
                rows.append({"name": name, "note": rest.strip()})
                continue
            fields = dict(part.split("=", 1) for part in rest.split("\t") if "=" in part)
            fields["name"] = name
            rows.append(fields)
    return version, skipped, rows


def summary(lines, prompt=True):
    """The chat lines: the → summary, any `Not checked` line, and the y/Esc prompt
    (left out when the served page's own Update buttons decide)."""
    _, skipped, rows = parse(lines)
    outdated = [NAMES[r["name"]] for r in rows
                if r.get("status") == "update available" and r.get("update_cmd") != ""]
    manual = [NAMES[r["name"]] for r in rows
              if r.get("status") == "update available" and r.get("update_cmd") == ""]
    failed = [NAMES[r["name"]] for r in rows if r.get("note") not in (None, "not installed")]
    n, m = len(outdated), len(manual)
    if n:
        out = ["> **→ %d update%s available:** %s." % (n, "" if n == 1 else "s", ", ".join(outdated))]
        if manual:
            out.append("_Manual update available: %s_" % ", ".join(manual))
    elif m:
        out = ["> **→ %d manual update%s available:** %s." % (m, "" if m == 1 else "s", ", ".join(manual))]
    elif failed:
        out = ["> **Check failed:** %s." % ", ".join(failed)]
    else:
        out = ["> **All up to date.**"]
    if failed and (n or m):
        out.append("_Check failed: %s_" % ", ".join(failed))
    if skipped:
        out.append("_Not checked (setup): %s_" % ", ".join(skipped))
    if n and prompt:
        out.append("")
        out.append("**Update the %s now?**" % ("1 outdated CLI" if n == 1 else "%d outdated CLIs" % n))
        out.append("`[y]` Update all · `[Esc]` Skip")
    return out


def logo(cli, suffix=""):
    entry = LOGOS.get(cli)
    if not entry:
        return ""
    svg = entry["svg"]
    if suffix:
        svg = re.sub(r'\bid="([^"]+)"', lambda m: 'id="%s%s"' % (m.group(1), suffix), svg)
        svg = re.sub(r'url\(#([^)]+)\)', lambda m: 'url(#%s%s)' % (m.group(1), suffix), svg)
    cls = "logo logo-adaptive" if entry.get("adaptive") else "logo"
    return '<svg class="%s" viewBox="0 0 24 24" aria-hidden="true">%s</svg>' % (cls, svg)


# The cells of a row that is being checked; the served page also puts it into a row whose
# last check timed out, while that tool is checked again.
SKELETON = '<td colspan="3"><div class="skel"></div></td>'


def row(r, loading=False):
    """One tool's <tr>; `loading` draws the skeleton instead of its versions."""
    label = logo(r["name"]) + esc(NAMES[r["name"]])
    # data-row lets the served page swap one row after a check or an update.
    row_id = ' data-row="%s"' % esc(r["name"])
    if loading:
        return "<tr%s><td>%s</td>%s</tr>" % (row_id, label, SKELETON)
    if "note" in r:
        kind = "muted" if r["note"] == "not installed" else "bad"
        # data-timeout: the served page checks this tool again with a longer budget.
        late = ' data-timeout' if "timed out after" in r["note"] else ""
        return ('<tr%s%s><td>%s</td><td colspan="2" class="%s">%s</td>'
                '<td><span class="badge %s">%s</span></td></tr>'
                % (row_id, late, label, kind, bi('not_installed') if kind == "muted" else esc(r["note"]), kind,
                   bi('not_installed') if kind == "muted" else bi('check_failed')))
    released = r.get("released", "?")
    github = r["name"] in ("agy", "gh", "gk")
    release_label = "github_release" if github and released != "?" else "released"
    if r["name"] == "grok" and released != "?":
        released = "≤ " + released + " *"
    status = r.get("status", "?")
    update_cmd = r.get("update_cmd", "")
    if status == "update available":
        command = ' <code>%s</code>' % esc(update_cmd) if update_cmd else ""
        badge = '<span class="badge up">%s</span>%s' % (bi('update_badge'), command)
    elif status == "up to date":
        badge = '<span class="badge ok">%s</span>' % bi('up_to_date')
    else:
        badge = '<span class="badge muted">%s</span>' % esc(status)
    # data-tool marks rows the served page gives an Update button; a tool CLI installed
    # by hand has no updater to run.
    updatable = status == "update available" and update_cmd
    marker = row_id + (' data-tool="%s"' % esc(r["name"]) if updatable else "")
    # A tool CLI's channel names where it was installed from.
    channel_label = 'installed_via' if r["name"] in TOOL_NAMES else 'channel'
    # Codex's background daemon updates separately; show it only when it lags the CLI.
    daemon = r.get("daemon")
    lag = (' <div class="sub">daemon %s</div>' % esc(daemon)
           if daemon and daemon != r.get("installed") else "")
    return ("<tr%s><td>%s</td><td><b>%s</b> <span class=\"sub\">%s</span>%s</td>"
            "<td><b>%s</b> <span class=\"sub\">%s %s</span></td><td>%s"
            "<div class=\"sub\">%s %s</div></td></tr>"
            % (marker, label, esc(r.get("installed", "?")), esc(r.get("installed_at", "?")), lag,
               esc(r.get("latest", "?")), bi(release_label), esc(released), badge, bi(channel_label), esc(r.get("channel", "?"))))


def row_html(lines):
    """The <tr> for the one tool in `lines` (that tool's check output)."""
    return row(parse(lines)[2][0])


TREE_CATEGORIES = (
    ("skills", "tree_skills"),
    ("commands", "tree_commands"),
    ("agents", "tree_agents"),
    ("rules", "tree_rules"),
    ("hooks", "tree_hooks"),
    ("mcpServers", "tree_mcp"),
)


CHEVRON_SVG = (
    '<svg class="acc-chev" viewBox="0 0 12 12" aria-hidden="true">'
    '<path d="M4.25 2.5L7.75 6L4.25 9.5"/></svg>'
)


def _render_plugin_accordion(contents, panel_id, plugin_name, skill_versions):
    """Return (summary_meta_html, chevron_btn_html, panel_row_html) for a plugin accordion."""
    if not isinstance(contents, dict) or not contents:
        return "", "", ""
    summary_parts = []
    sections = []
    for key, i18n_key in TREE_CATEGORIES:
        items = contents.get(key) or []
        if not items:
            continue
        summary_parts.append("%d %s" % (len(items), bi(i18n_key)))
        tags = []
        for item in items:
            version = skill_versions.get(item) if key == "skills" else None
            label = "%s %s" % (item, version) if version else item
            detail = ' <span class="sub">%s</span>' % esc(version) if version else ""
            tags.append('<li class="acc-tag" title="%s">%s%s</li>' % (esc(label), esc(item), detail))
        more_toggle = (
            '<label class="acc-more"><input type="checkbox" hidden>'
            '<span class="acc-l-more">%s</span><span class="acc-l-less">%s</span></label>'
            % (bi("acc_show_all", count=len(items)), bi("acc_show_less"))
            if len(items) > 18
            else ""
        )
        sections.append(
            '<div class="acc-sec">'
            '<div class="acc-sec-head"><span>%s</span>'
            '<span class="acc-sec-count">%d</span></div>'
            '<ul class="acc-tags">%s</ul>%s'
            '</div>'
            % (bi(i18n_key), len(items), "".join(tags), more_toggle)
        )
    if not sections:
        return "", "", ""
    meta_html = '<div class="acc-meta">%s</div>' % " · ".join(summary_parts)
    btn_html = (
        '<button type="button" class="acc-btn" aria-expanded="false" '
        'aria-controls="%s" aria-label="Toggle %s contents">%s</button>'
        % (esc(panel_id), esc(plugin_name), CHEVRON_SVG)
    )
    panel_row = (
        '<tr class="acc-panel" id="%s" hidden>'
        '<td colspan="5"><div class="acc-body">%s</div></td>'
        '</tr>'
        % (esc(panel_id), "".join(sections))
    )
    return meta_html, btn_html, panel_row


def _plugin_reason(plugin):
    code = plugin.get("reason_code") or ""
    if not code:
        return bi("plugins_not_updatable")
    try:
        return bi(code, detail=esc(plugin.get("reason_detail") or ""))
    except KeyError:
        return esc(code)


def _dot(kind, label_key):
    label = I18N.text(label_key)
    return '<span class="dot %s" role="img" title="%s" aria-label="%s"></span>' % (kind, esc(label), esc(label))


def _legend(items):
    parts = [
        '<span class="legend-item"><span class="dot %s" aria-hidden="true"></span><span>%s</span></span>'
        % (kind, bi(key))
        for kind, key in items
    ]
    return '<div class="legend" aria-label="Status legend">%s</div>' % "".join(parts)


def _render_plugin_group(g, cross_index, runtime_cache=None):
    """Render one agent's plugin group card."""
    agent = g["agent"]
    g_plugins = g.get("plugins") or []
    g_outdated = [
        p for p in g_plugins if p.get("updatable") and p.get("update_status") == "update_available"
    ]
    if g.get("error"):
        meta_text = '<span class="badge bad">%s</span>' % bi("check_failed")
    elif g_outdated:
        meta_text = bi("plugins_group_count", count=len(g_plugins), outdated=len(g_outdated))
    else:
        meta_text = bi("plugins_group_count_ok", count=len(g_plugins))
    meta_parts = ['<span>%s</span>' % meta_text]
    if g_outdated:
        meta_parts.append(
            '<button type="button" class="plg-up plg-group-up" data-agent="%s" hidden>%s</button>'
            % (esc(agent), bi("plugins_update_group", count=len(g_outdated)))
        )
    head = (
        '<div class="plugin-group-head">'
        '<div class="plugin-group-title">%s%s</div>'
        '<div class="plugin-group-meta">%s</div>'
        '</div>'
        % (logo(agent, "-plg"), esc(g.get("name") or NAMES.get(agent, agent)), "".join(meta_parts))
    )

    if g.get("error"):
        body = '<div class="note" style="margin:12px;box-shadow:none">%s</div>' % bi(
            "plugins_error", error=esc(g["error"])
        )
    elif not g_plugins:
        body = '<div class="note" style="margin:12px;box-shadow:none">%s</div>' % bi("plugins_empty_group")
    else:
        tr_list = []
        for idx, p in enumerate(g_plugins):
            id_sub = (
                '<div class="plugin-id">%s</div>' % esc(p["id"])
                if p.get("id") and p["id"] != p.get("name")
                else ""
            )
            disabled_pill = (
                ' <span class="pill">%s</span>' % bi("plugins_disabled")
                if not p.get("enabled")
                else ""
            )
            scope_pill = (
                '<div><span class="pill">%s</span></div>' % bi("plugins_scope", scope=esc(p["scope"]))
                if p.get("scope")
                else ""
            )
            up_status = p.get("update_status") or ("not_updatable" if not p.get("updatable") else "unknown")
            latest_ver = p.get("latest_version")
            repo_url = p.get("repo_url")
            repo_link = (
                '<div><a class="plugin-latest-link" href="%s/releases" target="_blank" rel="noopener">%s</a></div>'
                % (esc(repo_url), bi("plugins_changelog"))
                if repo_url
                else ""
            )
            if latest_ver:
                jump_badge = (
                    ' <span class="badge bad">%s</span>' % bi("plugins_major_jump")
                    if p.get("version_jump") == "major"
                    else ""
                )
                latest_cell = '<b>%s</b>%s%s' % (esc(latest_ver), jump_badge, repo_link)
            elif up_status == "check_failed":
                err_note = esc(p.get("check_error") or "")
                latest_cell = '<span class="badge bad">%s</span>%s%s' % (
                    bi("plugins_check_failed"),
                    '<div class="sub">%s</div>' % err_note if err_note else "",
                    repo_link,
                )
            else:
                latest_cell = '<span class="muted">—</span>' + repo_link

            if p.get("updatable"):
                if up_status == "update_available":
                    action_cell = (
                        '<div class="plugin-act-stack">'
                        '<span class="badge up">%s</span>'
                        '<button type="button" class="plg-up plg-row-up" data-plugin-key="%s" hidden>%s</button>'
                        '<span class="plugin-static-cmd"><code>%s</code></span>'
                        '</div>'
                        % (bi("update_badge"), esc(p["key"]), bi("update"), esc(p.get("command_preview") or ""))
                    )
                elif up_status == "up_to_date":
                    action_cell = _dot("ok", "up_to_date")
                else:
                    action_cell = (
                        '<div class="plugin-act-stack">'
                        '<button type="button" class="plg-up plg-row-up secondary" data-plugin-key="%s" hidden>%s</button>'
                        '<span class="plugin-static-cmd"><code>%s</code></span>'
                        '</div>'
                        % (esc(p["key"]), bi("update"), esc(p.get("command_preview") or ""))
                    )
            else:
                action_cell = '<div class="plugin-reason">%s</div>' % _plugin_reason(p)
            panel_id = "acc-%s-%d" % (agent, idx)
            pname = p.get("name") or p.get("id") or "?"
            rt_key = (p.get("short_name"), p.get("repo_url"), p.get("version"))
            if runtime_cache is not None and rt_key in runtime_cache:
                runtime_version, skill_versions = runtime_cache[rt_key]
            else:
                runtime_version, skill_versions = jeinn_runtime_versions(p)
                if runtime_cache is not None:
                    runtime_cache[rt_key] = (runtime_version, skill_versions)
            contents = p.get("contents") or {}
            if skill_versions:
                skills = set(contents.get("skills") or []) | skill_versions.keys()
                contents = {**contents, "skills": sorted(skills, key=str.lower)}
            acc_meta, acc_btn, acc_panel = _render_plugin_accordion(contents, panel_id, pname, skill_versions)
            if runtime_version:
                installed_cell = (
                    '<div><b>%s</b></div><div class="sub">%s</div>'
                    % (
                        bi("plugins_shell_version", version=esc(p.get("version") or "?")),
                        bi("plugins_shared_runtime", version=esc(runtime_version)),
                    )
                )
            else:
                installed_cell = '<b>%s</b>' % esc(p.get("version") or "?")
            acc_attrs = (
                ' class="acc-row" data-acc-target="%s" data-open="false"' % esc(panel_id)
                if acc_panel
                else ""
            )
            key_name = (p.get("short_name") or p.get("name") or "").lower()
            others = [
                "%s (%s)" % (NAMES.get(oa, oa), ov)
                for oa, ov in cross_index.get(key_name, [])
                if oa != agent
            ]
            multi_agent = "1" if others else "0"
            also_html = (
                '<div class="sub">%s</div>' % bi("plugins_also_in", others=esc(", ".join(others)))
                if others
                else ""
            )
            first_cell = (
                '<div class="acc-head">%s<div><div class="plugin-name">%s%s</div>%s%s%s</div></div>'
                % (acc_btn, esc(pname), disabled_pill, id_sub, acc_meta, also_html)
                if acc_panel
                else '<div class="plugin-name">%s%s</div>%s%s' % (esc(pname), disabled_pill, id_sub, also_html)
            )
            tr_list.append(
                '<tr%s data-plugin-row="%s" data-plugin-agent="%s" data-updatable="%s" data-update-status="%s" data-multi-agent="%s">'
                '<td>%s</td>'
                '<td class="plugin-ver-cell">%s</td>'
                '<td>%s</td>'
                '<td class="plugin-source">%s%s</td>'
                '<td class="plugin-act-cell">%s</td>'
                '</tr>%s'
                % (
                    acc_attrs,
                    esc(p["key"]),
                    esc(agent),
                    "1" if p.get("updatable") else "0",
                    esc(up_status),
                    multi_agent,
                    first_cell,
                    installed_cell,
                    latest_cell,
                    esc(p.get("source") or "—"),
                    scope_pill,
                    action_cell,
                    acc_panel,
                )
            )
        body = (
            '<div class="plugin-table-wrap"><table><thead><tr>'
            '<th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th>'
            '</tr></thead><tbody>%s</tbody></table></div>'
            % (
                bi("plugins_col_plugin"),
                bi("plugins_col_version"),
                bi("plugins_col_latest"),
                bi("plugins_col_source"),
                bi("plugins_col_action"),
                "".join(tr_list),
            )
        )
    return '<div class="plugin-group" data-agent="%s">%s%s</div>' % (esc(agent), head, body)


def render_plugin_group_html(group):
    """Render one standalone agent group card (used during progressive per-agent refresh)."""
    return _render_plugin_group(group, {})


def render_plugins_panel(plugins_data=None, loading=False):
    """Render the Agent Plugins tab panel (grouped by agent) and embedded JSON payload."""
    if loading or plugins_data is None:
        return (
            '<p class="summary muted">%s</p>'
            '<div class="note"><div class="skel"></div></div>'
            '<script type="application/json" id="plugins-data">{"groups":[],"skipped":[]}</script>'
            % bi("plugins_checking")
        )

    groups = plugins_data.get("groups") or []
    skipped = plugins_data.get("skipped") or []
    total = sum(len(g.get("plugins") or []) for g in groups)
    outdated = sum(
        1
        for g in groups
        for p in (g.get("plugins") or [])
        if p.get("updatable") and p.get("update_status") == "update_available"
    )
    errors = [g["name"] for g in groups if g.get("error")]

    if not groups:
        summary_html = '<p class="summary muted">%s</p>' % bi("plugins_none")
    elif outdated:
        summary_html = '<p class="summary up">%s</p>' % bi(
            "plugins_summary",
            agents=len(groups),
            agent_suffix="" if len(groups) == 1 else "s",
            total=total,
            outdated=outdated,
            outdated_suffix="" if outdated == 1 else "s",
        )
    else:
        kind = "bad" if errors and not total else "ok"
        summary_html = '<p class="summary %s">%s</p>' % (
            kind,
            bi(
                "plugins_summary_all_current",
                agents=len(groups),
                agent_suffix="" if len(groups) == 1 else "s",
                total=total,
            ),
        )

    # Index same-named plugins across agents so each row can show cross-agent presence & version.
    cross_index = {}
    for g in groups:
        g_agent = g["agent"]
        for p in g.get("plugins") or []:
            key_name = (p.get("short_name") or p.get("name") or "").lower()
            if key_name:
                cross_index.setdefault(key_name, []).append((g_agent, p.get("version") or "?"))

    runtime_cache = {}
    cards = [_render_plugin_group(g, cross_index, runtime_cache) for g in groups]

    skipped_html = ""
    if skipped:
        skipped_names = ", ".join(NAMES.get(a, a) for a in skipped)
        skipped_html = '<div id="plugins-foot"><p class="foot">%s</p></div>' % bi(
            "plugins_skipped_clis", names=esc(skipped_names)
        )

    view_bar = (
        '<div class="view-bar" role="group" aria-label="Plugin view">'
        '<button type="button" class="view-btn" data-plugin-view="all" aria-pressed="true">%s</button>'
        '<button type="button" class="view-btn" data-plugin-view="outdated" aria-pressed="false">%s</button>'
        '<button type="button" class="view-btn" data-plugin-view="shared" aria-pressed="false">%s</button>'
        '</div>'
        % (bi("plugins_view_all"), bi("plugins_view_outdated"), bi("plugins_view_shared"))
    ) if groups else ""

    legend_html = _legend([
        ("ok", "legend_ok_skill"),
        ("up", "legend_up"),
        ("bad", "legend_bad"),
    ]) if groups else ""

    payload = json.dumps(plugins_data, ensure_ascii=False).replace("<", "\\u003c")
    return (
        summary_html
        + view_bar
        + legend_html
        + '<div id="plugin-result-banner" class="plugin-result-banner" hidden></div>'
        + '<div class="plugin-groups">'
        + "".join(cards)
        + '</div>'
        + skipped_html
        + '<script type="application/json" id="plugins-data">'
        + payload
        + '</script>'
    )


def render_skills_panel(skills_data=None, loading=False):
    """Render the Standalone Skills tab panel."""
    if loading or skills_data is None:
        return (
            '<p class="summary muted">%s</p>'
            '<div class="note"><div class="skel"></div></div>'
            % bi("skills_checking")
        )
    skills = skills_data.get("skills") or []
    if not skills:
        return (
            '<p class="summary muted">%s</p>'
            '<div id="skill-result-banner" class="plugin-result-banner" hidden></div>'
            % bi("skills_empty")
        )

    total = len(skills)
    github_count = sum(1 for s in skills if s.get("origin") == "github")
    with_plugin = sum(1 for s in skills if s.get("has_upstream_plugin"))
    outdated = sum(1 for s in skills if s.get("update_status") == "update_available")

    if outdated:
        summary_html = '<p class="summary up">%s</p>' % bi(
            "skills_summary_outdated",
            total=total,
            outdated=outdated,
            outdated_suffix="" if outdated == 1 else "s",
            with_plugin=with_plugin,
        )
    else:
        summary_html = '<p class="summary ok">%s</p>' % bi(
            "skills_summary",
            total=total,
            github=github_count,
            with_plugin=with_plugin,
        )

    shared_rows = []
    separate_rows = []
    for s in skills:
        key = s.get("key") or s["name"]
        ver_sub = '<div class="plugin-id">v%s</div>' % esc(s["version"]) if s.get("version") else ""
        mode = s.get("install_mode") or "unlinked"
        agents = s.get("agents") or []
        linked = [NAMES.get(a, a) for a in (s.get("linked_agents") or [])]
        direct_keys = s.get("direct_agents")
        if direct_keys is None:
            direct_keys = ["agy", "codex"] if mode == "shared_direct" else []
        direct = [NAMES.get(a, a) for a in direct_keys]
        separate = [NAMES.get(a, a) for a in (s.get("separate_agents") or [])]
        primary_key = s.get("primary")
        primary_name = (
            bi("skills_shared_hub")
            if primary_key == "shared"
            else esc(NAMES.get(primary_key, primary_key))
            if primary_key
            else ""
        )

        lines = []
        if mode == "separate":
            if separate:
                lines.append('<div>%s</div>' % bi("skills_separate_label", agents=esc(", ".join(separate))))
        elif mode in ("shared", "shared_all", "shared_direct", "mixed"):
            heading = bi("skills_shared_hub") if mode == "shared_direct" else primary_name
            if heading:
                lines.append('<div>%s</div>' % bi("skills_primary_label", primary=heading))
            if linked and mode != "shared_direct":
                lines.append('<div class="sub">%s</div>' % bi("skills_link_label", agents=esc(", ".join(linked))))
            if direct:
                lines.append('<div class="sub">%s</div>' % bi("skills_direct_label", agents=esc(", ".join(direct))))
            if separate and mode == "mixed":
                lines.append('<div class="sub">%s</div>' % bi("skills_separate_label", agents=esc(", ".join(separate))))
        agents_html = "".join(lines)

        if s.get("repo_url"):
            source_html = '<a href="%s" target="_blank" rel="noopener">GitHub: %s</a>' % (
                esc(s["repo_url"]),
                esc(s.get("repo") or ""),
            )
        else:
            source_html = '<span class="muted">%s</span>' % bi("skills_local_source")

        if s.get("has_upstream_plugin"):
            plats = [NAMES.get(p, p) for p in (s.get("upstream_plugins") or [])]
            plat_pills = "".join('<span class="pill">%s</span>' % esc(pl) for pl in plats)
            upstream_html = (
                '<span class="badge up">%s</span>'
                '<div class="agent-pills" style="margin-top:5px">%s</div>'
                % (bi("skills_has_plugin"), plat_pills)
            )
        elif s.get("origin") == "github":
            upstream_html = '<span class="muted">%s</span>' % bi("skills_standalone_only")
        else:
            upstream_html = '<span class="muted">—</span>'

        st = s.get("update_status") or "local"
        if st == "update_available":
            btn = (
                '<button type="button" class="plg-up skl-row-up" data-skill-key="%s" hidden>%s</button>'
                '<span class="plugin-static-cmd"><code>%s</code></span>'
                % (esc(key), bi("update"), esc(s.get("command_preview") or ""))
                if s.get("updatable")
                else ""
            )
            diff_note = (
                '<div class="sub">%s → %s</div>' % (esc(s.get("version") or "?"), esc(s.get("latest_version") or "?"))
                if s.get("latest_version") and not (
                    s.get("remote_hash") and s["remote_hash"] != s.get("folder_hash")
                    and s["latest_version"] == s.get("version")
                )
                else '<div class="sub">%s</div>' % bi("skills_remote_changed")
            )
            status_html = (
                '<div class="plugin-act-stack"><span class="badge up">%s</span>%s</div>%s'
                % (bi("update_badge"), btn, diff_note)
            )
        elif st == "up_to_date":
            status_html = _dot("ok", "up_to_date")
        elif st == "tracked":
            status_html = _dot("muted", "skills_tracked")
        else:
            status_html = _dot("muted", "skills_local_badge")

        needs_attention = "1" if (st == "update_available" or s.get("has_upstream_plugin")) else "0"
        search_blob = " ".join(
            [
                s["name"],
                s.get("repo") or "",
                mode,
                " ".join(NAMES.get(a, a) for a in agents),
            ]
        ).lower()
        tr_html = (
            '<tr data-skill-row="%s" data-skill-search="%s" data-skill-attention="%s">'
            '<td class="skill-name-cell"><div class="plugin-name">%s</div>%s</td>'
            '<td>%s</td>'
            '<td class="plugin-source">%s</td>'
            '<td>%s</td>'
            '<td class="skill-act-cell">%s</td>'
            '</tr>'
            % (esc(key), esc(search_blob), needs_attention, esc(s["name"]), ver_sub, agents_html, source_html, upstream_html, status_html)
        )
        if mode in ("shared", "shared_all", "shared_direct", "mixed"):
            shared_rows.append(tr_html)
        else:
            separate_rows.append(tr_html)

    def section_card(title_key, row_list):
        head = (
            '<div class="plugin-group-head">'
            '<div class="plugin-group-title">%s</div>'
            '<div class="plugin-group-meta">%d</div>'
            '</div>'
            % (bi(title_key), len(row_list))
        )
        if not row_list:
            body = '<div class="note" style="margin:12px;box-shadow:none">%s</div>' % bi("skills_section_empty")
        else:
            body = (
                '<div class="plugin-table-wrap"><table><thead><tr>'
                '<th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th>'
                '</tr></thead><tbody>%s</tbody></table></div>'
                % (
                    bi("skills_col_skill"),
                    bi("skills_col_agents"),
                    bi("skills_col_source"),
                    bi("skills_col_upstream"),
                    bi("skills_col_status"),
                    "".join(row_list),
                )
            )
        return '<div class="plugin-group">%s%s</div>' % (head, body)

    filter_bar = (
        '<div class="skills-bar">'
        '<input type="search" id="skills-search" class="skills-search" placeholder="%s" aria-label="%s">'
        '<label class="skills-chk"><input type="checkbox" id="skills-attention"><span>%s</span></label>'
        '<span class="skills-match" id="skills-match" aria-live="polite">%d / %d</span>'
        '</div>'
        % (
            esc(I18N.text("skills_search_placeholder")),
            esc(I18N.text("skills_search_placeholder")),
            bi("skills_filter_attention"),
            total,
            total,
        )
    )
    section_blocks = []
    if shared_rows:
        section_blocks.append(section_card("skills_section_shared", shared_rows))
    if separate_rows:
        section_blocks.append(section_card("skills_section_separate", separate_rows))
    groups_html = '<div class="plugin-groups">' + "".join(section_blocks) + '</div>'
    legend_html = _legend([
        ("ok", "legend_ok_skill"),
        ("up", "legend_up"),
        ("muted", "legend_muted_skill"),
    ])
    payload = json.dumps(skills_data, ensure_ascii=False).replace("<", "\\u003c")
    return (
        summary_html
        + '<div id="skill-result-banner" class="plugin-result-banner" hidden></div>'
        + filter_bar
        + legend_html
        + groups_html
        + '<script type="application/json" id="skills-data">'
        + payload
        + '</script>'
    )


def status_summary(rows, loading):
    """The line above a CLI table: what is outdated and what failed to check."""
    if loading:
        return '<p class="summary muted">%s</p>' % bi('checking_versions')
    outdated = [NAMES[r["name"]] for r in rows if r.get("status") == "update available"]
    failed = [NAMES[r["name"]] for r in rows if r.get("note") not in (None, "not installed")]
    parts = []
    if outdated:
        parts.append(bi("updates_available", count=len(outdated),
                        suffix="" if len(outdated) == 1 else "s", names=esc(", ".join(outdated))))
    if failed:
        parts.append(bi("checks_failed", names=esc(", ".join(failed))))
    kind = "up" if outdated else "bad" if failed else "ok"
    return '<p class="summary %s">%s</p>' % (kind, " · ".join(parts) or bi("all_up_to_date"))


def render(lines, now=None, loading=False, plugins_data=None, skills_data=None):
    """The whole page; `loading` shows every tool's row as a skeleton."""
    now = now or datetime.datetime.now()
    version, skipped, all_rows = parse(lines)
    rows = [r for r in all_rows if r["name"] not in TOOL_NAMES]
    tool_rows = [r for r in all_rows if r["name"] in TOOL_NAMES]
    body = "".join(row(r, loading) for r in rows)
    summary_html = status_summary(rows, loading)
    tools_summary = (status_summary(tool_rows, loading) if tool_rows else
                     '<p class="summary muted">%s</p>' % bi("tools_none"))
    grok = not loading and any(r["name"] == "grok" and "note" not in r for r in rows)
    foot = '<p class="foot">%s</p>' % bi('grok_release_note') if grok else ''
    skip = '<p class="foot">%s %s</p>' % (bi('not_checked_label'), esc(', '.join(skipped))) if skipped else ''
    plugins_panel = render_plugins_panel(plugins_data, loading=loading and plugins_data is None)
    plugins_count = ""
    if isinstance(plugins_data, dict):
        count = sum(len(g.get("plugins") or []) for g in (plugins_data.get("groups") or []))
        plugins_count = str(count)
    skills_panel = render_skills_panel(skills_data, loading=loading and skills_data is None)
    skills_count = ""
    if isinstance(skills_data, dict):
        skills_count = str(len(skills_data.get("skills") or []))
    values = {
        "time": esc(now.strftime("%m-%d %H:%M")),
        "version": esc(version),
        "rows": body,
        "summary": summary_html,
        "foot": foot,
        "tools_rows": "".join(row(r, loading) for r in tool_rows),
        "tools_summary": tools_summary,
        "tools_count": str(len(tool_rows)) if tool_rows else "",
        "skipped": skip,
        "plugins_panel": plugins_panel,
        "plugins_count": plugins_count,
        "skills_panel": skills_panel,
        "skills_count": skills_count,
        "compare": esc(COMPARE),
        "dark": DARK,
        "language_button": I18N.language_button,
        "lang_head": LANG_HEAD,
        "lang_script": LANG_SCRIPT,
    }
    return _PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), PAGE_TEMPLATE)


# Dark theme colors for the explicit Light / Dark switch.
DARK = ("--bg:#1e293b;--card:#334155;--text:#f1f5f9;--muted:#cbd5e1;--line:#475569;"
        "--track:#475569;--ok:#4ade80;--up:#fbbf24;--bad:#fca5a5;--accent:#93c5fd")

PAGE = (Path(__file__).resolve().parent / 'templates/report.html').read_text(encoding="utf-8")
PAGE_TEMPLATE = I18N.template(PAGE)
LANG_HEAD = I18N.head()
LANG_SCRIPT = I18N.language_script()
_PLACEHOLDER_RE = re.compile(r"@@(\w+)@@")
