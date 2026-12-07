"""Generate the Diagram Design figures for SelfHeal in both skins.

Two figures, each emitted light and dark:
  * selfheal-loop.html    - Architecture, "secure paved road" pattern
  * selfheal-events.html  - Event modeling: commands, events, read models

Geometry is authored on a 4px grid; every colour comes from the Diagram Design
style guide's semantic roles (light + dark columns), never from an inline hex in
the figure body.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT = REPO_ROOT / "diagrams"

F_SANS = "'Geist', system-ui, sans-serif"
F_SERIF = "'Instrument Serif', 'Noto Serif', serif"
F_MONO = "'Geist Mono', ui-monospace, monospace"

FONTS_LINK = (
    '<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1'
    "&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&display=swap"
    '" rel="stylesheet">'
)

from skin import SkinError, build  # noqa: E402  (local module in this folder)


# --------------------------------------------------------------------------
# primitives
# --------------------------------------------------------------------------


def text(
    x: float,
    y: float,
    s: str,
    *,
    fill: str,
    family: str = F_SANS,
    size: float = 12,
    weight: int | None = None,
    anchor: str = "middle",
    spacing: float | None = None,
    extra: str = "",
) -> str:
    bits = [
        f'x="{x:g}"',
        f'y="{y:g}"',
        f'fill="{fill}"',
        f'font-size="{size:g}"',
        f'font-family="{family}"',
        f'text-anchor="{anchor}"',
    ]
    if weight is not None:
        bits.append(f'font-weight="{weight}"')
    if spacing is not None:
        bits.append(f'letter-spacing="{spacing:g}"')
    if extra:
        bits.append(extra)
    return f"    <text {' '.join(bits)}>{s}</text>"


def markers(t: dict) -> str:
    return (
        '        <marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" '
        f'orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{t["muted"]}"/></marker>\n'
        '        <marker id="arrow-accent" markerWidth="8" markerHeight="6" refX="7" refY="3" '
        f'orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{t["accent"]}"/></marker>\n'
        '        <marker id="arrow-link" markerWidth="8" markerHeight="6" refX="7" refY="3" '
        f'orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{t["link"]}"/></marker>\n'
        '        <marker id="arrow-soft" markerWidth="8" markerHeight="6" refX="7" refY="3" '
        f'orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{t["soft"]}"/></marker>'
    )


def arrow(
    d: str,
    t: dict,
    *,
    style: str = "muted",
    dashed: bool = False,
    marker: str | None = None,
    marker_id: str | None = None,
    opacity: float | None = None,
    attrs: str = "",
) -> str:
    stroke = {"muted": t["muted"], "accent": t["accent"], "link": t["link"], "soft": t["soft"]}[style]
    width = 1.2 if style == "accent" else 1.0
    if dashed:
        width = 1.0
    mk = marker or ("arrow-accent" if style == "accent" else "arrow-link" if style == "link" else "arrow-soft" if style == "soft" else "arrow")
    if marker_id:
        mk = marker_id
    bits = [
        f'd="{d}"',
        'fill="none"',
        f'stroke="{stroke}"',
        f'stroke-width="{width:g}"',
    ]
    if dashed:
        bits.append('stroke-dasharray="4,3"')
    if mk != "none":
        bits.append(f'marker-end="url(#{mk})"')
    if opacity is not None:
        bits.append(f'opacity="{opacity:g}"')
    if attrs:
        bits.append(attrs)
    return f"    <path {' '.join(bits)}/>"


def alabel(cx: float, cy: float, s: str, t: dict, *, fill: str | None = None, above: bool = True) -> str:
    """Arrow label on an opaque paper mask, 8px clear of the stroke."""
    w = len(s) * 0.62 * 8 + 12
    h = 12
    y = cy - 20 if above else cy + 8
    rect = (
        f'    <rect x="{cx - w / 2:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="2" '
        f'fill="{t["paper"]}"/>'
    )
    line = text(
        cx,
        y + 9,
        s,
        fill=fill or t["soft"],
        family=F_MONO,
        size=8,
        spacing=0.06,
    )
    return rect + "\n" + line


def vlabel(cx: float, cy: float, s: str, t: dict, *, fill: str | None = None) -> str:
    """Arrow label beside a vertical stroke: 6px right of the line, vertically centred."""
    w = len(s) * 0.62 * 8 + 12
    h = 12
    x = cx + 6
    rect = (
        f'    <rect x="{x:.1f}" y="{cy - h / 2:.1f}" width="{w:.1f}" height="{h}" rx="2" '
        f'fill="{t["paper"]}"/>'
    )
    line = text(
        x + w / 2,
        cy + 3.5,
        s,
        fill=fill or t["soft"],
        family=F_MONO,
        size=8,
        spacing=0.06,
    )
    return rect + "\n" + line


def node(
    x: float,
    y: float,
    w: float,
    h: float,
    kind: str,
    name: str,
    sub: str,
    t: dict,
    *,
    name_size: float = 12,
    tag: str | None = None,
    extra: str = "",
) -> str:
    fills = {
        "backend": (t["fill_backend"], t["ink"]),
        "store": (t["fill_store"], t["muted"]),
        "external": (t["fill_external"], t["stroke_external"]),
        "input": (t["fill_input"], t["soft"]),
        "focal": (t["accent_tint"], t["accent"]),
        "optional": (t["fill_optional"], t["stroke_optional"]),
        "readmodel": (t["fill_store"], t["muted"]),
    }
    fill, stroke = fills[kind]
    dash = ' stroke-dasharray="4,3"' if kind == "optional" else ""
    name_fill = t["accent"] if kind == "focal" else t["ink"]
    out = [
        f'    <rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="6" fill="{t["paper"]}"/>',
        f'    <rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="6" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="1"{dash}{" " + extra if extra else ""}/>',
    ]
    cx = x + w / 2
    if tag:
        tw = len(tag) * 0.62 * 7 + 8
        out.append(
            f'    <rect x="{x + 8:g}" y="{y + 6:g}" width="{tw:.1f}" height="12" rx="2" '
            f'fill="{t["tag_fill"]}" stroke="{stroke}" stroke-opacity="0.4" stroke-width="0.8"/>'
        )
        out.append(
            text(
                x + 8 + tw / 2,
                y + 15,
                tag,
                fill=stroke,
                family=F_MONO,
                size=7,
                anchor="middle",
                spacing=0.08,
            )
        )
        out.append(text(cx, y + h / 2 + 2, name, fill=name_fill, size=name_size, weight=600))
        out.append(text(cx, y + h / 2 + 18, sub, fill=t["muted"], family=F_MONO, size=9))
    else:
        out.append(text(cx, y + h / 2 - 2, name, fill=name_fill, size=name_size, weight=600))
        out.append(text(cx, y + h / 2 + 15, sub, fill=t["muted"], family=F_MONO, size=9))
    return "\n".join(out)


def zone(x: float, y: float, w: float, h: float, label: str, t: dict) -> str:
    lw = len(label) * 0.62 * 7 + 16
    return "\n".join(
        [
            f'    <rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="8" '
            f'fill="{t["zone_fill"]}" stroke="{t["zone_stroke"]}" stroke-width="0.8"/>',
            f'    <rect x="{x + 12:g}" y="{y + 4:g}" width="{lw:.1f}" height="12" rx="2" '
            f'fill="{t["paper"]}"/>',
            text(
                x + 12 + lw / 2,
                y + 13,
                label,
                fill=t["soft"],
                family=F_MONO,
                size=7,
                anchor="middle",
                spacing=0.14,
            ),
        ]
    )


# --------------------------------------------------------------------------
# figure 1 - Architecture, secure paved road
# --------------------------------------------------------------------------

LOOP_W, LOOP_H = 1280, 700


def loop_svg(t: dict) -> str:
    p = []
    p.append(f'        <rect width="100%" height="100%" fill="{t["paper"]}"/>')
    p.append("")
    p.append("    <!-- zones: painted first (bg -> zones -> arrows -> nodes) -->")
    p.append(zone(208, 208, 852, 136, "GITHUB ACTIONS · EPHEMERAL RUNNERS", t))
    p.append(zone(224, 392, 840, 128, "MANAGED · AIVEN KAFKA EVENT LOG", t))
    p.append("")
    p.append("    <!-- arrows -->")

    # 1 operator -> producer (horizontal)
    p.append(arrow("M 160,280 H 232", t, style="muted"))
    p.append(alabel(196, 280, "DISPATCH", t))

    # 2 producer -> incidents topic (vertical)
    p.append(arrow("M 304,312 V 424", t, style="muted"))
    p.append(vlabel(304, 372, "INCIDENT", t))

    # 3 incidents -> triage: up, right along y=368, up into triage bottom
    p.append(
        arrow(
            "M 376,424 V 376 Q 376,368 384,368 H 492 Q 500,368 500,360 V 312",
            t,
            style="muted",
        )
    )
    p.append(alabel(440, 368, "INCIDENTS", t))

    # 4 triage -> plans (vertical)
    p.append(arrow("M 540,312 V 424", t, style="muted"))
    p.append(vlabel(540, 372, "PLANS", t))

    # 5 plans -> gate: up, right along y=344, up into gate bottom
    p.append(
        arrow(
            "M 592,424 V 364 Q 592,356 600,356 H 692 Q 700,356 700,348 V 312",
            t,
            style="muted",
        )
    )
    p.append(alabel(648, 356, "PLANS", t, above=False))

    # 6 gate -> decisions (vertical)
    p.append(arrow("M 744,312 V 424", t, style="muted"))
    p.append(vlabel(744, 372, "DECISION", t))

    # 7 decisions -> remediate: up, right along y=344, up into remediate bottom
    p.append(
        arrow(
            "M 800,424 V 364 Q 800,356 808,356 H 916 Q 924,356 924,348 V 312",
            t,
            style="muted",
        )
    )
    p.append(alabel(856, 356, "DECISIONS", t, above=False))

    # 8 remediate -> remediations (vertical)
    p.append(arrow("M 964,312 V 424", t, style="muted"))
    p.append(vlabel(964, 372, "OUTCOME", t))

    # 9 remediate -> github (accent, the only side effect)
    p.append(arrow("M 1036,280 H 1128", t, style="accent"))
    p.append(alabel(1082, 280, "COMMENT OR PR", t, fill=t["accent"]))

    # 10 forbidden: blocked before the managed boundary
    p.append(arrow("M 176,456 H 196", t, style="soft", dashed=True, marker="none"))
    p.append(f'    <path d="M 198,444 V 468" stroke="{t["soft"]}" stroke-width="1.6"/>')
    p.append(alabel(150, 424, "OPA DENY", t, fill=t["soft"]))

    p.append("")
    p.append("    <!-- nodes -->")
    p.append(node(40, 248, 120, 64, "input", "Operator", "workflow_dispatch", t))
    p.append(node(232, 248, 144, 64, "backend", "produce-incident", "uuid v5 ids", t, tag="JOB"))
    p.append(node(452, 248, 144, 64, "backend", "consume-triage", "LangGraph draft", t, tag="JOB"))
    p.append(node(672, 248, 144, 64, "focal", "consume-policy", "OPA default deny", t, tag="GATE"))
    p.append(node(892, 248, 144, 64, "backend", "consume-remediate", "allowed only", t, tag="JOB"))
    p.append(node(1128, 248, 112, 64, "external", "GitHub", "issue · pr", t, name_size=11))
    p.append(node(248, 424, 144, 64, "store", "incidents", "Avro · subject", t))
    p.append(node(464, 424, 144, 64, "store", "plans", "Avro · subject", t))
    p.append(node(680, 424, 144, 64, "store", "decisions", "Avro · subject", t))
    p.append(node(896, 424, 144, 64, "store", "remediations", "Avro · subject", t))
    p.append(node(40, 424, 136, 64, "optional", "Delete · scale", "no such action", t, name_size=11))

    p.append("")
    p.append(legend_loop(t))
    return "\n".join(p)


def legend_loop(t: dict) -> str:
    y = 596
    items = [
        ("box", t["fill_backend"], t["ink"], "BACKEND JOB"),
        ("box", t["fill_store"], t["muted"], "EVENT STORE"),
        ("box", t["accent_tint"], t["accent"], "POLICY GATE"),
        ("box", t["fill_external"], t["stroke_external"], "EXTERNAL"),
        ("line", t["muted"], "", "PERMITTED"),
        ("line", t["accent"], "", "SIDE EFFECT"),
        ("dash", t["soft"], "", "DENIED"),
    ]
    out = [
        f'    <line x1="40" y1="{y - 16}" x2="{LOOP_W - 40}" y2="{y - 16}" '
        f'stroke="{t["rule"]}" stroke-width="0.8"/>',
        text(40, y + 4, "LEGEND", fill=t["muted"], family=F_MONO, size=8, anchor="start", spacing=0.14),
    ]
    x = 100
    for kind, fill, stroke, label in items:
        if kind == "box":
            out.append(
                f'    <rect x="{x}" y="{y - 5}" width="12" height="10" rx="3" fill="{fill}" '
                f'stroke="{stroke}" stroke-width="1"/>'
            )
        elif kind == "line":
            out.append(
                f'    <line x1="{x}" y1="{y}" x2="{x + 14}" y2="{y}" stroke="{fill}" '
                'stroke-width="1.2" marker-end="url(#arrow)"/>'
            )
        else:
            out.append(
                f'    <line x1="{x}" y1="{y}" x2="{x + 14}" y2="{y}" stroke="{fill}" '
                'stroke-width="1" stroke-dasharray="4,3"/>'
            )
        out.append(
            text(x + 20, y + 4, label, fill=t["muted"], family=F_MONO, size=7, anchor="start", spacing=0.1)
        )
        x += 20 + len(label) * 0.62 * 7 + 26
    return "\n".join(out)



# --------------------------------------------------------------------------
# figure 2 - Event modeling: command -> event -> read model
# --------------------------------------------------------------------------

EV_W, EV_H = 1280, 700

STAGES = [
    {
        "id": "report",
        "order": 1,
        "chip": "01",
        "label": "REPORT",
        "command": ("Report incident", "workflow_dispatch"),
        "event": ("Incident reported", "incidents · Avro"),
        "read": ("incident_read_model", "service · severity"),
        "focal": False,
    },
    {
        "id": "plan",
        "order": 2,
        "chip": "02",
        "label": "PLAN",
        "command": ("Draft plan", "LangGraph · models"),
        "event": ("Plan proposed", "plans · Avro"),
        "read": ("incident_read_model", "+ plan_id · summary"),
        "focal": False,
    },
    {
        "id": "decide",
        "order": 3,
        "chip": "03",
        "label": "DECIDE",
        "command": ("Evaluate plan", "OPA · default deny"),
        "event": ("Decision recorded", "decisions · Avro"),
        "read": ("decision_read_model", "allowed · reason"),
        "focal": True,
    },
    {
        "id": "act",
        "order": 4,
        "chip": "04",
        "label": "ACT",
        "command": ("Remediate decision", "gh issue · gh pr"),
        "event": ("Remediation recorded", "remediations · Avro"),
        "read": ("remediation_read_model", "status · completed_at"),
        "focal": False,
    },
]

CENTERS = [190, 490, 790, 1090]


def events_svg(t: dict) -> str:
    p = [f'        <rect width="100%" height="100%" fill="{t["paper"]}"/>', ""]

    p.append(
        f'    <line x1="40" y1="112" x2="{EV_W - 40}" y2="112" stroke="{t["rule"]}" stroke-width="0.8"/>'
    )
    for cx in CENTERS:
        p.append(
            f'    <line x1="{cx}" y1="120" x2="{cx}" y2="520" stroke="{t["rule"]}" '
            'stroke-width="0.8" stroke-dasharray="2,6"/>'
        )

    for label, y in (("COMMAND", 208), ("EVENT", 328), ("READ MODEL", 452)):
        p.append(
            text(24, y, label, fill=t["muted"], family=F_MONO, size=7, anchor="start", spacing=0.14)
        )

    for cx, st in zip(CENTERS, STAGES):
        fill = t["accent_tint"] if st["focal"] else t["fill_store"]
        stroke = t["accent"] if st["focal"] else t["rule_solid"]
        ink = t["accent"] if st["focal"] else t["muted"]
        p.append(
            f'    <rect x="{cx - 20}" y="76" width="40" height="18" rx="9" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="0.8"/>'
        )
        p.append(text(cx, 88.5, st["chip"], fill=ink, family=F_MONO, size=8))
        p.append(text(cx, 64, st["label"], fill=ink, family=F_MONO, size=7, spacing=0.16))

    p.append("")
    p.append("    <!-- links -->")
    for cx, st in zip(CENTERS, STAGES):
        p.append(
            arrow(
                f"M {cx},232 V 288",
                t,
                style="muted",
                attrs=(
                    'data-diagram-role="event-link" data-event-rel="emits" '
                    f'data-from="{st["id"]}-command" data-to="{st["id"]}-event"'
                ),
            )
        )
        p.append(vlabel(cx, 260, "EMITS", t))
        p.append(
            arrow(
                f"M {cx},360 V 416",
                t,
                style="muted",
                attrs=(
                    'data-diagram-role="event-link" data-event-rel="projects" '
                    f'data-from="{st["id"]}-event" data-to="{st["id"]}-read"'
                ),
            )
        )
        p.append(vlabel(cx, 388, "PROJECTS", t))

    p.append("")
    p.append("    <!-- nodes -->")
    for cx, st in zip(CENTERS, STAGES):
        kind = "focal" if st["focal"] else "backend"
        p.append(
            f'    <g data-event-stage="{st["id"]}" data-stage-order="{st["order"]}" '
            'data-diagram-role="timeframe">'
        )
        p.append(
            f'      <g data-event-kind="command" data-event-id="{st["id"]}-command" '
            'data-diagram-role="command">'
        )
        p.append(node(cx - 84, 176, 168, 56, "input", *st["command"], t, name_size=11))
        p.append("      </g>")
        p.append(
            f'      <g data-event-kind="event" data-event-id="{st["id"]}-event" '
            'data-diagram-role="event">'
        )
        p.append(node(cx - 100, 288, 200, 72, kind, *st["event"], t, name_size=12))
        p.append("      </g>")
        p.append(
            f'      <g data-event-kind="read-model" data-event-id="{st["id"]}-read" '
            'data-diagram-role="read-model">'
        )
        p.append(node(cx - 100, 416, 200, 64, "readmodel", *st["read"], t, name_size=11))
        p.append("      </g>")
        p.append("    </g>")

    p.append("")
    p.append(legend_events(t))
    return "\n".join(p)


def legend_events(t: dict) -> str:
    y = 596
    out = [
        f'    <line x1="40" y1="{y - 16}" x2="{EV_W - 40}" y2="{y - 16}" '
        f'stroke="{t["rule"]}" stroke-width="0.8"/>',
        text(40, y + 4, "LEGEND", fill=t["muted"], family=F_MONO, size=8, anchor="start", spacing=0.14),
    ]
    items = [
        ("box", t["fill_input"], t["soft"], "COMMAND · INTENT"),
        ("box", t["fill_backend"], t["ink"], "EVENT · FACT"),
        ("box", t["fill_store"], t["muted"], "READ MODEL · PROJECTION"),
        ("box", t["accent_tint"], t["accent"], "FOCAL STAGE"),
    ]
    x = 100
    for _kind, fill, stroke, label in items:
        out.append(
            f'    <rect x="{x}" y="{y - 5}" width="12" height="10" rx="3" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        out.append(
            text(x + 20, y + 4, label, fill=t["muted"], family=F_MONO, size=7, anchor="start", spacing=0.1)
        )
        x += 20 + len(label) * 0.62 * 7 + 26
    return "\n".join(out)


# --------------------------------------------------------------------------
# page wrapper
# --------------------------------------------------------------------------

PAGE_CSS = """
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    :root {
      --color-paper:   {paper};
      --color-paper-2: {paper2};
      --color-ink:     {ink};
      --color-muted:   {muted};
      --color-soft:    {soft};
      --color-rule:    {rule};
      --color-accent:  {accent};
      --font-sans:     {f_sans};
      --font-serif:    {f_serif};
      --font-mono:     {f_mono};
    }
    body {
      font-family: var(--font-sans);
      background: var(--color-paper);
      color: var(--color-ink);
      min-height: 100vh;
      display: flex;
      align-items: flex-start;
      justify-content: center;
      padding: 3rem 2rem 4rem;
      -webkit-font-smoothing: antialiased;
    }
    .frame { max-width: 1280px; width: 100%; }
    .eyebrow {
      font-family: var(--font-mono);
      font-size: 0.66rem;
      font-weight: 500;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--color-muted);
      margin-bottom: 0.5rem;
    }
    h1 {
      font-family: var(--font-serif);
      font-size: clamp(1.5rem, 2.4vw + 0.75rem, 2.1rem);
      font-weight: 400;
      letter-spacing: -0.02em;
      line-height: 1.15;
      margin-bottom: 0.75rem;
    }
    .lede {
      font-size: 0.95rem;
      line-height: 1.5;
      color: var(--color-muted);
      max-width: 62ch;
      margin-bottom: 1.75rem;
    }
    .diagram-container { width: 100%; overflow-x: auto; }
    svg { width: 100%; min-width: {minwidth}px; display: block; }
    @media print {
      .diagram-container { overflow-x: visible; }
      svg { min-width: 0; }
    }
    .cards {
      display: grid;
      grid-template-columns: 1.1fr 1fr 0.9fr;
      gap: 1rem;
      margin-top: 2rem;
    }
    .card {
      background: {card};
      border: 1px solid var(--color-rule);
      border-radius: 6px;
      padding: 1.25rem;
    }
    .card-head { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.75rem; }
    .dot { width: 7px; height: 7px; border-radius: 50%; flex: none; }
    .dot-accent { background: var(--color-accent); }
    .dot-ink { background: var(--color-ink); }
    .dot-muted { background: var(--color-muted); }
    .card h3 { font-size: 0.95rem; font-weight: 600; letter-spacing: -0.01em; }
    .card ul { list-style: none; }
    .card li {
      font-size: 0.82rem;
      line-height: 1.5;
      color: var(--color-muted);
      padding-left: 0.9rem;
      position: relative;
      margin-bottom: 0.35rem;
    }
    .card li::before {
      content: "";
      position: absolute;
      left: 0;
      top: 0.65rem;
      width: 4px;
      height: 1px;
      background: var(--color-soft);
    }
    footer {
      margin-top: 2.5rem;
      padding-top: 1rem;
      border-top: 1px solid var(--color-rule);
      font-family: var(--font-mono);
      font-size: 0.7rem;
      letter-spacing: 0.04em;
      color: var(--color-soft);
      display: flex;
      justify-content: space-between;
      gap: 1rem;
      flex-wrap: wrap;
    }
    footer a { color: var(--color-muted); text-decoration: none; }
    footer a:hover { color: var(--color-accent); }
    @media (max-width: 860px) {
      .cards { grid-template-columns: 1fr; }
    }
"""


def page(
    *,
    slug: str,
    skin: str,
    eyebrow: str,
    h1: str,
    lede: str,
    svg_body: str,
    width: int,
    height: int,
    desc: str,
    cards: list[tuple[str, str, list[str]]],
    t: dict,
) -> str:
    card_html = []
    for dot, title, items in cards:
        lis = "".join(f"<li>{i}</li>" for i in items)
        card_html.append(
            '      <div class="card">\n'
            f'        <div class="card-head"><span class="dot dot-{dot}"></span>'
            f"<h3>{title}</h3></div>\n"
            f"        <ul>{lis}</ul>\n"
            "      </div>"
        )

    css = PAGE_CSS
    tokens = {
        "paper": t["paper"],
        "paper2": t["paper2"],
        "ink": t["ink"],
        "muted": t["muted"],
        "soft": t["soft"],
        "rule": t["rule"],
        "accent": t["accent"],
        "card": t["paper2"],
        "f_sans": F_SANS,
        "f_serif": F_SERIF,
        "f_mono": F_MONO,
        "minwidth": str(width),
    }
    for key, value in tokens.items():
        css = css.replace("{" + key + "}", value)

    joined = "\n".join(card_html)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{h1}</title>
  {FONTS_LINK}
  <style>{css}  </style>
</head>
<body>
  <div class="frame">
    <p class="eyebrow">{eyebrow}</p>
    <h1>{h1}</h1>
    <p class="lede">{lede}</p>

    <div class="diagram-container">
      <svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="{slug}-title {slug}-desc">
        <title id="{slug}-title">{h1}</title>
        <desc id="{slug}-desc">{desc}</desc>
        <defs>
{markers(t)}
        </defs>

{svg_body}
      </svg>
    </div>

    <div class="cards">
{joined}
    </div>

    <footer>
      <span>mdsarfarazalam840/SelfHeal @ 57a5cec · Diagram Design · {skin} skin</span>
      <span><a href="./index.html">All SelfHeal diagrams</a></span>
    </footer>
  </div>
</body>
</html>
"""


LOOP_CARDS = [
    (
        "accent",
        "The gate",
        [
            "OPA is default-deny; every allow is the absence of a deny rule.",
            "A production target needs approved true on the incident.",
            "delete, scale and anything outside the two allowed actions are denied.",
        ],
    ),
    (
        "ink",
        "The route",
        [
            "Each job is bounded: ten messages, then commit and exit.",
            "The offset commits only after the Supabase RPC returns.",
            "A failed handler exits without committing, so the event replays.",
        ],
    ),
    (
        "muted",
        "What cannot happen",
        [
            "No restarts, no scaling, no cloud API calls.",
            "The worst case is one issue comment or one runbook pull request.",
            "The blocked path stops before the managed boundary, not inside it.",
        ],
    ),
]

EVENT_CARDS = [
    (
        "accent",
        "The decision is the pivot",
        [
            "Allowed or denied, with a machine-readable reason.",
            "The reason is persisted verbatim in the event and the read model.",
            "A policy failure is a denial, never an allow.",
        ],
    ),
    (
        "ink",
        "Events are the contract",
        [
            "Four Avro subjects; evolution is additive only.",
            "event_id is a UUIDv5 over stable keys, so a retry reuses it.",
            "Tinybird ingests the same four topics into three pipes.",
        ],
    ),
    (
        "muted",
        "Read models are projections",
        [
            "Writes go through RPC functions ending in ON CONFLICT DO NOTHING.",
            "Stages 01 and 02 both land in incident_read_model.",
            "A replay of any event cannot create a second row.",
        ],
    ),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)

    for skin in ("light", "dark"):
        t = build(skin)
        suffix = "" if skin == "light" else "-dark"
        loop_slug = f"selfheal-loop{suffix}"
        ev_slug = f"selfheal-events{suffix}"

        (OUT / f"{loop_slug}.html").write_text(
            page(
                slug=loop_slug,
                skin=skin,
                eyebrow="Architecture · secure paved road",
                h1="SelfHeal remediation loop",
                lede=(
                    "One bounded route from a reported incident to a single GitHub side effect. "
                    "Every job runs in an ephemeral runner, reads and writes one append-only log, "
                    "and passes through an explicit policy gate before anything executes."
                ),
                svg_body=loop_svg(t),
                width=LOOP_W,
                height=LOOP_H,
                desc=(
                    "Architecture of the SelfHeal remediation loop: an operator dispatches an incident, "
                    "four ephemeral GitHub Actions jobs exchange Avro events through an Aiven Kafka log, "
                    "and OPA blocks any action outside the allowlist before remediation."
                ),
                cards=LOOP_CARDS,
                t=t,
            ),
            encoding="utf-8",
        )

        (OUT / f"{ev_slug}.html").write_text(
            page(
                slug=ev_slug,
                skin=skin,
                eyebrow="Event modeling · commands, events, read models",
                h1="One log, four events, three read models",
                lede=(
                    "Each command emits one immutable event; each event projects into the state "
                    "operators and the dashboard read. Stage order is scenario order, not elapsed time."
                ),
                svg_body=events_svg(t),
                width=EV_W,
                height=EV_H,
                desc=(
                    "Event model of SelfHeal: report, plan, decide and act stages, each with one command "
                    "that emits one Avro event and one read model that projects it."
                ),
                cards=EVENT_CARDS,
                t=t,
            ),
            encoding="utf-8",
        )

        print(f"wrote {loop_slug}.html and {ev_slug}.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
