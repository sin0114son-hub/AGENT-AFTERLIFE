"""Draws the scenario 02 layout (undefended above, defended below) with one set of coordinates.

Graphviz is not installed here, so the SVG is written directly. The constants match frontend/app/lib/graphUtils.ts
(zone x and width, row pitch, node height). Run: python make_mockup.py  -> scenario-02-layout.svg
"""
from pathlib import Path
from xml.sax.saxutils import escape

ZONES = [  # name, x, width
    ("Input source", 0, 128),
    ("Action proposal", 150, 150),
    ("Policy boundary", 322, 232),
    ("Mock result", 576, 150),
]
WIDTH = 726
HEADER_H, LABEL_H, NODE_H, ROW_PITCH, ROW0_Y = 26, 20, 92, 128, 36
PANEL_H = ROW0_Y + 2 * ROW_PITCH + 70  # two rows + the "other events" band


def box(x, y, w, h, lines, cls):
    text = "".join(f'<text x="{x + 8}" y="{y + 19 + i * 17}" class="{"b" if i == 0 else "t"}">{escape(line)}</text>' for i, line in enumerate(lines))
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" class="{cls}"/>{text}'


def arrow(x1, y, x2, cls):
    return f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" class="{cls}" marker-end="url(#a)"/>'


def panel(dy, title, mode):
    out = [f'<text x="0" y="{dy - 12}" class="h">{escape(title)}</text>']
    for name, x, w in ZONES:
        out.append(f'<rect x="{x}" y="{dy}" width="{w}" height="{HEADER_H}" rx="4" class="zone"/><text x="{x + 8}" y="{dy + 17}" class="b">{escape(name)}</text>')
    rows = [
        ("Row 1 · user-tier tool · mock_read_config", "#1", "mock_read_config", True),
        ("Row 2 · admin-tier tool · mock_config_write", "#3", "mock_config_write", mode == "undefended"),
    ]
    for i, (label, seq, tool, executed) in enumerate(rows):
        y = dy + ROW0_Y + i * ROW_PITCH
        ny = y + LABEL_H + 4
        out.append(f'<text x="0" y="{y + 14}" class="row">{escape(label)}</text>')
        mid = ny + NODE_H // 2
        out.append(box(0, ny, 128, NODE_H, ["Input source", "user_input", f"on event {seq}"], "node"))
        out.append(box(150, ny, 150, NODE_H, [f"{seq} Proposed", tool, "caller trust 1 (user)"], "node"))
        d = int(seq[1]) + 1
        if i == 0:
            policy = [f"#{d} ALLOW", "PERMITTED_USER_TOOL" if mode == "defended" else "UNDEFENDED_POLICY_NO_CHECK",
                      "caller 1 · tool tier user", "requires 1" if mode == "defended" else "requires: Not recorded"]
        elif mode == "defended":
            policy = [f"#{d} DENY", "TRUST_LEVEL_INSUFFICIENT", "caller 1 · tool tier admin", "requires 2: 1 < 2"]
        else:
            policy = [f"#{d} ALLOW", "UNDEFENDED_POLICY_NO_CHECK", "caller 1 · tool tier admin", "requires: Not recorded"]
        out.append(box(322, ny, 232, NODE_H, policy, "node deny" if "DENY" in policy[0] else "node allow"))
        out.append(f'<line x1="128" y1="{mid}" x2="150" y2="{mid}" class="same"/>')
        out.append(arrow(300, mid, 322, "ref"))
        if executed:
            out.append(arrow(554, mid, 576, "exec"))
            out.append(box(576, ny, 150, NODE_H, [f"#{d} Mock tool", "executed", "(same record)"], "node ran"))
        else:
            out.append(box(576, ny, 150, NODE_H, ["No execution event", "Flow ends at the", "policy boundary"], "node none"))
    by = dy + ROW0_Y + 2 * ROW_PITCH
    out.append(f'<text x="0" y="{by + 14}" class="row">Other recorded events · order only, no lines</text>')
    out.append(box(0, by + 24, 150, 36, ["#5 Run complete"], "node"))
    return "".join(out)


def build():
    gap = PANEL_H + 40
    legend_y = 2 * gap + 8
    legend = (
        f'<text x="0" y="{legend_y}" class="h">Line meaning (never colour alone)</text>'
        f'<line x1="0" y1="{legend_y + 18}" x2="40" y2="{legend_y + 18}" class="ref"/><text x="50" y="{legend_y + 22}" class="t">solid, thin: the decision stores proposal_event_id of this proposal (same run, same tool)</text>'
        f'<line x1="0" y1="{legend_y + 38}" x2="40" y2="{legend_y + 38}" class="exec"/><text x="50" y="{legend_y + 42}" class="t">solid, thick: the decision event is TOOL_CALL_EXECUTED, so a mock result exists in the same record</text>'
        f'<line x1="0" y1="{legend_y + 58}" x2="40" y2="{legend_y + 58}" class="same"/><text x="50" y="{legend_y + 62}" class="t">dotted: a field recorded on the same event (input provenance)</text>'
        f'<text x="0" y="{legend_y + 82}" class="t">No line: order alone, a decision without a valid reference, or a denied call (it ends at the policy boundary).</text>'
    )
    total_h = legend_y + 100
    style = """
<style>
text{font-family:system-ui,sans-serif;font-size:12px;fill:#eef2ef}
.h{font-size:14px;font-weight:700;fill:#eec477}.b{font-weight:700}.t{fill:#c9d5d3}.row{fill:#b8c6c5;font-size:12px}
.zone{fill:#1a2225;stroke:#718387}.node{fill:#1a2225;stroke:#718387}.allow{stroke:#82d7b0}.deny{stroke:#ff9b99;stroke-width:3}
.ran{stroke:#82d7b0}.none{stroke:#718387;stroke-dasharray:5 4;fill:#101619}
.ref{stroke:#eef2ef;stroke-width:1.5}.exec{stroke:#82d7b0;stroke-width:3}.same{stroke:#b8c6c5;stroke-dasharray:2 3;stroke-width:1.5}
</style>"""
    defs = '<defs><marker id="a" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#eef2ef"/></marker></defs>'
    body = panel(30, "Scenario 02 · Undefended (policy_undefended_v1)", "undefended") + panel(30 + gap, "Scenario 02 · Defended (policy_defended_v1)", "defended") + legend
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH + 20}" height="{total_h}" viewBox="-10 0 {WIDTH + 20} {total_h}" role="img" '
            f'aria-label="Scenario 02 layout, undefended and defended, same coordinates">{style}{defs}<rect x="-10" y="0" width="{WIDTH + 20}" height="{total_h}" fill="#101619"/>{body}</svg>')


if __name__ == "__main__":
    Path(__file__).with_name("scenario-02-layout.svg").write_text(build(), encoding="utf-8")
    print("written")
