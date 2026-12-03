"""Exportação do chip: SVG (desenho cotado), DXF R12 (máscara/CAM) e OpenSCAD/STL
(corpo do chip e molde).

O DXF é escrito à mão no formato R12 (ASCII), que todo software de máscara,
laser e CAM lê: uma camada DXF por camada do chip, polilinhas fechadas.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

from shapely.geometry import Polygon

from .base import poligonos


def _cor(chave, tema="claro"):
    from ..ui.theme import tokens
    v = tokens.palette(tema)[chave]
    if v.startswith("rgba"):
        r, g, b, a = [int(x) for x in v[v.index("(") + 1:v.index(")")].split(",")]
        return f"rgba({r},{g},{b},{a/255:.3f})"
    return v


# ══ SVG ══════════════════════════════════════════════════════════════════

def _path(poly: Polygon, ty) -> str:
    def anel(c):
        pts = list(c.coords)
        return "M" + " L".join(f"{x:.2f},{ty(y):.2f}" for x, y in pts) + " Z"
    return " ".join([anel(poly.exterior)] + [anel(i) for i in poly.interiors])


def svg(chip, tema="claro", cotas=True, margem=1500.0, largura_px=None) -> str:
    """Desenho do chip em SVG (µm como unidade do viewBox; y para cima)."""
    tot = chip.geometria_total()
    W, H = chip.largura, chip.altura
    ty = lambda y: H - y
    cor_sub, cor_lin = _cor("substrato", tema), _cor("ink", tema)
    cor_f, cor_s, cor_c = _cor("materia", tema), _cor("materia-2", tema), _cor("materia-3", tema)
    cor_acc, cor_cota = _cor("accent", tema), _cor("ink-dim", tema)
    vb = f"{-margem} {-margem} {W + 2*margem} {H + 2*margem}"
    lp = f' width="{largura_px}"' if largura_px else ""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}"{lp} font-family="Geist Mono, monospace">']
    cont = chip.contorno()
    out.append(f'<path d="{_path(cont, ty)}" fill="{cor_sub}" stroke="{cor_lin}" stroke-width="{max(W,H)/1500:.1f}"/>')
    for camada, cor, op in (("controle", cor_c, 0.35), ("fluido", cor_f, 0.9), ("sulcos", cor_s, 1.0)):
        g = tot.uniao(camada)
        for poly in poligonos(g):
            out.append(f'<path d="{_path(poly, ty)}" fill="{cor}" fill-opacity="{op}" fill-rule="evenodd" stroke="none"/>')
    for poly in poligonos(tot.uniao("furos")):
        out.append(f'<path d="{_path(poly, ty)}" fill="none" stroke="{cor_acc}" stroke-width="{max(W,H)/1200:.1f}"/>')
    if cotas:
        fs = max(W, H) / 70
        sw = max(W, H) / 3000
        for c in tot.cotas:
            (x1, y1), (x2, y2) = c.p1, c.p2
            if c.tipo == "linear":
                dx, dy = x2 - x1, y2 - y1
                L = math.hypot(dx, dy) or 1
                nx, ny = -dy / L * c.deslocamento, dx / L * c.deslocamento
                a, b = (x1 + nx, y1 + ny), (x2 + nx, y2 + ny)
                out.append(f'<line x1="{a[0]:.1f}" y1="{ty(a[1]):.1f}" x2="{b[0]:.1f}" y2="{ty(b[1]):.1f}" stroke="{cor_cota}" stroke-width="{sw:.2f}"/>')
                for (px, py), (qx, qy) in (((x1, y1), a), ((x2, y2), b)):
                    out.append(f'<line x1="{px:.1f}" y1="{ty(py):.1f}" x2="{qx:.1f}" y2="{ty(qy):.1f}" stroke="{cor_cota}" stroke-width="{sw/2:.2f}"/>')
                mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                txt = f"{c.rotulo} {c.valor:g}" if c.rotulo else f"{c.valor:g}"
                out.append(f'<text x="{mx:.1f}" y="{ty(my) - fs*0.3:.1f}" font-size="{fs:.0f}" fill="{cor_cota}" text-anchor="middle">{txt}</text>')
            else:
                sim = {"raio": "R", "diametro": "Ø", "angulo": "∠", "nota": ""}[c.tipo]
                un = "°" if c.tipo == "angulo" else ""
                out.append(f'<line x1="{x1:.1f}" y1="{ty(y1):.1f}" x2="{x2:.1f}" y2="{ty(y2):.1f}" stroke="{cor_cota}" stroke-width="{sw/2:.2f}" stroke-dasharray="{fs/3:.0f}"/>')
                out.append(f'<text x="{x2:.1f}" y="{ty(y2) - fs*0.3:.1f}" font-size="{fs:.0f}" fill="{cor_cota}">{sim}{c.valor:g}{un} {c.rotulo}</text>')
    # escala
    alvo = W / 5
    base = 10 ** math.floor(math.log10(alvo))
    barra = max(m * base for m in (1, 2, 5) if m * base <= alvo)
    out.append(f'<line x1="0" y1="{H + margem*0.5:.0f}" x2="{barra:.0f}" y2="{H + margem*0.5:.0f}" stroke="{cor_lin}" stroke-width="{max(W,H)/600:.1f}"/>')
    out.append(f'<text x="{barra*1.05:.0f}" y="{H + margem*0.62:.0f}" font-size="{max(W,H)/60:.0f}" fill="{cor_lin}">{barra/1000:g} mm</text>')
    out.append("</svg>")
    return "\n".join(out)


# ══ DXF R12 ══════════════════════════════════════════════════════════════

def dxf(chip, caminho: str | Path, escala_mm=True, compensar_retracao=False) -> Path:
    """DXF R12 com camadas CONTORNO, FLUIDO, SULCOS, CONTROLE, FUROS, EIXO.
    Unidade mm (padrão de laser/CAM). Com ``compensar_retracao``, a máscara é ampliada pela
    retração média do processo (PDMS 1–2 %, lee2008), para o chip sair na cota."""
    tot = chip.geometria_total()
    k = 1e-3 if escala_mm else 1.0
    if compensar_retracao:
        a, b = chip.proc().retracao
        k *= 1 / (1 - (a + b) / 2)
    L = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4" if escala_mm else "13", "0", "ENDSEC",
         "0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", "6"]
    cores = {"CONTORNO": 7, "FLUIDO": 5, "SULCOS": 4, "CONTROLE": 3, "FUROS": 1, "EIXO": 8}
    for n, c in cores.items():
        L += ["0", "LAYER", "2", n, "70", "0", "62", str(c), "6", "CONTINUOUS"]
    L += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]

    def poli(coords, camada, fechada=True):
        nonlocal L
        L += ["0", "POLYLINE", "8", camada, "66", "1", "70", "1" if fechada else "0"]
        for x, y in coords:
            L += ["0", "VERTEX", "8", camada, "10", f"{x*k:.6f}", "20", f"{y*k:.6f}"]
        L += ["0", "SEQEND"]

    poli(list(chip.contorno().exterior.coords)[:-1], "CONTORNO")
    for camada, nome in (("fluido", "FLUIDO"), ("sulcos", "SULCOS"), ("controle", "CONTROLE"), ("furos", "FUROS")):
        for p in poligonos(tot.uniao(camada)):
            poli(list(p.exterior.coords)[:-1], nome)
            for i in p.interiors:
                poli(list(i.coords)[:-1], nome)
    for ls in tot.caminho_central:
        poli(list(ls.coords), "EIXO", False)
    L += ["0", "ENDSEC", "0", "EOF"]
    caminho = Path(caminho)
    caminho.write_text("\n".join(L) + "\n")
    return caminho


# ══ OpenSCAD / STL ═══════════════════════════════════════════════════════

def _scad_poly(p: Polygon) -> str:
    pts, paths, i = [], [], 0
    for anel in [p.exterior, *p.interiors]:
        cs = list(anel.coords)[:-1]
        pts += cs
        paths.append(list(range(i, i + len(cs))))
        i += len(cs)
    sp = ",".join(f"[{x*1e-3:.5f},{y*1e-3:.5f}]" for x, y in pts)
    return f"polygon(points=[{sp}], paths={paths});"


def scad(chip, modo="chip") -> str:
    """Modelo OpenSCAD em mm. modo = 'chip' (corpo com canais escavados, face de baixo)
    ou 'molde' (positivo para fundir PDMS: base + relevo dos canais + parede de contenção)."""
    tot = chip.geometria_total()
    T = chip.espessura * 1e-3
    hf = chip.h_camadas.get("fluido", 50) * 1e-3
    hs = chip.h_camadas.get("sulcos", 20) * 1e-3
    fl = [_scad_poly(p) for p in poligonos(tot.uniao("fluido"))]
    su = [_scad_poly(p) for p in poligonos(tot.uniao("sulcos"))]
    fu = [_scad_poly(p) for p in poligonos(tot.uniao("furos"))]
    cont = _scad_poly(chip.contorno())
    if modo == "molde":
        base, parede = 3.0, 2.0
        return (f"// Molde para PDMS — {chip.nome}\n$fn=48;\nunion(){{\n"
                f" difference(){{ translate([0,0,0]) linear_extrude({base + T}) offset(delta={parede}) {cont}\n"
                f"   translate([0,0,{base}]) linear_extrude({T + 1}) {cont} }}\n"
                f" translate([0,0,{base - 0.001}]) linear_extrude({hf + 0.001}) union(){{ {' '.join(fl)} }}\n"
                + (f" translate([0,0,{base + hf - 0.001}]) linear_extrude({hs + 0.001}) union(){{ {' '.join(su)} }}\n" if su else "")
                + "}\n")
    return (f"// Chip — {chip.nome} (canais na face z = 0)\n$fn=48;\ndifference(){{\n"
            f" linear_extrude({T}) {cont}\n"
            f" translate([0,0,-0.001]) linear_extrude({hf + 0.001}) union(){{ {' '.join(fl)} }}\n"
            + (f" translate([0,0,{hf - 0.002}]) linear_extrude({hs + 0.002}) union(){{ {' '.join(su)} }}\n" if su else "")
            + (f" translate([0,0,-1]) linear_extrude({T + 2}) union(){{ {' '.join(fu)} }}\n" if fu else "")
            + "}\n")


def stl(chip, caminho: str | Path, modo="chip", timeout=600) -> Path:
    """Gera o STL pelo OpenSCAD (precisa do executável ``openscad`` no PATH)."""
    exe = shutil.which("openscad")
    if not exe:
        raise RuntimeError("OpenSCAD não encontrado; exporte o .scad e abra-o manualmente.")
    caminho = Path(caminho)
    fonte = caminho.with_suffix(".scad")
    fonte.write_text(scad(chip, modo))
    r = subprocess.run([exe, "-o", str(caminho), str(fonte)], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0 or not caminho.exists():
        raise RuntimeError("OpenSCAD falhou:\n" + r.stderr[-2000:])
    return caminho
