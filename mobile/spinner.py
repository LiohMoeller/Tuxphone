"""Plymouth two-step consumes PNG frames. Render each at its final size from SVG."""
from pathlib import Path
import sys
import cairosvg

root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
for prefix, count in [('throbber', 30), ('animation', 36)]:
    for i in range(count):
        fade = 1 if prefix == 'throbber' else 1 - i / (count - 1)
        angle = i * 360 / 30
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
        <g fill="none" stroke-width="9" opacity="{fade}">
          <circle cx="72" cy="72" r="61" stroke="#414657"/>
          <circle cx="72" cy="72" r="61" stroke="#fafbff" stroke-linecap="round"
                  stroke-dasharray="118 300" transform="rotate({angle} 72 72)"/>
        </g></svg>"""
        cairosvg.svg2png(bytestring=svg.encode(), write_to=str(root / f'{prefix}-{i+1:04}.png'))
