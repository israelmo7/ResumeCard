#!/usr/bin/env python3
"""ResumeCard ATtiny2313A pin-remap adapter — single source of truth.

All geometry, pad sizes, and the MCU↔board pin map live in this file.
Run it to regenerate gerbers, drill, KiCad sources, preview SVG, pinout
compare SVG, and pin_map.csv (export only).

    python3 adapter/scripts/generate_adapter.py
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROD = ROOT / "production"

# ---------------------------------------------------------------------------
# DIP-20 geometry (mm)
# Pin 1 at local (0, 0); left column down pins 1–10; right column up 11–20.
# ---------------------------------------------------------------------------
PITCH = 2.54          # pin pitch along each row
ROW = 7.62            # row spacing (0.3") — both board and MCU must use this
PAD_DIA = 1.6         # copper pad diameter
PAD_R = PAD_DIA / 2.0
DRILL_DIA = 0.8       # plated hole
MASK_DIA = 1.7        # soldermask opening
TRACE_W = 0.35
SILK_W = 0.15
EDGE_W = 0.10
BOARD_THICKNESS = 1.6
EDGE_MARGIN = 2.0

# Nested / interleaved placement (compact adapter style):
# columns = board-L, MCU-L, board-R, MCU-R at ROW/2 = 3.81 mm gaps.
# Both footprints keep true 7.62 mm row pitch — only the outer columns move.
BOARD_ORIGIN = (5.0, 5.0)  # J1 / board side, pin 1
MCU_ORIGIN = (BOARD_ORIGIN[0] + ROW / 2.0, BOARD_ORIGIN[1])  # U1 / MCU, pin 1

FOOTPRINT = "Package_DIP:DIP-20_W7.62mm"

# ---------------------------------------------------------------------------
# Pin remap — ATtiny2313A datasheet pin → ResumeCard U1 pad (2-pin shift)
# (signal, mcu_pin, board_u1_pad, mcu_pin_name, board_net)
# ---------------------------------------------------------------------------
PIN_MAP: list[tuple[str, int, int, str, str]] = [
    ("RESET", 1, 19, "PA2/~RESET", "~RST"),
    ("RXD", 2, 20, "PD0/RXD", "RXD"),
    ("TXD", 3, 1, "PD1/TXD", "TXD"),
    ("BTN", 4, 2, "PA1/XTAL2", "BTN"),
    ("DIN", 5, 3, "PA0/XTAL1", "DIN"),
    ("R1", 6, 4, "PD2", "R1"),
    ("R2", 7, 5, "PD3", "R2"),
    ("R3", 8, 6, "PD4", "R3"),
    ("R4", 9, 7, "PD5", "R4"),
    ("GND", 10, 8, "GND", "GND"),
    ("R5", 11, 9, "PD6", "R5"),
    ("C5", 12, 10, "PB0", "C5"),
    ("C4", 13, 11, "PB1", "C4"),
    ("C3", 14, 12, "PB2", "C3"),
    ("C2", 15, 13, "PB3", "C2"),
    ("C1", 16, 14, "PB4", "C1"),
    ("MOSI", 17, 15, "PB5/MOSI", "MOSI"),
    ("MISO", 18, 16, "PB6/MISO", "MISO"),
    ("SCK", 19, 17, "PB7/SCK", "SCK"),
    ("VCC", 20, 18, "VCC", "PWR"),
]


def rows() -> list[dict[str, str | int]]:
    return [
        {
            "signal": signal,
            "mcu_pin_attiny2313a": mcu,
            "board_u1_pad": board,
            "mcu_pin_name": mcu_name,
            "board_net": board_net,
        }
        for signal, mcu, board, mcu_name, board_net in PIN_MAP
    ]


def dip_local(pin: int) -> tuple[float, float]:
    if not 1 <= pin <= 20:
        raise ValueError(pin)
    if pin <= 10:
        return (0.0, (pin - 1) * PITCH)
    return (ROW, (20 - pin) * PITCH)


def board_outline() -> tuple[float, float, float, float]:
    xs, ys = [], []
    for origin in (BOARD_ORIGIN, MCU_ORIGIN):
        for pin in range(1, 21):
            lx, ly = dip_local(pin)
            xs.append(origin[0] + lx)
            ys.append(origin[1] + ly)
    return (
        min(xs) - EDGE_MARGIN - 1.0,
        min(ys) - EDGE_MARGIN - 1.0,
        max(xs) + EDGE_MARGIN + 1.0,
        max(ys) + EDGE_MARGIN + 1.0,
    )


# --- Gerber helpers (mm, absolute, 4.6) ---

def fmt(x: float) -> str:
    return f"{x * 1_000_000:0.0f}"


def gerber_header(name: str) -> list[str]:
    return [
        "%TF.GenerationSoftware,ResumeCard,adapter-generator,1.0*%",
        f"%TF.FileFunction,{name}*%",
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%LPD*%",
        "G01*",
        f"%ADD10C,{PAD_DIA:.6f}*%",
        f"%ADD11C,{TRACE_W:.6f}*%",
        f"%ADD12C,{SILK_W:.6f}*%",
    ]


def flash_pad(x: float, y: float) -> str:
    return f"D10*{fmt(x)}X{fmt(y)}D03*"


def draw_line(x1: float, y1: float, x2: float, y2: float, aper: str = "D11") -> list[str]:
    return [
        f"{aper}*",
        f"X{fmt(x1)}Y{fmt(y1)}D02*",
        f"X{fmt(x2)}Y{fmt(y2)}D01*",
    ]


def route_points(board_pin: int, mcu_pin: int) -> list[tuple[float, float]]:
    """Short jog between nested DIP pads (columns are only ROW/2 apart)."""
    bx = BOARD_ORIGIN[0] + dip_local(board_pin)[0]
    by = BOARD_ORIGIN[1] + dip_local(board_pin)[1]
    mx = MCU_ORIGIN[0] + dip_local(mcu_pin)[0]
    my = MCU_ORIGIN[1] + dip_local(mcu_pin)[1]
    if abs(by - my) < 0.01:
        return [(bx, by), (mx, my)]
    stagger = ((mcu_pin - 1) % 10) * 0.12
    mid_x = (bx + mx) / 2.0 + (stagger if mcu_pin % 2 else -stagger)
    return [(bx, by), (mid_x, by), (mid_x, my), (mx, my)]


def write_copper(path: Path, pin_rows: list[dict], layer_name: str, use_front_routes: bool) -> None:
    lines = gerber_header(layer_name)
    for origin in (BOARD_ORIGIN, MCU_ORIGIN):
        for pin in range(1, 21):
            lx, ly = dip_local(pin)
            lines.append(flash_pad(origin[0] + lx, origin[1] + ly))
    for row in pin_rows:
        mcu = int(row["mcu_pin_attiny2313a"])
        board = int(row["board_u1_pad"])
        front = mcu % 2 == 1
        if front != use_front_routes:
            continue
        pts = route_points(board, mcu)
        for a, b in zip(pts, pts[1:]):
            lines.extend(draw_line(a[0], a[1], b[0], b[1], "D11"))
    lines.append("M02*")
    path.write_text("\n".join(lines) + "\n")


def write_mask(path: Path, layer_name: str) -> None:
    lines = gerber_header(layer_name)
    lines[6] = f"%ADD10C,{MASK_DIA:.6f}*%"
    for origin in (BOARD_ORIGIN, MCU_ORIGIN):
        for pin in range(1, 21):
            lx, ly = dip_local(pin)
            lines.append(flash_pad(origin[0] + lx, origin[1] + ly))
    lines.append("M02*")
    path.write_text("\n".join(lines) + "\n")


def write_silk(path: Path) -> None:
    lines = gerber_header("Legend,Top")
    xmin, ymin, xmax, ymax = board_outline()
    bx, by = BOARD_ORIGIN
    mx, my = MCU_ORIGIN
    lines.extend(draw_line(bx - 1.2, by - 1.2, bx + 1.2, by - 1.2, "D12"))
    lines.extend(draw_line(mx - 1.2, my - 1.2, mx + 1.2, my - 1.2, "D12"))
    left = bx - 1.5
    right = mx + ROW + 1.5
    top = by - 2.0
    bot = by + 9 * PITCH + 2.0
    lines.extend(draw_line(left, top, right, top, "D12"))
    lines.extend(draw_line(right, top, right, bot, "D12"))
    lines.extend(draw_line(right, bot, left, bot, "D12"))
    lines.extend(draw_line(left, bot, left, top, "D12"))
    lines.extend(draw_line(xmin, ymin, xmax, ymin, "D12"))
    lines.extend(draw_line(xmax, ymin, xmax, ymax, "D12"))
    lines.extend(draw_line(xmax, ymax, xmin, ymax, "D12"))
    lines.extend(draw_line(xmin, ymax, xmin, ymin, "D12"))
    lines.append("M02*")
    path.write_text("\n".join(lines) + "\n")


def write_edge(path: Path) -> None:
    xmin, ymin, xmax, ymax = board_outline()
    lines = [
        "%TF.GenerationSoftware,ResumeCard,adapter-generator,1.0*%",
        "%TF.FileFunction,Profile,NP*%",
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%LPD*%",
        "G01*",
        f"%ADD13C,{EDGE_W:.6f}*%",
        "D13*",
        f"X{fmt(xmin)}Y{fmt(ymin)}D02*",
        f"X{fmt(xmax)}Y{fmt(ymin)}D01*",
        f"X{fmt(xmax)}Y{fmt(ymax)}D01*",
        f"X{fmt(xmin)}Y{fmt(ymax)}D01*",
        f"X{fmt(xmin)}Y{fmt(ymin)}D01*",
        "M02*",
    ]
    path.write_text("\n".join(lines) + "\n")


def write_drill(path: Path) -> None:
    lines = [
        "M48",
        "; DRILL file {ResumeCard MCU adapter}",
        "; FORMAT={-:-/ absolute / metric / decimal}",
        "FMAT,2",
        "METRIC",
        f"T1C{DRILL_DIA:.3f}",
        "%",
        "G90",
        "G05",
        "T1",
    ]
    for origin in (BOARD_ORIGIN, MCU_ORIGIN):
        for pin in range(1, 21):
            lx, ly = dip_local(pin)
            x = origin[0] + lx
            y = origin[1] + ly
            lines.append(f"X{x:.3f}Y{y:.3f}")
    lines.append("M30")
    path.write_text("\n".join(lines) + "\n")


def write_svg(path: Path, pin_rows: list[dict]) -> None:
    xmin, ymin, xmax, ymax = board_outline()
    w, h = xmax - xmin, ymax - ymin
    scale = 8.0

    def tx(x: float, y: float) -> tuple[float, float]:
        return ((x - xmin) * scale, (y - ymin) * scale)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * scale:.0f}" height="{h * scale:.0f}" '
        f'viewBox="0 0 {w * scale:.1f} {h * scale:.1f}">',
        "<style>text{font-family:monospace;font-size:9px;fill:#222} .pad{stroke:#333;stroke-width:0.5}"
        ".trace{fill:none;stroke:#d35400;stroke-width:1.2;opacity:0.85}"
        ".traceb{fill:none;stroke:#2980b9;stroke-width:1.2;opacity:0.85}"
        ".edge{fill:#e8f5e9;stroke:#1b5e20;stroke-width:1.5}</style>",
    ]
    x0, y0 = tx(xmin, ymin)
    x1, y1 = tx(xmax, ymax)
    parts.append(f'<rect class="edge" x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="2"/>')

    for row in pin_rows:
        mcu = int(row["mcu_pin_attiny2313a"])
        board = int(row["board_u1_pad"])
        pts = route_points(board, mcu)
        d = "M " + " L ".join(f"{tx(x, y)[0]:.1f} {tx(x, y)[1]:.1f}" for x, y in pts)
        cls = "trace" if mcu % 2 else "traceb"
        parts.append(f'<path class="{cls}" d="{d}"/>')

    for origin, color in ((BOARD_ORIGIN, "#c9a227"), (MCU_ORIGIN, "#5dade2")):
        for pin in range(1, 21):
            lx, ly = dip_local(pin)
            cx, cy = tx(origin[0] + lx, origin[1] + ly)
            parts.append(
                f'<circle class="pad" cx="{cx:.1f}" cy="{cy:.1f}" r="{PAD_R * scale:.1f}" '
                f'style="fill:{color}"/>'
            )
            parts.append(f'<text x="{cx + 5:.1f}" y="{cy + 3:.1f}">{pin}</text>')
    ox, oy = tx((BOARD_ORIGIN[0] + MCU_ORIGIN[0] + ROW) / 2, BOARD_ORIGIN[1] - 3.2)
    parts.append(
        f'<text x="{ox:.1f}" y="{oy:.1f}" text-anchor="middle">'
        "BOARD (gold) nested with MCU (blue)</text>"
    )
    parts.append(
        f'<text x="{(x0 + x1) / 2:.1f}" y="{y1 - 4:.1f}" text-anchor="middle">'
        "ResumeCard MCU adapter — nested DIP-20 · orange F.Cu / blue B.Cu</text>"
    )
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n")


def write_kicad_pcb(path: Path, pin_rows: list[dict]) -> None:
    xmin, ymin, xmax, ymax = board_outline()
    nets = [f'\t(net {i} "{row["signal"]}")' for i, row in enumerate(pin_rows, start=1)]
    signal_to_net = {row["signal"]: i for i, row in enumerate(pin_rows, start=1)}
    mcu_pin_net = {int(r["mcu_pin_attiny2313a"]): signal_to_net[r["signal"]] for r in pin_rows}
    board_pin_net = {int(r["board_u1_pad"]): signal_to_net[r["signal"]] for r in pin_rows}

    def uuid_for(ref: str) -> str:
        return {
            "J1": "aaaaaaaa-bbbb-cccc-ddd1-000000000001",
            "U1": "aaaaaaaa-bbbb-cccc-ddd1-000000000002",
        }[ref]

    def fp_clean(ref: str, value: str, origin: tuple[float, float], which: str) -> str:
        pads = []
        for pin in range(1, 21):
            lx, ly = dip_local(pin)
            if which == "mcu":
                net_i = mcu_pin_net[pin]
                sig = next(r["signal"] for r in pin_rows if int(r["mcu_pin_attiny2313a"]) == pin)
            else:
                net_i = board_pin_net[pin]
                sig = next(r["signal"] for r in pin_rows if int(r["board_u1_pad"]) == pin)
            shape = "roundrect" if pin == 1 else "circle"
            extra = "\n\t\t\t(roundrect_rratio 0.25)" if pin == 1 else ""
            pads.append(
                f"""\t\t(pad "{pin}" thru_hole {shape}
\t\t\t(at {lx} {ly})
\t\t\t(size {PAD_DIA} {PAD_DIA})
\t\t\t(drill {DRILL_DIA})
\t\t\t(layers "*.Cu" "*.Mask")
\t\t\t(net {net_i} "{sig}"){extra}
\t\t)"""
            )
        body = "\n".join(pads)
        return f"""\t(footprint "{FOOTPRINT}"
\t\t(layer "F.Cu")
\t\t(uuid {uuid_for(ref)})
\t\t(at {origin[0]} {origin[1]})
\t\t(property "Reference" "{ref}"
\t\t\t(at {ROW / 2} -2.5 0)
\t\t\t(layer "F.SilkS")
\t\t\t(effects (font (size 1 1) (thickness 0.15)))
\t\t)
\t\t(property "Value" "{value}"
\t\t\t(at {ROW / 2} 26 0)
\t\t\t(layer "F.Fab")
\t\t\t(effects (font (size 1 1) (thickness 0.15)))
\t\t)
\t\t(attr through_hole)
{body}
\t)"""

    tracks = []
    for row in pin_rows:
        mcu = int(row["mcu_pin_attiny2313a"])
        board = int(row["board_u1_pad"])
        net_i = signal_to_net[row["signal"]]
        layer = "F.Cu" if mcu % 2 else "B.Cu"
        pts = route_points(board, mcu)
        for a, b in zip(pts, pts[1:]):
            tracks.append(
                f"""\t(segment
\t\t(start {a[0]:.3f} {a[1]:.3f})
\t\t(end {b[0]:.3f} {b[1]:.3f})
\t\t(width {TRACE_W})
\t\t(layer "{layer}")
\t\t(net {net_i})
\t)"""
            )

    content = f"""(kicad_pcb
\t(version 20240108)
\t(generator "ResumeCard adapter generator")
\t(generator_version "1.0")
\t(general
\t\t(thickness {BOARD_THICKNESS})
\t\t(legacy_teardrops no)
\t)
\t(paper "A4")
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(31 "B.Cu" signal)
\t\t(32 "B.Adhes" user "B.Adhesive")
\t\t(33 "F.Adhes" user "F.Adhesive")
\t\t(34 "B.Paste" user)
\t\t(35 "F.Paste" user)
\t\t(36 "B.SilkS" user "B.Silkscreen")
\t\t(37 "F.SilkS" user "F.Silkscreen")
\t\t(38 "B.Mask" user)
\t\t(39 "F.Mask" user)
\t\t(44 "Edge.Cuts" user)
\t\t(45 "Margin" user)
\t\t(46 "B.CrtYd" user "B.Courtyard")
\t\t(47 "F.CrtYd" user "F.Courtyard")
\t\t(48 "B.Fab" user "B.Fabrication")
\t\t(49 "F.Fab" user "F.Fabrication")
\t)
\t(setup
\t\t(pad_to_mask_clearance 0.051)
\t\t(allow_soldermask_bridges_in_footprints no)
\t\t(pcbplotparams
\t\t\t(layerselection 0x00010fc_ffffffff)
\t\t\t(plot_on_all_layers_selection 0x0000000_00000000)
\t\t\t(disableapertmacros no)
\t\t\t(usegerberextensions no)
\t\t\t(usegerberattributes yes)
\t\t\t(usegerberadvancedattributes yes)
\t\t\t(creategerberjobfile yes)
\t\t\t(dashed_line_dash_ratio 12.000000)
\t\t\t(dashed_line_gap_ratio 3.000000)
\t\t\t(svgprecision 4)
\t\t\t(plotframeref no)
\t\t\t(mode 1)
\t\t\t(useauxorigin no)
\t\t\t(hpglpennumber 1)
\t\t\t(hpglpenspeed 20)
\t\t\t(hpglpendiameter 15.000000)
\t\t\t(pdf_front_fp_property_popups yes)
\t\t\t(pdf_back_fp_property_popups yes)
\t\t\t(dxfpolygonmode yes)
\t\t\t(dxfimperialunits yes)
\t\t\t(dxfusepcbnewfont yes)
\t\t\t(psnegative no)
\t\t\t(psa4output no)
\t\t\t(plotreference yes)
\t\t\t(plotvalue yes)
\t\t\t(plotfptext yes)
\t\t\t(plotinvisibletext no)
\t\t\t(sketchpadonline no)
\t\t\t(subtractmaskfromsilk no)
\t\t\t(outputformat 1)
\t\t\t(mirror no)
\t\t\t(drillshape 1)
\t\t\t(scaleselection 1)
\t\t\t(outputdirectory "production/")
\t\t)
\t)
\t(net 0 "")
{chr(10).join(nets)}
{fp_clean("J1", "TO_ResumeCard_U1", BOARD_ORIGIN, "board")}
{fp_clean("U1", "ATtiny2313A", MCU_ORIGIN, "mcu")}
{chr(10).join(tracks)}
\t(gr_rect
\t\t(start {xmin:.3f} {ymin:.3f})
\t\t(end {xmax:.3f} {ymax:.3f})
\t\t(stroke (width 0.1) (type solid))
\t\t(fill none)
\t\t(layer "Edge.Cuts")
\t)
\t(gr_text "BOARD+MCU nested DIP-20"
\t\t(at {(BOARD_ORIGIN[0] + MCU_ORIGIN[0] + ROW) / 2:.3f} {BOARD_ORIGIN[1] - 3.5:.3f})
\t\t(layer "F.SilkS")
\t\t(effects (font (size 1.0 1.0) (thickness 0.15)))
\t)
\t(gr_text "J1=board  U1=2313A"
\t\t(at {(BOARD_ORIGIN[0] + MCU_ORIGIN[0] + ROW) / 2:.3f} {BOARD_ORIGIN[1] + 9 * PITCH + 3.5:.3f})
\t\t(layer "F.SilkS")
\t\t(effects (font (size 0.9 0.9) (thickness 0.12)))
\t)
)
"""
    path.write_text(content)


def write_kicad_sch(path: Path, pin_rows: list[dict]) -> None:
    texts = [
        "ResumeCard MCU Adapter",
        "J1 = board U1 pin order (shifted)",
        "U1 = ATtiny2313A datasheet pin order",
        "Pin map: adapter/scripts/generate_adapter.py (PIN_MAP)",
    ]
    y = 25.4
    elems = []
    for t in texts:
        elems.append(
            f"""\t\t(text "{t}"
\t\t\t(exclude_from_sim no)
\t\t\t(at 25.4 {y} 0)
\t\t\t(effects (font (size 1.27 1.27)) (justify left bottom))
\t\t)"""
        )
        y += 5.08

    y = 55.0
    for row in pin_rows:
        line = (
            f'{row["signal"]}: MCU pin {row["mcu_pin_attiny2313a"]} '
            f'({row["mcu_pin_name"]}) <-> Board pad {row["board_u1_pad"]} ({row["board_net"]})'
        )
        elems.append(
            f"""\t\t(text "{line}"
\t\t\t(exclude_from_sim no)
\t\t\t(at 25.4 {y} 0)
\t\t\t(effects (font (size 1.0 1.0)) (justify left bottom))
\t\t)"""
        )
        y += 3.5

    content = f"""(kicad_sch
\t(version 20231120)
\t(generator "ResumeCard adapter generator")
\t(generator_version "1.0")
\t(uuid aaaaaaaa-bbbb-cccc-ddd0-000000000010)
\t(paper "A4")
\t(title_block
\t\t(title "ResumeCard MCU Pinout Adapter")
\t\t(date "2026-11-17")
\t\t(rev "1")
\t\t(company "ResumeCard")
\t)
\t(lib_symbols)
\t(sheet_instances
\t\t(path "/"
\t\t\t(page "1")
\t\t)
\t)
{chr(10).join(elems)}
)
"""
    path.write_text(content)


def write_kicad_pro(path: Path) -> None:
    path.write_text(
        """{
  "board": {
    "design_settings": {
      "defaults": {},
      "diff_pair_dimensions": [],
      "drc_exclusions": [],
      "rules": {},
      "track_widths": [0.0, 0.35],
      "via_dimensions": []
    }
  },
  "meta": {
    "filename": "ResumeCard_MCU_Adapter.kicad_pro",
    "version": 1
  },
  "project": {
    "files": []
  },
  "sheets": [
    ["ResumeCard_MCU_Adapter.kicad_sch", "Root"]
  ],
  "text_variables": {}
}
"""
    )


def write_pin_map_csv(path: Path) -> None:
    """Export-only table (edit PIN_MAP in this .py file, not the CSV)."""
    lines = ["signal,mcu_pin_attiny2313a,board_u1_pad,mcu_pin_name,board_net"]
    for signal, mcu, board, mcu_name, board_net in PIN_MAP:
        lines.append(f"{signal},{mcu},{board},{mcu_name},{board_net}")
    path.write_text("\n".join(lines) + "\n")


def short_label(name: str) -> str:
    name = name.replace("PA2/~RESET", "RESET").replace("~RESET", "RESET")
    if "/" in name:
        parts = name.split("/")
        for p in parts:
            if p in {"RESET", "RXD", "TXD", "MOSI", "MISO", "SCK", "GND", "VCC"}:
                return p
        return parts[0]
    return name


def write_pinout_compare(path: Path) -> None:
    """Side-by-side wrong-board vs correct-2313A DIP pinout SVG."""
    pitch, row, pad_w, pad_h, body_w = 28, 90, 52, 20, 70
    left_x, right_x, top_y = 80, 420, 110

    def dip_xy(pin: int, origin_x: float) -> tuple[float, float]:
        if pin <= 10:
            return origin_x, top_y + (pin - 1) * pitch
        return origin_x + body_w + row, top_y + (20 - pin) * pitch

    board_by_pad = {board: (signal, mcu_name) for signal, _m, board, mcu_name, _n in PIN_MAP}
    mcu_by_pin = {mcu: (signal, mcu_name) for signal, mcu, _b, mcu_name, _n in PIN_MAP}

    # Wrong seating: datasheet pin N lands on board pad N (but nets expect shifted pads)
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="720" height="720" viewBox="0 0 720 720">',
        "<style>text{font-family:monospace;fill:#222}.title{font-size:18px;font-weight:700}"
        ".sub{font-size:12px}.pin{font-size:10px}.pad{stroke:#333;stroke-width:1}</style>",
        '<text class="title" x="360" y="36" text-anchor="middle">ResumeCard U1 vs ATtiny2313A</text>',
        '<text class="sub" x="200" y="70" text-anchor="middle">Wrong: 2313A seated as board pad #</text>',
        '<text class="sub" x="540" y="70" text-anchor="middle">Correct: datasheet pinout (adapter MCU side)</text>',
    ]

    def draw_dip(origin_x: float, labels: dict[int, str], fill: str) -> None:
        # body
        x0 = origin_x + pad_w / 2
        parts.append(
            f'<rect x="{x0:.1f}" y="{top_y - 10:.1f}" width="{body_w}" height="{9 * pitch + 20}" '
            f'rx="4" fill="#f5f5f5" stroke="#333"/>'
        )
        # notch
        parts.append(
            f'<path d="M {x0 + body_w / 2 - 10:.1f} {top_y - 10:.1f} '
            f"A 10 10 0 0 0 {x0 + body_w / 2 + 10:.1f} {top_y - 10:.1f}\" "
            f'fill="#ddd" stroke="#333"/>'
        )
        for pin in range(1, 21):
            cx, cy = dip_xy(pin, origin_x)
            parts.append(
                f'<rect class="pad" x="{cx - pad_w / 2:.1f}" y="{cy - pad_h / 2:.1f}" '
                f'width="{pad_w}" height="{pad_h}" rx="3" fill="{fill}"/>'
            )
            label = labels.get(pin, str(pin))
            parts.append(
                f'<text class="pin" x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle">{pin} {label}</text>'
            )

    wrong_labels = {
        pad: short_label(mcu_by_pin[pad][1]) if pad in mcu_by_pin else "?"
        for pad in range(1, 21)
    }
    # Left diagram: what you get if you treat board pad numbers as datasheet pins
    # Show board net names on pad numbers
    board_labels = {
        pad: short_label(board_by_pad[pad][0]) if pad in board_by_pad else "?"
        for pad in range(1, 21)
    }
    correct_labels = {
        pin: short_label(mcu_by_pin[pin][1]) for pin in range(1, 21)
    }

    draw_dip(left_x, board_labels, "#f5c6cb")
    draw_dip(right_x, correct_labels, "#c3e6cb")
    parts.append(
        '<text class="sub" x="360" y="700" text-anchor="middle">'
        "Adapter remaps datasheet pins (right) onto board pad order (left)</text>"
    )
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n")


def main() -> None:
    pin_rows = rows()
    assert len(pin_rows) == 20
    assert len({r["mcu_pin_attiny2313a"] for r in pin_rows}) == 20
    assert len({r["board_u1_pad"] for r in pin_rows}) == 20

    PROD.mkdir(parents=True, exist_ok=True)

    write_copper(PROD / "ResumeCard_MCU_Adapter-F_Cu.gtl", pin_rows, "Copper,L1,Top", True)
    write_copper(PROD / "ResumeCard_MCU_Adapter-B_Cu.gbl", pin_rows, "Copper,L2,Bot", False)
    write_mask(PROD / "ResumeCard_MCU_Adapter-F_Mask.gts", "Soldermask,Top")
    write_mask(PROD / "ResumeCard_MCU_Adapter-B_Mask.gbs", "Soldermask,Bot")
    write_silk(PROD / "ResumeCard_MCU_Adapter-F_Silkscreen.gto")
    write_edge(PROD / "ResumeCard_MCU_Adapter-Edge_Cuts.gm1")
    write_drill(PROD / "ResumeCard_MCU_Adapter-PTH.drl")
    write_svg(ROOT / "preview.svg", pin_rows)
    write_pinout_compare(ROOT / "pinout_compare.svg")
    write_pin_map_csv(ROOT / "pin_map.csv")

    write_kicad_pro(ROOT / "ResumeCard_MCU_Adapter.kicad_pro")
    write_kicad_sch(ROOT / "ResumeCard_MCU_Adapter.kicad_sch", pin_rows)
    write_kicad_pcb(ROOT / "ResumeCard_MCU_Adapter.kicad_pcb", pin_rows)

    zip_path = PROD / "ResumeCard_MCU_Adapter.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(PROD.iterdir()):
            if p.suffix.lower() in {".gtl", ".gbl", ".gts", ".gbs", ".gto", ".gm1", ".drl"}:
                zf.write(p, p.name)

    xmin, ymin, xmax, ymax = board_outline()
    print(f"Wrote adapter files to {ROOT}")
    print(f"Board size: {xmax - xmin:.2f} x {ymax - ymin:.2f} mm")
    print(f"Nested columns X: {[BOARD_ORIGIN[0] + i * (ROW / 2) for i in range(4)]}")
    print(f"Fab zip: {zip_path}")


if __name__ == "__main__":
    main()
