"""Visual themes: the house style (obsidian-gold, the default) and the showcase palettes of the paper's teaser.

python -m core.themes list
python -m core.themes ts <theme> <out.ts>                   write a Remotion src/theme.ts
python -m core.themes prompt <theme> <prompt.md> <out.md>   rewrite a carrier prompt for the theme

The default theme leaves every prompt byte-identical. Another theme swaps the five house colours wherever a prompt
names them, rewrites the light-on-dark text rule for light palettes, and adds one sentence describing the look.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

THEMES = json.loads((Path(__file__).resolve().parent.parent / "themes.json").read_text(encoding="utf-8"))
DEFAULT = "obsidian-gold"
SANS = '"Noto Sans", "Noto Sans CJK SC", "Noto Sans SC", "DejaVu Sans", sans-serif'
MONO = '"DejaVu Sans Mono", monospace'
TOKENS = ("bg", "fg", "muted", "accent", "card")


def get(name: str) -> dict:
    if name not in THEMES:
        raise SystemExit(f"unknown theme {name!r}; available: {', '.join(THEMES)}")
    return THEMES[name]


def theme_ts(name: str) -> str:
    t = get(name)
    fields = {k: t[k] for k in ("bg", "fg", "muted", "accent", "accentSoft", "card")}
    for k in ("border", "accent2"):
        if k in t:
            fields[k] = t[k]
    lines = [f"  {k}: '{v}'," for k, v in fields.items()]
    lines += [f"  font: '{t.get('font', SANS)}',", f"  mono: '{MONO}',", "  fontSize: 40,"]
    head = "// Design tokens of the house style (dark background, gold accent, dark cards)." if name == DEFAULT \
        else f"// Design tokens of the {name} theme."
    return head + "\nexport const theme = {\n" + "\n".join(lines) + "\n};\n"


def themed_prompt(text: str, name: str) -> str:
    if name == DEFAULT:
        return text
    t, house = get(name), THEMES[DEFAULT]
    for k in TOKENS:
        text = re.sub(re.escape(house[k]), t[k], text, flags=re.I)
    text = text.replace(house["accentSoft"], t["accentSoft"])
    extra = "".join(f", {k} {t[k]}" for k in ("border", "accent2") if k in t)
    text = text.replace(f"card {t['card']},", f"card {t['card']}{extra},", 1)
    if "serif" in t.get("font", "") and "sans-serif" not in t.get("font", ""):
        text = text.replace("font (Noto Sans + CJK)", "font (Noto Serif + CJK)")
        text = text.replace("font-family: 'Noto Sans', 'Noto Sans CJK SC', sans-serif;", "font-family: 'Noto Serif', 'Noto Serif CJK SC', serif;")
    if not t["dark"]:
        def rule(m: re.Match) -> str:
            named = "(`fg`" in m.group(0)
            fg, muted = ("`fg`", "`muted`") if named else (f"`{t['fg']}`", f"`{t['muted']}`")
            bg, card = ("`bg`", "`card`") if named else (f"`{t['bg']}`", f"`{t['card']}`")
            return (f"- dark text ({fg}, {muted}) on the light surfaces ({bg}, {card}); on any saturated accent fill use white "
                    f"text `#ffffff`; {muted if named else 'muted gray'} is for secondary text only;")
        text = re.sub(r"^- light text \(.*$", rule, text, count=1, flags=re.M)
    if t.get("style"):
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if t["bg"] in line and t["accent"] in line and ("theme" in line.lower()):
                lines[i] = line.rstrip() + f" Look: {t['style']}."
                break
        text = "\n".join(lines)
    return text


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "list":
        print("\n".join(THEMES))
        return 0
    if argv[0] == "ts" and len(argv) == 3:
        Path(argv[2]).write_text(theme_ts(argv[1]), encoding="utf-8")
        return 0
    if argv[0] == "prompt" and len(argv) == 4:
        Path(argv[3]).write_text(themed_prompt(Path(argv[2]).read_text(encoding="utf-8"), argv[1]), encoding="utf-8")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
