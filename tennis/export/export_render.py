"""Rendert die Gruppenphase einer Division als PNG-Bild bzw. als WhatsApp-Text.

Bewusst ohne Flask-/DB-Zugriff: die Routen in routes/export_images.py bauen die
Datenklassen unten und rufen hier nur noch die beiden render_*-Funktionen auf.
"""
import os
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from io import BytesIO
from typing import List, Optional

from PIL import Image, ImageDraw, ImageFont

from tennis.export import stil

# Alle Layoutmaße sind bereits in Zielpixeln (Faktor SCALE), damit direkt in der
# Endauflösung gezeichnet wird - Hochskalieren im Nachhinein würde den Text weichzeichnen.
SCALE = 2


def _s(v):
    return v * SCALE


COL_WIDTH = _s(800)
COL_GAP = _s(24)
MARGIN = _s(24)
PAD = _s(20)

HEADER_H = _s(116)
FOOTER_H = _s(40)

GROUP_TITLE_H = _s(40)
TABLE_HEAD_H = _s(28)
TABLE_ROW_H = _s(30)
SECTION_GAP = _s(14)
SUBTITLE_H = _s(30)
ROUND_LABEL_H = _s(28)
MATCH_ROW_H = _s(28)
MATCH_WRAP_H = _s(24)
BLOCK_GAP = _s(30)

CELL_PAD = _s(8)
DY_CELL = _s(7)
DY_ROW = _s(6)
DY_TITLE = _s(4)
RULE_W = _s(2)
LINE_W = SCALE

MAX_TEXT_WIDTH = 38
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

@dataclass
class StandingLine:
    rank: int
    team: str
    played: int
    wins: int
    losses: int
    points: int
    games_for: int
    games_against: int
    diff: int


@dataclass
class MatchLine:
    round_label: str
    when: str
    team1: str
    team2: str
    score: str


@dataclass
class GroupBlock:
    name: str
    rows: List[StandingLine] = field(default_factory=list)
    matches: List[MatchLine] = field(default_factory=list)


@dataclass
class DivisionExport:
    tournament_name: str
    division_name: str
    division_color: str
    groups: List[GroupBlock] = field(default_factory=list)
    generated_at: Optional[datetime] = None
    #: Welcher Teil des Turniers gezeigt wird – steht in Bild- und Textkopf.
    abschnitt: str = "Gruppenphase"


def format_when(dt):
    if dt is None:
        return ""
    return f"{WEEKDAYS[dt.weekday()]} {dt.strftime('%d.%m.')} {dt.strftime('%H:%M')}"


def _rgb(value, fallback=stil.AKZENT):
    if not value:
        return fallback
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) != 6:
        return fallback
    try:
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return fallback


@lru_cache(maxsize=64)
def _load_font(size, schnitt=stil.NORMAL):
    return ImageFont.truetype(os.path.join(stil.SCHRIFTEN, f"{schnitt}.ttf"), _s(size))


def _text_w(draw, text, font):
    return draw.textlength(text, font=font)


def _ellipsize(draw, text, font, max_w):
    if _text_w(draw, text, font) <= max_w:
        return text
    cut = text
    while cut and _text_w(draw, cut + "…", font) > max_w:
        cut = cut[:-1]
    return (cut + "…") if cut else "…"


def _rounds(matches):
    """Matches in gegebener Reihenfolge nach round_label gruppieren."""
    out = []
    for m in matches:
        if not out or out[-1][0] != m.round_label:
            out.append((m.round_label, []))
        out[-1][1].append(m)
    return out


# --- PNG ---------------------------------------------------------------

_F_TITLE = (30, stil.TITEL)
_F_SUB = (15, stil.NORMAL)
_F_GROUP = (22, stil.TITEL)
_F_TH = (14, stil.FETT)
_F_TD = (16, stil.NORMAL)
_F_SEC = (16, stil.FETT)
_F_ROUND = (14, stil.FETT)
_F_SCORE = (15, stil.FETT)
_F_MATCH = (15, stil.NORMAL)
_F_FOOT = (13, stil.NORMAL)

INNER_W = COL_WIDTH - 2 * PAD
_RANK_COL_W = _s(34)
_NUM_COLS = [("Sp", _s(34)), ("S", _s(30)), ("N", _s(30)), ("Pkt", _s(40)),
             ("Spiele", _s(70)), ("Diff", _s(46))]
TEAM_COL_W = INNER_W - _RANK_COL_W - sum(w for _, w in _NUM_COLS)
TIME_COL_W = _s(140)
SCORE_COL_W = _s(120)
PAIR_COL_W = INNER_W - TIME_COL_W - SCORE_COL_W


_PROBE = ImageDraw.Draw(Image.new("RGB", (1, 1)))


def _pair_lines(match):
    """Begegnung als eine Zeile - oder auf zwei umgebrochen, wenn sie zu breit ist.

    Echte 3er-Teams ("A & B & C - D & E & F") passen nie in eine Zeile; abschneiden
    würde den Gegner unlesbar machen, deshalb lieber umbrechen.
    """
    font = _load_font(*_F_MATCH)
    pair = f"{match.team1} – {match.team2}"
    if _text_w(_PROBE, pair, font) <= PAIR_COL_W - CELL_PAD:
        return [pair]
    return [match.team1, f"– {match.team2}"]


def _match_height(match):
    return MATCH_ROW_H + (MATCH_WRAP_H if len(_pair_lines(match)) > 1 else 0)


def _measure_block(group):
    h = GROUP_TITLE_H
    if not group.rows and not group.matches:
        return h + MATCH_ROW_H
    if group.rows:
        h += TABLE_HEAD_H + TABLE_ROW_H * len(group.rows) + SECTION_GAP
    if group.matches:
        h += SUBTITLE_H
        for _, matches in _rounds(group.matches):
            h += ROUND_LABEL_H + sum(_match_height(m) for m in matches)
    return h


def _choose_columns(heights, cols):
    """Gruppenblöcke auf 1-2 Spalten verteilen.

    Die Reihenfolge bleibt erhalten und wird nur umgebrochen (nicht wie bei
    einer reinen Höhenbalance umsortiert), damit die Gruppen im Bild weiter
    von links oben nach rechts unten zu lesen sind.
    """
    if cols in (1, 2):
        n = cols
    else:
        n = 2 if (len(heights) > 1 and sum(heights) > COL_WIDTH * 1.6) else 1
    n = min(n, max(1, len(heights)))

    spans = [h + BLOCK_GAP for h in heights]
    target = sum(spans) / n
    buckets, totals = [[]], [0]
    for idx, span in enumerate(spans):
        remaining = len(spans) - idx
        cur = len(buckets) - 1
        needs_break = totals[cur] > 0 and totals[cur] + span / 2 > target
        if cur < n - 1 and (needs_break or remaining <= n - 1 - cur):
            buckets.append([])
            totals.append(0)
            cur += 1
        buckets[cur].append(idx)
        totals[cur] += span
    return buckets, totals


def _draw_table(draw, group, x, y):
    th = _load_font(*_F_TH)
    td = _load_font(*_F_TD)
    draw.line([(x, y + TABLE_HEAD_H), (x + INNER_W, y + TABLE_HEAD_H)], fill=stil.TINTE, width=RULE_W)
    draw.text((x + CELL_PAD, y + DY_CELL), "#", font=th, fill=stil.LEISE)
    draw.text((x + _RANK_COL_W, y + DY_CELL), "Team", font=th, fill=stil.LEISE)
    cx = x + _RANK_COL_W + TEAM_COL_W
    for label, w in _NUM_COLS:
        draw.text((cx + w - CELL_PAD - _text_w(draw, label, th), y + DY_CELL),
                  label, font=th, fill=stil.LEISE)
        cx += w
    y += TABLE_HEAD_H

    for row in group.rows:
        draw.text((x + CELL_PAD, y + DY_CELL), str(row.rank), font=td, fill=stil.LEISE)
        draw.text((x + _RANK_COL_W, y + DY_CELL),
                  _ellipsize(draw, row.team, td, TEAM_COL_W - CELL_PAD), font=td, fill=stil.TINTE)
        cx = x + _RANK_COL_W + TEAM_COL_W
        values = [str(row.played), str(row.wins), str(row.losses), str(row.points),
                  f"{row.games_for}:{row.games_against}", f"{row.diff:+d}"]
        for (_, w), value in zip(_NUM_COLS, values):
            draw.text((cx + w - CELL_PAD - _text_w(draw, value, td), y + DY_CELL),
                      value, font=td, fill=stil.TINTE)
            cx += w
        draw.line([(x, y + TABLE_ROW_H), (x + INNER_W, y + TABLE_ROW_H)], fill=stil.LINIE, width=LINE_W)
        y += TABLE_ROW_H
    return y + SECTION_GAP


def _draw_matches(draw, group, x, y):
    draw.text((x, y + DY_TITLE), "Spiele", font=_load_font(*_F_SEC), fill=stil.TINTE)
    y += SUBTITLE_H
    rf = _load_font(*_F_ROUND)
    mf = _load_font(*_F_MATCH)
    sf = _load_font(*_F_SCORE)
    for label, matches in _rounds(group.matches):
        draw.rectangle([x, y, x + INNER_W, y + ROUND_LABEL_H], fill=stil.AKZENT_HELL)
        draw.text((x + CELL_PAD, y + DY_CELL), label, font=rf, fill=stil.AKZENT_DUNKEL)
        y += ROUND_LABEL_H
        for m in matches:
            draw.text((x + CELL_PAD, y + DY_ROW), m.when or "Termin offen", font=mf,
                      fill=stil.TINTE if m.when else stil.LEISE)
            if m.score:
                draw.text((x + INNER_W - CELL_PAD - _text_w(draw, m.score, sf), y + DY_ROW),
                          m.score, font=sf, fill=stil.TINTE)
            lines = _pair_lines(m)
            for i, line in enumerate(lines):
                draw.text((x + TIME_COL_W, y + DY_ROW),
                          _ellipsize(draw, line, mf, PAIR_COL_W - CELL_PAD), font=mf, fill=stil.TINTE)
                y += MATCH_ROW_H if i == len(lines) - 1 else MATCH_WRAP_H
            draw.line([(x, y), (x + INNER_W, y)], fill=stil.LINIE, width=LINE_W)
    return y


def _draw_block(draw, group, x, y):
    """Zeichnet einen Gruppenblock ab (x, y) und gibt die neue y-Position zurück."""
    draw.text((x, y + DY_ROW), group.name, font=_load_font(*_F_GROUP), fill=stil.TINTE)
    draw.line([(x, y + GROUP_TITLE_H - DY_ROW), (x + INNER_W, y + GROUP_TITLE_H - DY_ROW)],
              fill=stil.AKZENT, width=RULE_W)
    y += GROUP_TITLE_H

    if not group.rows and not group.matches:
        draw.text((x, y + DY_TITLE), "Noch keine Teams zugeordnet.",
                  font=_load_font(*_F_MATCH), fill=stil.LEISE)
        return y + MATCH_ROW_H

    if group.rows:
        y = _draw_table(draw, group, x, y)
    if group.matches:
        y = _draw_matches(draw, group, x, y)
    return y


def render_division_image(data: DivisionExport, cols=None) -> bytes:
    groups = data.groups or [GroupBlock(name=data.abschnitt)]
    heights = [_measure_block(g) for g in groups]
    buckets, totals = _choose_columns(heights, cols)
    n_cols = len(buckets)

    width = MARGIN * 2 + n_cols * COL_WIDTH + (n_cols - 1) * COL_GAP
    height = HEADER_H + BLOCK_GAP // 2 + max(totals) + FOOTER_H

    img = Image.new("RGB", (width, height), stil.WEISS)
    draw = ImageDraw.Draw(img)

    img.paste(stil.band_bild(width, HEADER_H), (0, 0))
    draw.rectangle([0, HEADER_H - _s(6), width, HEADER_H], fill=_rgb(data.division_color))
    stamp = data.generated_at or datetime.now()
    sf = _load_font(*_F_SUB)
    platz = width - 2 * MARGIN
    for y, inhalt, schrift in (
            (_s(14), data.tournament_name, sf),
            (_s(33), data.division_name, _load_font(*_F_TITLE)),
            (_s(79), f"{data.abschnitt} · Stand {stamp:%d.%m.%Y, %H:%M}", sf)):
        draw.text((MARGIN, y), _ellipsize(draw, inhalt, schrift, platz), font=schrift, fill=stil.WEISS)

    for c, indexes in enumerate(buckets):
        x = MARGIN + c * (COL_WIDTH + COL_GAP) + PAD
        y = HEADER_H + BLOCK_GAP // 2
        for idx in indexes:
            y = _draw_block(draw, groups[idx], x, y) + BLOCK_GAP

    ff = _load_font(*_F_FOOT)
    draw.line([(MARGIN, height - FOOTER_H), (width - MARGIN, height - FOOTER_H)],
              fill=stil.LINIE, width=LINE_W)
    draw.text((MARGIN, height - FOOTER_H + _s(12)), data.tournament_name, font=ff, fill=stil.LEISE)

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# --- WhatsApp-Text -----------------------------------------------------

def _shorten(text, width):
    if len(text) <= width:
        return text
    return text[:max(1, width - 1)] + "…"


def _standings_table(rows):
    head = ["#", "Team", "Sp", "Pkt", "Diff"]
    cells = [[str(r.rank), r.team, str(r.played), str(r.points), f"{r.diff:+d}"] for r in rows]
    w_rank = max(len(head[0]), *(len(c[0]) for c in cells))
    w_sp = max(len(head[2]), *(len(c[2]) for c in cells))
    w_pkt = max(len(head[3]), *(len(c[3]) for c in cells))
    w_diff = max(len(head[4]), *(len(c[4]) for c in cells))
    budget = MAX_TEXT_WIDTH - w_rank - w_sp - w_pkt - w_diff - 4
    w_team = min(budget, max(len(head[1]), *(len(c[1]) for c in cells)))

    def line(rank, team, sp, pkt, diff):
        return (f"{rank:<{w_rank}} {_shorten(team, w_team):<{w_team}} "
                f"{sp:>{w_sp}} {pkt:>{w_pkt}} {diff:>{w_diff}}").rstrip()

    return [line(*head)] + [line(*c) for c in cells]


def _match_lines(matches):
    out = []
    for label, group in _rounds(matches):
        if out:
            out.append("")
        out.append(_shorten(label, MAX_TEXT_WIDTH))
        for m in group:
            out.append(m.when or "Termin offen")
            pair = f"  {m.team1} – {m.team2}"
            if len(pair) <= MAX_TEXT_WIDTH:
                out.append(pair)
            else:
                # Lange 3er-Teamnamen lieber umbrechen als abschneiden.
                out.append(_shorten(f"  {m.team1}", MAX_TEXT_WIDTH))
                out.append(_shorten(f"  – {m.team2}", MAX_TEXT_WIDTH))
            if m.score:
                out.append(_shorten(f"  {m.score}", MAX_TEXT_WIDTH))
    return out


def render_division_text(data: DivisionExport) -> str:
    stamp = data.generated_at or datetime.now()
    parts = [
        f"*{data.tournament_name}*",
        f"*{data.division_name} — {data.abschnitt}*",
        f"Stand: {stamp.strftime('%d.%m.%Y, %H:%M')}",
    ]
    if not data.groups:
        if data.abschnitt == "Gruppenphase":
            parts += ["", "Noch keine Gruppen eingeteilt."]
        else:
            parts += ["", f"Noch nichts zu zeigen ({data.abschnitt})."]
        return "\n".join(parts) + "\n"

    for group in data.groups:
        if not group.rows and not group.matches:
            parts += ["", f"*{group.name}*", "Noch keine Teams zugeordnet."]
            continue
        if group.rows:
            parts += ["", f"*{group.name} · Tabelle*", "```"]
            parts += _standings_table(group.rows)
            parts.append("```")
        if group.matches:
            parts += ["", f"*{group.name} · Spiele*", "```"]
            parts += _match_lines(group.matches)
            parts.append("```")

    return "\n".join(parts) + "\n"
