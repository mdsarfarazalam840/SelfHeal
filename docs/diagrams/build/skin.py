"""Resolve the Diagram Design skin from the pinned profile.

The four published figures used the shipped light and dark tokens. Rather than
keep a second copy of them in the generator, this module reads the effective
style guide the way the skill resolves it: the `.diagram-design` marker names a
profile in ~/.diagram-design/profiles/, and that file's `### Semantic roles`
table is the only token source. Ink- and muted-derived fills are computed as
`role @ opacity`, exactly as the guide states them.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
MARKER = REPO_ROOT / ".diagram-design"
LIBRARY = Path.home() / ".diagram-design" / "profiles"
SHIPPED = Path.home() / ".agents" / "skills" / "diagram-design" / "references" / "style-guide.md"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

ROW_RE = re.compile(r"^\|\s*`([a-z0-9-]+)`\s*\|[^|]*\|\s*`([^`]+)`[^|]*\|\s*`([^`]+)`[^|]*\|", re.M)


class SkinError(RuntimeError):
    pass


def resolve_guide() -> tuple[str, Path]:
    """Marker first, then the installed working copy."""
    if MARKER.is_file():
        raw = MARKER.read_text(encoding="utf-8")
        text = raw.strip()
        if text.startswith("profile:"):
            slug = text.split(":", 1)[1].strip()
            if SLUG_RE.match(slug):
                path = LIBRARY / f"{slug}.md"
                if path.is_file():
                    return slug, path
                raise SkinError(f"marker names profile {slug!r} but {path} does not exist")
            raise SkinError(f"marker slug {slug!r} is not a valid slug")
        raise SkinError("marker must contain exactly one line: profile: <slug>")
    if SHIPPED.is_file():
        return "shipped", SHIPPED
    raise SkinError("no profile marker and no installed style guide")


def tokens(skin: str) -> dict[str, str]:
    """The role table, resolved to one column (light or dark)."""
    slug, path = resolve_guide()
    body = path.read_text(encoding="utf-8")
    col = 1 if skin == "light" else 2
    roles: dict[str, str] = {}
    for match in ROW_RE.finditer(body):
        roles[match.group(1)] = match.group(col + 1).strip()
    missing = {"paper", "ink", "muted", "soft", "accent", "link"} - roles.keys()
    if missing:
        raise SkinError(f"profile {slug!r} is missing roles: {sorted(missing)}")
    return roles


def rgba(value: str, alpha: float) -> str:
    """`ink @ 0.05` -> rgba(45,49,66,0.05), for hex roles only."""
    value = value.strip()
    if not value.startswith("#"):
        raise SkinError(f"cannot apply opacity to non-hex role {value!r}")
    hexed = value[1:]
    if len(hexed) == 3:
        hexed = "".join(c * 2 for c in hexed)
    r, g, b = (int(hexed[i : i + 2], 16) for i in (0, 2, 4))
    dec = f"{alpha:.3f}"
    if dec.endswith("0"):
        dec = dec[:-1]
    return f"rgba({r},{g},{b},{dec})"


def build(skin: str) -> dict[str, str]:
    roles = tokens(skin)
    ink = roles["ink"]
    muted = roles["muted"]
    if skin == "light":
        base = {
            "skin": "light",
            "paper": roles["paper"],
            "paper2": roles.get("paper-2", roles["paper"]),
            "ink": ink,
            "muted": muted,
            "soft": roles["soft"],
            "rule": roles.get("rule", rgba(ink, 0.12)),
            "rule_solid": roles.get("rule-solid", muted),
            "accent": roles["accent"],
            "accent_tint": roles.get("accent-tint", rgba(roles["accent"], 0.08)),
            "link": roles["link"],
            "fill_backend": "#ffffff",
            "zone_fill": rgba(ink, 0.02),
            "zone_stroke": rgba(ink, 0.10),
        }
    else:
        base = {
            "skin": "dark",
            "paper": roles["paper"],
            "paper2": roles.get("paper-2", roles["paper"]),
            "ink": ink,
            "muted": muted,
            "soft": roles["soft"],
            "rule": roles.get("rule", rgba(ink, 0.12)),
            "rule_solid": roles.get("rule-solid", muted),
            "accent": roles["accent"],
            "accent_tint": roles.get("accent-tint", rgba(roles["accent"], 0.10)),
            "link": roles["link"],
            "fill_backend": rgba(ink, 0.06),
            "zone_fill": rgba(ink, 0.025),
            "zone_stroke": rgba(ink, 0.10),
        }
    base.update(
        {
            "fill_store": rgba(ink, 0.05 if skin == "light" else 0.09),
            "fill_external": rgba(ink, 0.03),
            "fill_input": rgba(muted, 0.10),
            "fill_optional": rgba(ink, 0.02),
            "stroke_external": rgba(ink, 0.30),
            "stroke_optional": rgba(ink, 0.20 if skin == "light" else 0.22),
            "tag_fill": "transparent",
        }
    )
    return base


if __name__ == "__main__":
    for name in ("light", "dark"):
        t = build(name)
        print(name, t["paper"], t["ink"], t["accent"], t["fill_backend"])
