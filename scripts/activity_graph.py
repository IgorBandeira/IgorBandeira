#!/usr/bin/env python3
"""Gera um gráfico de atividade (contribuições dos últimos N dias) em SVG.

Substitui o github-readme-activity-graph.vercel.app: roda dentro do GitHub
Actions, consulta a API GraphQL do GitHub e grava o SVG no próprio repositório.
Usa somente a biblioteca padrão do Python (nada para instalar).

Uso:
    GITHUB_TOKEN=... python3 scripts/activity_graph.py --user IgorBandeira --out profile/activity-graph.svg
"""
import argparse
import datetime as dt
import json
import math
import os
import sys
import urllib.request
from xml.sax.saxutils import escape

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch_days(login, days, token):
    now = dt.datetime.now(dt.timezone.utc)
    start = (now - dt.timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    payload = json.dumps({
        "query": QUERY,
        "variables": {"login": login, "from": start.isoformat(), "to": now.isoformat()},
    }).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "readme-activity-graph",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    if data.get("errors"):
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    user = (data.get("data") or {}).get("user")
    if user is None:
        raise RuntimeError(f"User '{login}' not found")
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    first, last = start.date().isoformat(), now.date().isoformat()
    result = sorted(
        (d["date"], d["contributionCount"])
        for w in weeks
        for d in w["contributionDays"]
        if first <= d["date"] <= last
    )
    return result[-days:]


def nice_step(max_value, target_lines=5):
    """Escolhe um passo 'redondo' (1, 2, 5, 10, 20...) para as linhas do eixo Y."""
    raw = max(max_value, 1) / target_lines
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return max(1, int(m * mag))
    return max(1, int(10 * mag))


def render_svg(days, title, colors, width=1200, height=420, border=False):
    pad_l, pad_r, pad_t, pad_b = 80, 40, 90, 70
    cw, ch = width - pad_l - pad_r, height - pad_t - pad_b
    counts = [c for _, c in days]
    total = sum(counts)
    step = nice_step(max(counts) if counts else 0)
    y_max = step * max(1, math.ceil(max(counts or [0]) / step))
    if y_max == max(counts or [0]):  # folga para o ponto mais alto não encostar no topo
        y_max += step
    n = len(days)

    def x(i):
        return pad_l + (cw * i / (n - 1) if n > 1 else cw / 2)

    def y(v):
        return pad_t + ch - ch * v / y_max

    font = "'Segoe UI', Ubuntu, 'Helvetica Neue', Helvetica, Arial, sans-serif"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        "<defs>",
        '<linearGradient id="area" x1="0" y1="0" x2="0" y2="1">',
        f'<stop offset="0%" stop-color="{colors["area"]}" stop-opacity="0.45"/>',
        f'<stop offset="100%" stop-color="{colors["area"]}" stop-opacity="0.02"/>',
        "</linearGradient>",
        "</defs>",
        f"<style>text{{font-family:{font};}}</style>",
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6" '
        f'fill="{colors["bg"]}"' + (f' stroke="{colors["grid"]}"' if border else "") + "/>",
        f'<text x="{width / 2}" y="42" text-anchor="middle" font-size="24" font-weight="600" '
        f'fill="{colors["title"]}">{escape(title)}</text>',
        f'<text x="{width / 2}" y="68" text-anchor="middle" font-size="14" '
        f'fill="{colors["muted"]}">Last {n} days · {total} contributions</text>',
    ]

    # Grade horizontal + rótulos do eixo Y
    v = 0
    while v <= y_max:
        yy = y(v)
        out.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{width - pad_r}" y2="{yy:.1f}" '
                   f'stroke="{colors["grid"]}" stroke-width="1"'
                   + ("" if v == 0 else ' stroke-dasharray="4 4"') + "/>")
        out.append(f'<text x="{pad_l - 12}" y="{yy + 4:.1f}" text-anchor="end" font-size="12" '
                   f'fill="{colors["muted"]}">{v}</text>')
        v += step

    # Rótulos do eixo X (dia do mês)
    for i, (date, _) in enumerate(days):
        out.append(f'<text x="{x(i):.1f}" y="{pad_t + ch + 22}" text-anchor="middle" font-size="12" '
                   f'fill="{colors["muted"]}">{int(date[8:10])}</text>')

    # Títulos dos eixos
    out.append(f'<text x="{width / 2}" y="{height - 14}" text-anchor="middle" font-size="13" '
               f'fill="{colors["title"]}">Days</text>')
    out.append(f'<text transform="translate(24 {pad_t + ch / 2}) rotate(-90)" text-anchor="middle" '
               f'font-size="13" fill="{colors["title"]}">Contributions</text>')

    if n:
        pts = [(x(i), y(c)) for i, c in enumerate(counts)]
        line = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        base = y(0)
        area = f"{pts[0][0]:.1f},{base:.1f} {line} {pts[-1][0]:.1f},{base:.1f}"
        out.append(f'<polygon points="{area}" fill="url(#area)"/>')
        out.append(f'<polyline points="{line}" fill="none" stroke="{colors["line"]}" '
                   f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
        for (px, py), (date, c) in zip(pts, days):
            out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{colors["point"]}" '
                       f'stroke="{colors["bg"]}" stroke-width="1.5"><title>{date}: {c}</title></circle>')

    out.append("</svg>")
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user", required=True, help="GitHub username")
    p.add_argument("--out", required=True, help="Output SVG path")
    p.add_argument("--days", type=int, default=31)
    p.add_argument("--title", help="Default: \"<user>'s Contribution Graph\"")
    p.add_argument("--input", help="Render from a local JSON list of [date, count] instead of calling the API")
    p.add_argument("--border", action="store_true")
    p.add_argument("--bg", default="#0d1117")
    p.add_argument("--title-color", default="#74B6F7")
    p.add_argument("--line", default="#0078FF")
    p.add_argument("--area", default="#0078FF")
    p.add_argument("--point", default="#74B6F7")
    p.add_argument("--grid", default="#21262d")
    p.add_argument("--muted", default="#8b949e")
    a = p.parse_args()

    try:
        if a.input:
            with open(a.input, encoding="utf-8") as f:
                days = [tuple(d) for d in json.load(f)]
        else:
            token = os.environ.get("GITHUB_TOKEN")
            if not token:
                raise RuntimeError("GITHUB_TOKEN is not set")
            days = fetch_days(a.user, a.days, token)
    except Exception as exc:  # mantém o SVG anterior se a API falhar
        print(f"::error::activity graph not updated: {exc}", file=sys.stderr)
        return 1

    colors = {"bg": a.bg, "title": a.title_color, "line": a.line, "area": a.area,
              "point": a.point, "grid": a.grid, "muted": a.muted}
    svg = render_svg(days, a.title or f"{a.user}'s Contribution Graph", colors, border=a.border)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Wrote {a.out} ({len(days)} days, {sum(c for _, c in days)} contributions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
