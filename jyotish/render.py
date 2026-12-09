"""North Indian (diamond) chart as inline SVG."""

from __future__ import annotations

from html import escape

from .chart import VargaChart

ABBREVIATIONS = {
    "Sun": "Su", "Moon": "Mo", "Mars": "Ma", "Mercury": "Me", "Jupiter": "Ju",
    "Venus": "Ve", "Saturn": "Sa", "Rahu": "Ra", "Ketu": "Ke",
}

# Houses are fixed in a North Indian chart (house 1 at the top, counting
# anticlockwise); the sign numbers move. Coordinates are for a 400x400 box.
_TEXT_CENTER = {
    1: (200, 100), 2: (100, 40), 3: (36, 100), 4: (100, 200),
    5: (36, 300), 6: (100, 360), 7: (200, 300), 8: (300, 360),
    9: (364, 300), 10: (300, 200), 11: (364, 100), 12: (300, 40),
}
_SIGN_NUMBER = {
    1: (200, 182), 2: (100, 86), 3: (84, 100), 4: (182, 200),
    5: (84, 300), 6: (100, 314), 7: (200, 218), 8: (300, 314),
    9: (316, 300), 10: (218, 200), 11: (316, 100), 12: (300, 86),
}
_LINE_HEIGHT = 15


# Outline of each house in the 400x400 box (used to make a house glow).
HOUSE_POLYGONS = {
    1: "200,0 300,100 200,200 100,100", 2: "0,0 200,0 100,100", 3: "0,0 100,100 0,200",
    4: "0,200 100,100 200,200 100,300", 5: "0,200 100,300 0,400", 6: "0,400 100,300 200,400",
    7: "200,400 100,300 200,200 300,300", 8: "200,400 300,300 400,400", 9: "400,400 300,300 400,200",
    10: "400,200 300,300 200,200 300,100", 11: "400,200 300,100 400,0", 12: "400,0 300,100 200,0",
}


def lesson_svg(
    chart: VargaChart,
    *,
    draw: bool = False,
    numbers: str = "hidden",
    labels: dict[int, str] | None = None,
    signs: str = "show",
    planets: str = "show",
    glow: tuple[int, ...] = (),
    arrow: tuple[int, int] | None = None,
) -> str:
    """The chart for one card of the "How to read" lesson, with CSS animations.

    numbers: "hidden" | "pop" (house numbers and labels float in one by one)
    signs:   "hidden" | "fade" (sign numbers fade in one by one) | "show" | "faint"
    planets: "hidden" | "pop" (planets float into their houses) | "show" | "faint"
    The animation classes (lsn-*) are styled by the app's page CSS.
    """
    def delay(seconds: float) -> str:
        return f' style="animation-delay:{seconds:.2f}s"'

    frame = ('<rect x="1" y="1" width="398" height="398" pathLength="1"/>'
             '<line x1="1" y1="1" x2="399" y2="399" pathLength="1"/>'
             '<line x1="399" y1="1" x2="1" y2="399" pathLength="1"/>'
             '<polygon points="200,1 399,200 200,399 1,200" pathLength="1"/>')
    parts = [
        '<svg viewBox="0 0 400 400" xmlns="http://www.w3.org/2000/svg" class="lsn-svg" '
        'style="width:100%;max-width:440px;min-width:260px;height:auto;font-family:sans-serif" '
        f'role="img" aria-label="D1 chart, lesson view">',
        '<defs><marker id="lsn-head" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
        'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#ff4b4b"/></marker></defs>',
    ]
    for i, house in enumerate(glow):
        parts.append(f'<polygon points="{HOUSE_POLYGONS[house]}" fill="#ff4b4b" class="lsn-glow"{delay(i * 0.15)}/>')
    parts.append(f'<g fill="none" stroke="currentColor" stroke-width="1.5"'
                 f'{" class=" + chr(34) + "lsn-draw" + chr(34) if draw else ""}>{frame}</g>')

    if signs != "hidden":
        for i, house in enumerate(range(1, 13)):
            sx, sy = _SIGN_NUMBER[house]
            number = (chart.ascendant_sign + house - 1) % 12 + 1
            cls = ' class="lsn-fade"' + delay(0.3 + i * 0.18) if signs == "fade" else ""
            opacity = "0.3" if signs == "faint" else "0.6"
            parts.append(f'<text x="{sx}" y="{sy}" text-anchor="middle" dominant-baseline="middle" font-size="12" '
                         f'fill="currentColor" opacity="{opacity}"{cls}>{number}</text>')

    if numbers == "pop":
        # With labels, only the labelled houses get a number (card 2 shows house 1 alone).
        for i, house in enumerate(sorted(labels) if labels else range(1, 13)):
            cx, cy = _TEXT_CENTER[house]
            parts.append(
                f'<g class="lsn-pop"{delay(0.2 + i * 0.22)}>'
                f'<text x="{cx}" y="{cy - 9}" text-anchor="middle" dominant-baseline="middle" font-size="20" '
                f'font-weight="700" fill="currentColor">{house}</text>'
                f'<text x="{cx}" y="{cy + 12}" text-anchor="middle" dominant-baseline="middle" font-size="12" '
                f'fill="currentColor" opacity="0.75">{escape((labels or {}).get(house, ""))}</text></g>'
            )

    if planets != "hidden":
        occupants: dict[int, list[str]] = {h: [] for h in range(1, 13)}
        occupants[1].append("Asc")
        for p in chart.placements:
            occupants[p.house].append(ABBREVIATIONS[p.name] + ("(R)" if p.retrograde else ""))
        step = 0
        for house in range(1, 13):
            labels_here = occupants[house]
            lines = [" ".join(labels_here[i:i + 2]) for i in range(0, len(labels_here), 2)]
            cx, cy = _TEXT_CENTER[house]
            top = cy - (len(lines) - 1) * _LINE_HEIGHT / 2
            for i, line in enumerate(lines):
                attrs = ""
                if planets == "pop":
                    attrs = ' class="lsn-pop"' + delay(0.3 + step * 0.3)
                    step += 1
                elif planets == "faint":
                    attrs = ' opacity="0.3"'
                parts.append(f'<text x="{cx}" y="{top + i * _LINE_HEIGHT:.1f}" text-anchor="middle" '
                             f'dominant-baseline="middle" font-size="13" font-weight="600" fill="currentColor"'
                             f'{attrs}>{escape(line)}</text>')

    if arrow:
        (x1, y1), (x2, y2) = _TEXT_CENTER[arrow[0]], _TEXT_CENTER[arrow[1]]
        length = max(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5, 1)
        trim = min(26, length / 3)  # start and stop short of the labels
        ux, uy = (x2 - x1) / length * trim, (y2 - y1) / length * trim
        x1, y1, x2, y2 = x1 + ux, y1 + uy, x2 - ux, y2 - uy
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#ff4b4b" stroke-width="3" '
                     f'stroke-linecap="round" marker-end="url(#lsn-head)" pathLength="1" class="lsn-arrow"/>')
    parts.append("</svg>")
    return "".join(parts)


def house_map_svg(labels: dict[int, str]) -> str:
    """An empty North Indian chart showing which diamond/triangle is which house."""
    parts = [
        '<svg viewBox="0 0 400 400" xmlns="http://www.w3.org/2000/svg" '
        'style="width:100%;max-width:300px;height:auto;font-family:sans-serif" '
        'role="img" aria-label="Map of the 12 houses in a North Indian chart">',
        '<g fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.6">',
        '<rect x="1" y="1" width="398" height="398"/>',
        '<line x1="1" y1="1" x2="399" y2="399"/><line x1="399" y1="1" x2="1" y2="399"/>',
        '<polygon points="200,1 399,200 200,399 1,200"/>',
        "</g>",
        # House 1 highlighted: that is where every reading starts.
        '<polygon points="200,6 296,100 200,194 104,100" fill="#ff4b4b" opacity="0.18"/>',
    ]
    for house in range(1, 13):
        cx, cy = _TEXT_CENTER[house]
        parts.append(
            f'<text x="{cx}" y="{cy - 9}" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="20" font-weight="700" fill="currentColor">{house}</text>'
            f'<text x="{cx}" y="{cy + 12}" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="12" fill="currentColor" opacity="0.75">{escape(labels.get(house, ""))}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def north_indian_svg(chart: VargaChart) -> str:
    """Draw any divisional chart (use chart.varga(1) for the D1 / rashi chart)."""
    occupants: dict[int, list[str]] = {h: [] for h in range(1, 13)}
    occupants[1].append("Asc")
    for p in chart.placements:
        occupants[p.house].append(ABBREVIATIONS[p.name] + ("(R)" if p.retrograde else ""))

    parts = [
        '<svg viewBox="0 0 400 400" xmlns="http://www.w3.org/2000/svg" '
        'style="width:100%;max-width:460px;min-width:260px;height:auto;font-family:sans-serif" '
        f'role="img" aria-label="D{chart.division} {chart.name} chart, North Indian style">',
        '<g fill="none" stroke="currentColor" stroke-width="1.5">',
        '<rect x="1" y="1" width="398" height="398"/>',
        '<line x1="1" y1="1" x2="399" y2="399"/><line x1="399" y1="1" x2="1" y2="399"/>',
        '<polygon points="200,1 399,200 200,399 1,200"/>',
        "</g>",
    ]
    for house in range(1, 13):
        sx, sy = _SIGN_NUMBER[house]
        sign_number = (chart.ascendant_sign + house - 1) % 12 + 1
        parts.append(
            f'<text x="{sx}" y="{sy}" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="12" fill="currentColor" opacity="0.55">{sign_number}</text>'
        )
        # Two labels per line keeps them inside the small triangular houses.
        labels = occupants[house]
        lines = [" ".join(labels[i:i + 2]) for i in range(0, len(labels), 2)]
        cx, cy = _TEXT_CENTER[house]
        top = cy - (len(lines) - 1) * _LINE_HEIGHT / 2
        for i, line in enumerate(lines):
            parts.append(
                f'<text x="{cx}" y="{top + i * _LINE_HEIGHT:.1f}" text-anchor="middle" '
                f'dominant-baseline="middle" font-size="13" font-weight="600" '
                f'fill="currentColor">{escape(line)}</text>'
            )
    parts.append("</svg>")
    # One line: Streamlit's markdown renderer breaks HTML that contains blank lines.
    return "".join(parts)
