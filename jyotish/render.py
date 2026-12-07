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
