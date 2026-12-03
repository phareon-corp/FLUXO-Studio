"""Malha cartesiana do chip para o nível N1.

Rasteriza a geometria (camadas de fluido e sulcos, furos das portas) numa
grade uniforme de passo dx. A profundidade local h(x, y) soma a camada de
fluido e, onde houver, a de sulcos. Cada porta vira um conjunto de células
(o furo) com o papel de entrada (fonte) ou saída (pressão nula).

O passo é escolhido para pôr ``n_largura`` células na largura do canal mais
estreito, limitado por um teto de células fluidas (memória/tempo).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from ..geometria.base import poligonos


@dataclass
class Malha:
    dx: float                       # µm
    x0: float                       # µm (canto inferior esquerdo da grade)
    y0: float
    nx: int
    ny: int
    fluido: np.ndarray              # bool (ny, nx), linha j = y crescente
    h: np.ndarray                   # profundidade (µm) por célula
    portas: dict = field(default_factory=dict)   # id → {"mascara", "papel", "rotulo", "x", "y"}
    avisos: list = field(default_factory=list)
    w_min: float = 0.0

    @property
    def n_fluido(self) -> int:
        return int(self.fluido.sum())

    def centro(self, j, i):
        return self.x0 + (i + 0.5) * self.dx, self.y0 + (j + 0.5) * self.dx

    def indice(self, x, y):
        return int((y - self.y0) // self.dx), int((x - self.x0) // self.dx)


def _rasteriza(geom, x0, y0, dx, nx, ny) -> np.ndarray:
    img = Image.new("L", (nx, ny), 0)
    d = ImageDraw.Draw(img)

    def pix(c):
        return [((x - x0) / dx, (y - y0) / dx) for x, y in c]
    for poly in poligonos(geom):
        d.polygon(pix(poly.exterior.coords), fill=1)
        for anel in poly.interiors:
            d.polygon(pix(anel.coords), fill=0)
    return np.asarray(img, dtype=bool)   # linha 0 = y0 (o PIL não inverte: usamos y crescente como linha)


def largura_minima(chip) -> float:
    ws = [c.w for c in chip.conexoes]
    for inst in chip.instancias:
        if inst.tipo == "porta":
            continue
        g = inst.geometria()
        ws += [s.w for s in g.segmentos if s.nota.find("equivalente") < 0]
        if inst.tipo == "dld":
            ws.append(inst.p()["G"])
    return min(ws) if ws else 100.0


def construir(chip, n_largura: int = 6, max_celulas: int = 400_000, margem: float = 100.0) -> Malha:
    tot = chip.geometria_total()
    fl = tot.uniao("fluido")
    if fl.is_empty:
        raise ValueError("O chip não tem canais.")
    avisos = []
    wmin = largura_minima(chip)
    dx = wmin / n_largura
    area = fl.area
    if area / dx ** 2 > max_celulas:
        dx_novo = math.sqrt(area / max_celulas)
        teto = f"{max_celulas:,}".replace(",", ".")
        avisos.append(f"Resolução limitada a {teto} células: dx = {dx_novo:.3g} µm "
                      f"({wmin/dx_novo:.1f} células no canal mais estreito; pedido: {n_largura}). "
                      "Canais estreitos ficam sub-resolvidos.")
        dx = dx_novo
    bx0, by0, bx1, by1 = fl.bounds
    x0, y0 = bx0 - margem, by0 - margem
    nx = int(math.ceil((bx1 - bx0 + 2 * margem) / dx))
    ny = int(math.ceil((by1 - by0 + 2 * margem) / dx))
    fluido = _rasteriza(fl, x0, y0, dx, nx, ny)
    hf = chip.h_camadas.get("fluido", 50.0)
    h = np.where(fluido, hf, 0.0)
    su = tot.uniao("sulcos")
    if not su.is_empty:
        ms = _rasteriza(su, x0, y0, dx, nx, ny) & fluido
        h = np.where(ms, hf + chip.h_camadas.get("sulcos", 0.0), h)
    m = Malha(dx, x0, y0, nx, ny, fluido, h, avisos=avisos, w_min=wmin)
    geos = chip.geometrias()
    from ..geometria.biblioteca import Porta_
    for inst in chip.instancias:
        if inst.tipo != "porta":
            continue
        furo = geos[inst.id].uniao("furos")
        mk = _rasteriza(furo, x0, y0, dx, nx, ny) & fluido
        if not mk.any():
            continue
        cond = Porta_.CONDICOES[int(inst.p()["condicao"])]
        papel = {"pressão imposta": "entrada", "vazão imposta": "entrada", "saída (atmosfera)": "saida"}.get(cond, "fechada")
        m.portas[inst.id] = {"mascara": mk, "papel": papel, "rotulo": inst.rotulo or inst.id, "x": inst.x, "y": inst.y,
                             "fase": int(inst.p().get("fase", 0))}
    if not any(p["papel"] == "saida" for p in m.portas.values()):
        avisos.append("Nenhuma porta de saída: o N1 precisa de ao menos uma saída para a atmosfera.")
    if wmin / dx < 3:
        avisos.append(f"Só {wmin/dx:.1f} células no canal mais estreito: o perfil de velocidade fica grosseiro.")
    return m
