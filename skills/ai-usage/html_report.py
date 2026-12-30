"""Render the launcher's raw report as one self-contained HTML page (`/ai-usage html`).

Input is exactly the text run.py prints; nothing is re-fetched. A local timer updates
quota countdowns and reset expiry reminders, so the report works offline.
"""
import datetime
import html
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_DIR))
from report_i18n import ReportI18n
from portable import report_timezone

I18N = ReportI18n(SKILL_DIR, "ai-usage-lang")

import cursorbench
import guidance_data
from guidance_data import DAILY_CHOICES, KEY_SHARE, ROLE_ASSIGNMENTS

PROVIDER_CLI = {"CLAUDE": "claude", "CHATGPT": "codex", "GROK": "grok", "MUSE": "muse",
                "GEMINI": "agy"}
CLI_NAMES = {"claude": "Claude Code", "codex": "Codex", "grok": "Grok Build", "muse": "Muse Code",
             "agy": "Antigravity"}
# Product marks from AI Model Compare (src/logos.ts).
LOGOS = json.loads((SKILL_DIR / "data/logos.json").read_text(encoding="utf-8"))
LABELS = {"short": "5h", "outer": "week"}
USAGE_PAGES = {"CLAUDE": "https://claude.ai/new#settings/usage",
               "CHATGPT": "https://chatgpt.com/settings/usage?tab=overview",
               "GROK": "https://grok.com/?_s=home"}
COMPARE = "https://jeinn-co.github.io/ai-model-compare/"
CLAUDE_HOLIDAY_START = datetime.datetime.fromisoformat("2026-12-21T11:00:00-08:00")
CLAUDE_HOLIDAY_END = datetime.datetime.fromisoformat("2027-01-03T16:00:00-08:00")
CLAUDE_HOLIDAY_RESET_END = datetime.datetime.fromisoformat("2026-12-25T00:00:00-08:00")
CLAUDE_HOLIDAY_TERMS = "https://support.claude.com/en/articles/19096155-holiday-2026-usage-promotion"

WINDOW = re.compile(r"^(\S+)\s+(<1|[\d.]+)% used\s*(.*?)\s*bar \S+\s*$")
BENCH = re.compile(r"^(bench|pick)\s+(\S+)\s+(.*)$")
FIGURE = re.compile(r"\s+(score [\d.]+%|aa [\d.]+)\s+cost \$([\d.]+)(.*?)\s+cp ([\d.]+)(.*)$")


def esc(text):
    return html.escape(str(text), quote=True)


def note_html(note, expires_at=None):
    # Legacy text-only reports stay static: display text cannot identify a DST fold.
    if expires_at is None:
        return '<div class="note">%s</div>' % esc(note)
    try:
        prefix, remaining = note.rsplit(" · ", 1)
        if not note.startswith("Reset"):
            raise ValueError()
    except ValueError:
        return '<div class="note">%s</div>' % esc(note)
    return ('<div class="note" data-reset-expires="%d">%s · '
            '<span data-reset-remaining>%s</span></div>'
            % (expires_at, esc(prefix), esc(remaining)))


def clock(reset, now):
    """`Oct 21, 11:19am` or `Oct 21 at 11:19am` -> `10-21 11:19`; other formats pass through without the `(…)`."""
    text = re.sub(r"\s*\(.*\)$", "", reset).strip().replace(" at ", ", ")
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone().strftime("%m-%d %H:%M")
    except ValueError:
        pass
    for fmt in ("%b %d, %I:%M%p", "%b %d, %I%p"):
        try:
            return datetime.datetime.strptime(text, fmt).strftime("%m-%d %H:%M")
        except ValueError:
            continue
    return text


def relative(reset, now):
    """Compact time-to-reset: the probe's own `(XdYh)` when present, else parsed."""
    found = re.search(r"\((\d+)d(\d+)h\)", reset)
    if found:
        days, hours = int(found.group(1)), int(found.group(2))
        return "%dd%dh" % (days, hours) if days else ("%dh" % hours if hours else "<1h")
    text = re.sub(r"\s*\(.*\)$", "", reset).strip().replace(" at ", ", ")
    for fmt in ("%b %d, %I:%M%p", "%b %d, %I%p"):
        try:
            when = datetime.datetime.strptime(text, fmt).replace(year=now.year)
        except ValueError:
            continue
        if when < now - datetime.timedelta(days=180):
            when = when.replace(year=now.year + 1)
        minutes = max(0, int((when - now).total_seconds() // 60))
        days, rest = divmod(minutes, 1440)
        hours, mins = divmod(rest, 60)
        return "%dd%dh" % (days, hours) if days else "%dh%02dm" % (hours, mins)
    return ""


WEEK_MINUTES = 7 * 24 * 60
FIVE_HOURS = 5 * 60


def quota_reset_time(reset, now, timezone=None):
    """Recover the reset instant from an ISO timestamp or a provider's local clock."""
    text = re.sub(r"\s*\(.*\)$", "", reset).strip().replace(" at ", ", ")
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    if timezone is not None:
        now = now.astimezone(timezone)
    for fmt in ("%b %d, %I:%M%p", "%b %d, %I%p", "%m-%d %H:%M"):
        try:
            when = datetime.datetime.strptime(text, fmt).replace(year=now.year, tzinfo=now.tzinfo)
        except ValueError:
            continue
        if when < now - datetime.timedelta(days=180):
            when = when.replace(year=now.year + 1)
        return when


bi = I18N.bi


CLOCK = ('<svg class="clock" viewBox="0 0 16 16" aria-hidden="true">'
         '<circle cx="8" cy="8" r="6.25"/><path d="M8 4.6V8l2.4 1.5"/></svg>')


REFRESH_ICON = ('<svg class="ico" viewBox="0 0 16 16" aria-hidden="true">'
                '<path d="M13.25 8A5.25 5.25 0 1 1 11.7 4.3"/><path d="M12.25 1.75v3h-3"/></svg>')

CHEVRON_ICON = ('<svg class="chev" viewBox="0 0 16 16" aria-hidden="true">'
                '<path d="M4.5 6.25 8 9.75l3.5-3.5"/></svg>')

# Header status light (Material Symbols names): used up / 5h and weekly both ahead of pace / fine.
LIGHT_ICONS = {"stop": "block", "warn": "error", "ok": "check_circle"}


def window_label(label):
    """Map the internal weekly label to the displayed `7D` label."""
    return bi('week') if label == "week" else esc(label)


def left_duration(minutes):
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    if days:
        return "%dd%dh%02dm" % (days, hours, mins)
    if hours:
        return "%dh%02dm" % (hours, mins)
    return "%dm" % mins


def window_countdown(left):
    if left <= 0:
        return bi("window_reset_due")
    days, rest = divmod(int(left), 1440)
    hours, minutes = divmod(rest, 60)
    units = ((days, "day"), (hours, "hour")) if days else ((hours, "hour"), (minutes, "minute"))

    def label(lang):
        duration = " ".join(I18N.text(unit + ("_one" if count == 1 else "_other"), lang, count=count)
                            for count, unit in units if count)
        return I18N.text("remaining", lang, duration=duration or I18N.text("less_than_minute", lang))

    return I18N.pair(label("en"), label("zh"))


def parse(raw):
    report = {"version": "?", "skipped": [], "providers": [], "bench": {}, "pick": {}}
    current = None
    section = None
    for line in raw.splitlines():
        if line.startswith("### ai-usage "):
            report["version"] = line.split()[-1]
        elif line.startswith("### skipped "):
            report["skipped"] = [CLI_NAMES.get(c, c) for c in line.split()[-1].split(",")]
        elif line.startswith("### "):
            section = line[4:].strip()
            current = None
            if section in PROVIDER_CLI:
                current = {"id": section, "name": CLI_NAMES[PROVIDER_CLI[section]],
                           "plan": "?", "windows": [],
                           "notes": [], "reset_expiries": {}, "model": None, "effort": None, "age": None}
                report["providers"].append(current)
        elif section == "CURSORBENCH":
            found = BENCH.match(line.strip())
            if found:
                report[found.group(1)][found.group(2)] = found.group(3).strip()
        elif current is not None and line.strip():
            text = line.strip()
            window = WINDOW.match(text)
            if text.startswith("reset-expiry "):
                try:
                    value = json.loads(text[len("reset-expiry "):])
                    stamp = value["expiresAt"]
                    if isinstance(stamp, bool) or not isinstance(stamp, int) or not isinstance(value["note"], str):
                        raise ValueError()
                    datetime.datetime.fromtimestamp(stamp / 1000, datetime.timezone.utc)
                    # Metadata belongs to the preceding note; equal display labels can have different seconds.
                    if current["notes"] and current["notes"][-1] == value["note"]:
                        current["reset_expiries"][len(current["notes"]) - 1] = stamp
                except (ValueError, TypeError, KeyError, OverflowError, OSError):
                    pass
            elif text.startswith("plan:"):
                current["plan"] = text[5:].strip() or "?"
            elif window:
                label, pct, middle = window.groups()
                reset = re.search(r"resets (.+)$", middle)
                period = re.search(r"\bwindow (.*?)\s+(?:pool |resets |$)", middle + " ")
                duration = {"weekly": WEEK_MINUTES,
                            "5h": FIVE_HOURS, "24h": 1440, "168h": WEEK_MINUTES}.get(
                                period.group(1).strip() if period else label)
                if period is None and duration is None and current["id"] != "GEMINI":
                    duration = {"short": FIVE_HOURS, "week": WEEK_MINUTES,
                                "outer": WEEK_MINUTES}.get(label)
                current["windows"].append({
                    "label": LABELS.get(label, label),
                    # A Pro/Ultra pool has a weekly and a 5h row; tag the 5h one so they differ.
                    "display": {"gemini": "Gemini", "argon": "Gemini Argon", "cl+gpt": "Claude / GPT"}.get(label, LABELS.get(label, label))
                               + (" 5h" if label in ("gemini", "argon", "cl+gpt") and duration == FIVE_HOURS else ""),
                    "duration": duration,
                    "pct": 0.5 if pct == "<1" else float(pct),
                    "shown": "<1%" if pct == "<1" else "%d%%" % round(float(pct)),
                    "reset": reset.group(1).strip() if reset else ""})
            elif text.startswith("session "):
                age = re.search(r"\(([^)]*)\)", text)
                current["age"] = age.group(1) if age else None
            elif text.startswith("model "):
                current["model"] = text[6:].strip()
            elif text.startswith("effort "):
                current["effort"] = text[7:].strip()
            else:
                current["notes"].append(text)
    return report


def figure(text):
    """`Opus 5.5 Medium  score 52.5%  cost $2.91 ... cp 18.0` -> (name, score, cost, cp, aa)."""
    found = FIGURE.search(text)
    if not found:
        return text, "", "", "", False
    name = text[:found.start()].strip()
    score = found.group(1).replace("score ", "").replace("aa ", "")
    return name, score, "$" + found.group(2), found.group(4), "(AA)" in found.group(5)


def advice(raw, now=None):
    """The chat lines: a warning per week window over 80%, then `→ Use <tool> right now`."""
    now = now or datetime.datetime.now()
    data = parse(raw)
    lines, ranked = [], []
    for p in data["providers"]:
        for w in p["windows"]:
            if w["label"] != "5h" and w.get("duration") != FIVE_HOURS and w["pct"] > 80:
                left = relative(w["reset"], now) if w["reset"] else ""
                lines.append("> **Warning:** %s %s is %s used%s." % (
                    p["name"], w["label"], w["shown"], "; resets in " + left if left else ""))
        # Gemini's cl+gpt pool serves other vendors' models, so only its gemini pool counts.
        pcts = [0 if w["shown"] == "<1%" else w["pct"] for w in p["windows"]
                if (p["id"] != "GEMINI" or w["label"] == "gemini")
                # A Claude per-model cap (fable) does not block the other models.
                and (p["id"] != "CLAUDE" or w["label"] in ("5h", "week"))]
        # A free plan shows nearly 100% left because it is not really used; never pick it.
        # `?` counts as free: Gemini's /usage names no plan, and there it means free.
        if pcts and p["plan"].lower() not in ("free", "?"):
            bench = data["bench"].get(PROVIDER_CLI[p["id"]], "")
            score = re.search(r"\baa ([\d.]+)", bench)
            ranked.append((100 - max(pcts), float(score.group(1)) if score else None, p["name"]))
    if not ranked:
        return lines
    ranked.sort(key=lambda item: -item[0])
    best = ranked[0]
    if len(ranked) > 1:
        second = ranked[1]
        if (best[0] - second[0] <= 10 and best[1] is not None and second[1] is not None
                and second[1] > best[1]):
            best = second
    lines.append("> **→ Use %s right now:** %d%% left in its tightest window." % (best[2], round(best[0])))
    return lines


def hue(pct):
    # Tailwind status hues: 0% green-500 (142) -> 50% amber-500 (38) -> 100% red-500 (0), continuous.
    p = min(max(pct, 0), 100)
    return round(142 - 104 * p / 50) if p <= 50 else round(38 - 38 * (p - 50) / 50)


def pace_hue(pct, elapsed):
    # Usage against time already spent in the window: red = over 10 points ahead (too fast),
    # yellow = between -2 and +10 points, green = over 2 points behind. Each boundary
    # blends over 2 points either side instead of jumping. Mirrored in reset-expiry.js.
    d = pct - elapsed
    return round(142 - 88 * min(max((d + 4) / 4, 0), 1) - 54 * min(max((d - 8) / 4, 0), 1))


def logo(cli):
    entry = LOGOS.get(cli)
    if not entry:
        return ""
    cls = "logo logo-adaptive" if entry.get("adaptive") else "logo"
    return '<svg class="%s" viewBox="0 0 24 24" aria-hidden="true">%s</svg>' % (cls, entry["svg"])


# Placeholder bars while a provider is fetched; the page shell also puts it into a card
# whose last lookup timed out, while that card is fetched again.
SKELETON = ('<div class="skel-body"><div class="skel" style="width:85%"></div>'
            '<div class="skel" style="width:65%"></div><div class="skel" style="width:40%"></div></div>')
# run.py's text for a probe that ran out of time; such a card is fetched again by the page.
TIMED_OUT = "usage call timed out"


GEMINI_POOLS = (("gemini", "Gemini Models"), ("argon", "Gemini Argon"), ("cl+gpt", "Claude / GPT"))


def _minutes_left(when, now, timezone=None):
    """A window's reset time (None when only coarse) and minutes left until it (None if unknown)."""
    if not when:
        return None, None
    reset_at = quota_reset_time(when, now, timezone)
    if reset_at is not None:
        return reset_at, max(0, (reset_at.timestamp() - now.timestamp()) / 60)
    coarse = re.search(r"\((\d+)d(\d+)h\)", when)
    return None, int(coarse[1]) * 1440 + int(coarse[2]) * 60 if coarse else None


def status_light(p, now, timezone=None):
    """`stop` when any window is used up; `warn` when a 5h and a weekly window both run
    ahead of the time spent; else `ok`. Antigravity checks only its `gemini` pool."""
    windows = [w for w in p["windows"] if w["label"] == "gemini"] if p["id"] == "GEMINI" else p["windows"]
    if any(w["pct"] >= 100 for w in windows):
        return "stop"
    ahead = set()
    for w in windows:
        total = w.get("duration")
        if total not in (FIVE_HOURS, WEEK_MINUTES):
            continue
        _, left = _minutes_left(w["reset"], now, timezone)
        if left is None:
            continue
        elapsed = 100 - max(0.0, min(100.0, left * 100.0 / total))
        if w["pct"] > elapsed:
            ahead.add(total)
    return "warn" if len(ahead) == 2 else "ok"


def _status_light_html(state):
    return ('<span class="light light-%s" role="img"><span class="material-symbols-rounded" aria-hidden="true">%s</span>'
            '<span class="sr">%s</span></span>'
            % (state, LIGHT_ICONS[state], bi("light_" + state)))


def _append_window(rows, w, now, label=None, *, timezone=None):
    """Append a quota bar with a marker for elapsed time when the window is known."""
    when = w["reset"]
    reset_label = '<div class="reset">%s</div>' % bi("window_resets", time=esc(clock(when, now))) if when else ""
    reset_at, left = _minutes_left(when, now, timezone)
    total = w.get("duration")
    intervals = {FIVE_HOURS: 5, 1440: 4, WEEK_MINUTES: 7}.get(total)
    ticks = ('<div class="quota-ticks" aria-hidden="true" style="--intervals:%d">%s</div>'
             % (intervals, "<span></span>" * (intervals - 1))) if intervals else ""
    timing = marker = ""
    style = "--h:%d" % hue(w["pct"])
    if left is not None and total:
        elapsed = min(total, max(0, total - left))
        progress = elapsed * 100 / total
        style = "--h:%d;--elapsed:%.4f%%" % (pace_hue(w["pct"], progress), progress)
        if reset_at is not None:
            timing = ' data-window-reset="%d" data-window-minutes="%d" data-window-pct="%s"' % (
                int(reset_at.timestamp() * 1000), total, w["pct"])
        marker = ('<span class="quota-marker" aria-hidden="true"></span>'
                  '<div class="quota-caption" data-window-caption>%s</div>' % window_countdown(left))
    rows.append(
        '<div class="row"%s style="%s"><div class="quota-meta"><div class="lbl">%s</div>%s</div>'
        '<div class="quota-plot"><div class="quota-scale"><div class="track">'
        '<div class="fill" style="width:%.1f%%"></div></div>%s</div>%s</div>'
        '<div class="pct">%s</div></div>'
        % (timing, style, window_label(label or w.get("display", w["label"])), reset_label,
           min(w["pct"], 100), ticks, marker, esc(w["shown"])))


def _reset_summary_html(p, now, *, timezone=None):
    """Compact reset-time chips shown in <header> when a card is collapsed."""
    chips = []
    for w in p["windows"]:
        when = w["reset"]
        if not when:
            continue
        shown = clock(when, now)
        reset_at, left = _minutes_left(when, now, timezone)
        stamp = ' data-chip-reset="%d"' % int(reset_at.timestamp() * 1000) if reset_at is not None else ""
        left_html = (' <span class="chip-left">(<span data-chip-remaining>%s</span>)</span>'
                     % bi("remaining", duration=left_duration(int(left)))
                     if left is not None else "")
        chips.append(
            '<span class="reset-chip"%s style="--h:%d">'
            '<span class="chip-lbl">%s</span> '
            '<span class="chip-pct">%s</span> · '
            '<span class="chip-time">%s%s</span>%s</span>'
            % (stamp, hue(w["pct"]), window_label(w.get("display", w["label"])),
               esc(w["shown"]), CLOCK, esc(shown), left_html))
    return '<div class="card-resets">%s</div>' % "".join(chips) if chips else ""


def claude_holiday_html(now):
    instant = now.astimezone(datetime.timezone.utc)
    if not CLAUDE_HOLIDAY_START <= instant < CLAUDE_HOLIDAY_END:
        return ""
    timezone = report_timezone()
    start = CLAUDE_HOLIDAY_START.astimezone(timezone).strftime("%Y/%m/%d %H:%M %z")
    end = CLAUDE_HOLIDAY_END.astimezone(timezone).strftime("%Y/%m/%d %H:%M %z")
    reset = ""
    if instant < CLAUDE_HOLIDAY_RESET_END:
        deadline = (CLAUDE_HOLIDAY_RESET_END - datetime.timedelta(minutes=1)).astimezone(timezone)
        reset = '<div data-promotion-expires="%d">%s</div>' % (
            int(CLAUDE_HOLIDAY_RESET_END.timestamp() * 1000),
            bi("claude_holiday_reset", deadline=esc(deadline.strftime("%Y/%m/%d %H:%M %z"))))
    return ('<aside class="holiday-promotion" data-promotion-expires="%d">'
            '<strong>%s</strong><div>%s</div><div>%s</div>%s'
            '<a href="%s" target="_blank" rel="noopener">%s</a></aside>' % (
                int(CLAUDE_HOLIDAY_END.timestamp() * 1000), bi("claude_holiday_title"),
                bi("claude_holiday_period", start=esc(start), end=esc(end)),
                bi("claude_holiday_details"), reset, esc(CLAUDE_HOLIDAY_TERMS), bi("claude_holiday_terms")))


def card(p, now, loading=False):
    """One provider's <section>; `loading` draws the skeleton instead of its numbers."""
    rows = []
    # Claude with a Fable cap: each reset credit sits under the bar it clears.
    under, moved = {}, set()
    labels = set() if loading else {w["label"] for w in p["windows"]}
    if p["id"] == "CLAUDE" and {"week", "fable"} <= labels:
        for index, note in enumerate(p["notes"]):
            found = re.match(r"Reset \((\d+) left([^)]*)\)", note)
            if found:
                group = under.setdefault("fable" if "Fable only" in found.group(2) else "week", [0, []])
                group[0] += int(found.group(1))
                group[1].append(note_html(note, p.get("reset_expiries", {}).get(index)))
                moved.add(index)
        if moved:
            moved.update(i for i, note in enumerate(p["notes"]) if note.startswith("Limit resets:"))
    if not loading and p["id"] == "GEMINI":
        grouped = {}
        for w in p["windows"]:
            grouped.setdefault(w["label"], []).append(w)
        known = dict(GEMINI_POOLS)
        order = [key for key, _ in GEMINI_POOLS if key in grouped]
        order.extend(key for key in grouped if key not in known)
        for index, key in enumerate(order):
            if index:
                rows.append('<hr>')
            rows.append('<div class="pool">%s</div>' % esc(known.get(key, key)))
            for w in sorted(grouped[key], key=lambda item: 0 if item.get("duration") == FIVE_HOURS else 1):
                _append_window(rows, w, now, label="5h" if w.get("duration") == FIVE_HOURS else "week")
    else:
        timezone = report_timezone() if p["id"] == "CLAUDE" and not loading else None
        for w in [] if loading else p["windows"]:
            if p["id"] == "CLAUDE" and w["label"] == "fable":
                rows.append('<hr>')
            _append_window(rows, w, now, timezone=timezone)
            if w["label"] in under:
                count, notes = under.pop(w["label"])
                rows.append('<fieldset class="reset-credits"><legend>Limit resets: %d available</legend>%s</fieldset>'
                            % (count, "".join(notes)))
    reset_group = False
    for index, note in enumerate([] if loading else p["notes"]):
        if index in moved:
            continue
        if reset_group and not re.match(r"Reset(?: \d+:| \(| details:)", note):
            rows.append('</fieldset>')
            reset_group = False
        if note.startswith(("Usage limit resets:", "Limit resets:")):
            rows.append('<fieldset class="reset-credits"><legend>%s</legend>' % esc(note))
            reset_group = True
        else:
            rows.append(note_html(note, p.get("reset_expiries", {}).get(index)))
    if reset_group:
        rows.append('</fieldset>')
    if not loading and p["id"] in ("CLAUDE", "CHATGPT") and any("not signed in" in note for note in p["notes"]):
        status_id = p["id"].lower() + "-login-status"
        rows.append('<button type="button" class="login" data-provider-login="%s" '
                    'data-provider-name="%s" hidden aria-describedby="%s">%s</button>'
                    '<p id="%s" class="note" role="status" hidden></p>' %
                    (p["id"], esc(p["name"]), status_id, bi("sign_in", name=esc(p["name"])), status_id))
    if loading:
        rows.append(SKELETON)
        now_line = '<span class="skel" style="display:inline-block;width:30%;vertical-align:middle"></span>'
    elif p["model"]:
        now_line = "<code>%s</code> / <strong>%s</strong>" % (
            esc(p["model"]), esc(p["effort"] or "?"))
    else:
        now_line = bi('no_local_session')
    timed_out = any(note.startswith(TIMED_OUT) for note in p["notes"])
    link = USAGE_PAGES.get(p["id"])
    link = ('<a class="usage" href="%s" target="_blank" rel="noopener">%s</a>'
            % (esc(link), bi('usage_page')) if link else "")
    # The usage link sits at the right of the first reset block; cards without one keep it in the header.
    for i, row in enumerate(rows):
        if link and row.startswith('<fieldset class="reset-credits">'):
            rows[i], link = row.replace('</legend>', '</legend>' + link, 1), ""
    # Hidden until the served page's script binds it; the saved file has no server to call.
    refresh = '<button type="button" class="card-refresh" data-card-refresh hidden>%s</button>' % REFRESH_ICON
    toggle = ('<button type="button" class="card-toggle" data-card-toggle aria-expanded="true" '
              'aria-label="Toggle %s">%s</button>' % (esc(p["name"]), CHEVRON_ICON))
    header_tz = report_timezone() if p["id"] == "CLAUDE" and not loading else None
    resets_summary = "" if loading else _reset_summary_html(p, now, timezone=header_tz)
    light = "" if loading or not p["windows"] else _status_light_html(status_light(p, now, header_tz))
    holiday = claude_holiday_html(now) if p["id"] == "CLAUDE" and not loading else ""
    return ('<section class="card" data-id="%s"%s><header>%s%s<h2>%s%s</h2><span class="plan">%s</span>%s%s%s</header>%s'
            '<div class="now">%s%s</div>%s</section>'
            % (esc(p["id"]), " data-timeout" if timed_out and not loading else "",
               toggle, light, logo(PROVIDER_CLI[p["id"]]), esc(p["name"]), "…" if loading else esc(p["plan"]),
               resets_summary, link, refresh, "".join(rows), bi('now_label'), now_line, holiday))


# Row tint class per CLI; the CSS gives each the same --brand as its provider card.
BRAND = {"claude": "anth", "codex": "oai", "grok": "grok", "muse": "muse", "agy": "gemini"}


def bench_rows(data, loading=False):
    """The Qualified (AA) <tr>s; `loading` gives one skeleton row per provider."""
    if loading:
        return "".join('<tr><td colspan="7"><div class="skel"></div></td></tr>'
                       for _ in data["providers"])
    rows = []
    for cli in CLI_NAMES:
        if cli not in data["pick"] and cli not in data["bench"]:
            continue
        b = data["bench"].get(cli, "")
        k = data["pick"].get(cli, "")
        bn, bs, bc, bp, baa = figure(b) if b else ("—", "", "", "", False)
        kn, ks, kc, kp, kaa = figure(k) if k else ("—", "", "", "", False)
        closest = "rule closest" in k
        rows.append(
            "<tr class=\"%s\"><td>%s</td><td>%s <span class=\"score\">%s</span></td><td class=\"num\">%s</td>"
            "<td class=\"num\">%s</td><td>%s <span class=\"score\">%s</span>%s</td>"
            "<td class=\"num\">%s</td><td class=\"num\">%s</td></tr>"
            % (BRAND[cli], esc(CLI_NAMES[cli]), esc(bn), esc(bs), esc(bc), esc(bp), esc(kn), esc(ks),
               " *" if closest else "", esc(kc), esc(kp)))
    return "".join(rows)


def card_html(raw, now=None):
    """The card for the one provider section in `raw` (`### CLAUDE` plus its lines)."""
    return card(parse(raw)["providers"][0], now or datetime.datetime.now())


def bench_html(raw):
    """The Qualified (AA) rows for `raw` (`### CURSORBENCH` plus its lines)."""
    return bench_rows(parse(raw))


def role_rows():
    """Render the consolidated workflow table (main-loop Skills vs isolated subagents)."""
    by_role = {role["role"]: role["models"] for role in ROLE_ASSIGNMENTS}
    claude_daily = "%s / %s" % tuple(esc(v) for v in DAILY_CHOICES["claude"])
    codex_daily = "%s / %s" % tuple(esc(v) for v in DAILY_CHOICES["codex"])
    gemini_daily = "%s / %s" % tuple(esc(v) for v in DAILY_CHOICES["gemini"])
    reviewer = by_role["Reviewer"]
    security = by_role["Security"]

    entries = [
        ("workflow_core_desc", "badge_main_loop",
         "%s" % claude_daily,
         "%s" % codex_daily,
         "%s" % gemini_daily),
        ("workflow_design_desc", "badge_main_loop",
         "%s<br><code>frontend-design</code> + <code>web-design-guidelines</code>" % claude_daily,
         "%s<br><code>impeccable</code> + <code>web-design-guidelines</code>" % codex_daily,
         "%s<br><code>ui-ux-pro-max</code> + <code>web-design-guidelines</code>" % gemini_daily),
        ("workflow_review_desc", "badge_isolated",
         "%s / %s" % (esc(reviewer["anth"][0]), esc(reviewer["anth"][1])),
         "%s / %s" % (esc(reviewer["oai"][0]), esc(reviewer["oai"][1])),
         "%s / %s" % (esc(reviewer["gemini"][0]), esc(reviewer["gemini"][1]))),
        ("workflow_security_desc", "badge_isolated",
         "%s / %s" % (esc(security["anth"][0]), esc(security["anth"][1])),
         "%s / %s" % (esc(security["oai"][0]), esc(security["oai"][1])),
         "%s / %s" % (esc(security["gemini"][0]), esc(security["gemini"][1]))),
    ]
    rows = []
    for desc_key, badge_key, anth, oai, gemini in entries:
        desc = bi(desc_key, badge='<span class="plan">%s</span>' % bi(badge_key))
        rows.append(
            '<tr><td>%s</td>'
            '<td class="anth" data-provider="Claude Code">%s</td>'
            '<td class="oai" data-provider="Codex">%s</td>'
            '<td class="gemini" data-provider="Antigravity">%s</td></tr>'
            % (desc, anth, oai, gemini))
    return "".join(rows)


def _inline_code(text):
    parts = re.split(r"`([^`]+)`", text)
    return "".join("<code>%s</code>" % esc(part) if i % 2 else esc(part) for i, part in enumerate(parts))


def _bi_html(en_html, zh_html):
    return '<span class="l-en">%s</span><span class="l-zh">%s</span>' % (en_html, zh_html)


def key_share_html():
    """Render the Notion-synced announcement bullet list and source links."""
    items = "".join(
        "<li>%s</li>" % _bi_html(
            "%s · %s" % (esc(item["lead"]["en"]), _inline_code(item["body"]["en"])),
            "%s · %s" % (esc(item["lead"]["zh"]), _inline_code(item["body"]["zh"])),
        )
        for item in KEY_SHARE["items"]
    )
    en_links = " · ".join(
        '<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(s["url"]), esc(s["label"]["en"]))
        for s in KEY_SHARE["sources"]
    )
    zh_links = " · ".join(
        '<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(s["url"]), esc(s["label"]["zh"]))
        for s in KEY_SHARE["sources"]
    )
    sources = '<p class="foot">%s</p>' % _bi_html(en_links, zh_links) if KEY_SHARE["sources"] else ""
    return items, sources


def render(raw, now=None, loading=False):
    """The whole page; `loading` shows every card and the bench table as skeletons."""
    now = now or datetime.datetime.now()
    data = parse(raw)
    cards = "".join(card(p, now, loading) for p in data["providers"])
    skipped = ('<p class="muted">%s%s</p>' % (bi('not_checked'),
                                             esc(", ".join(data["skipped"])))
               if data["skipped"] else "")
    page = I18N.template(PAGE)
    choices = {provider: esc(model + " / " + effort) for provider, (model, effort) in DAILY_CHOICES.items()}
    page = page.replace("@@my_usage_choices@@", bi("my_usage_choices", **choices))
    page = page.replace("@@my_usage_tips@@", "".join(
        '<ul class="l-%s">%s</ul>' % (lang, I18N.text("my_usage_tips", lang)) for lang in ("en", "zh")))
    share_items, share_sources = key_share_html()
    score_target = esc("%g" % cursorbench.TARGET)
    for key, value in (("time", esc(now.strftime("%m-%d %H:%M"))), ("version", esc(data["version"])),
                       ("cards", cards), ("bench", bench_rows(data, loading)), ("roles", role_rows()),
                       ("score_target_artificial_analysis", bi("score_target_artificial_analysis", target=score_target)),
                       ("score_target", bi("score_target", target=score_target)),
                       ("score_target_cost", bi("score_target_cost", target=score_target)),
                       ("score_target_cp", bi("score_target_cp", target=score_target)),
                       ("benchmark_definitions", bi("benchmark_definitions", target=score_target)),
                       ("key_share_items", share_items), ("key_share_sources", share_sources),
                       ("skipped", skipped), ("compare", esc(COMPARE)), ("dark", DARK),
                       ("expiry_script", EXPIRY_SCRIPT), ("language_button", I18N.language_button), ("lang_head", LANG_HEAD),
                       ("lang_script", LANG_SCRIPT)):
        page = page.replace("@@%s@@" % key, value)
    return page


# Share dark theme colors between the system preference and the theme picker.
DARK = (
    "color-scheme:dark;"
    "--bg:#2b3e50;--card:#364d63;--text:#f7fbfe;--muted:#cfdee9;"
    "--line:#577085;--line-soft:#496277;--track:#26394b;--track-ring:rgba(209,228,241,.14);"
    "--usage-fill:#82cdff;--pace-fill-tones:84% 66%;--accent:#bedff9;"
    "--pace-green-fill:#59e5a2;--pace-yellow-fill:#e0c66b;--pace-red-fill:#ff7770;--quota-time:#c8dfed;--quota-tick:#9db9cc;"
    "--status-ok:#a3edc8;--status-warn:#f1dc94;--status-stop:#ffb8b3;--tl:83%;"
    "--th-bg:#425d73;--inset-bg:#3d566c;--pill-bg:#425d73;--code-bg:#415b72;"
    "--btn-border:rgba(190,223,249,.46);--btn-hover:rgba(190,223,249,.13);--row-hover:rgba(238,247,255,.07);"
    "--shadow:0 1px 2px rgba(14,29,44,.16),0 4px 12px rgba(14,29,44,.12);--tint:.10;--urgent-bg:.14;"
    "--logo-filter:brightness(0) invert(1);"
)

EXPIRY_SCRIPT = (Path(__file__).resolve().parent / 'assets/reset-expiry.js').read_text(encoding="utf-8")

# Picks the language before the page paints: the last choice, else the browser's language.
LANG_HEAD = I18N.head()

# The switch names the other language and remembers the choice for the next report.
LANG_SCRIPT = I18N.language_script()

PAGE = (Path(__file__).resolve().parent / 'templates/report.html').read_text(encoding="utf-8")
