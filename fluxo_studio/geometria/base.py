"""Primitivas de geometria do chip.

Unidades: **micrômetros** em toda a geometria (o que o projetista digita e o que
vai para máscara/CAM). A física recebe SI — a conversão é feita na montagem
da rede (:mod:`fluxo_studio.geometria.montagem`).

Camadas padrão (cada uma tem uma profundidade própria):
* ``fluido``   — canais e câmaras principais;
* ``sulcos``   — segundo nível de profundidade (espinha de peixe, degraus);
* ``controle`` — camada pneumática de válvulas (litografia multicamada, unger2000);
* ``furos``    — furos passantes (portas de entrada/saída).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

CAMADAS = ("fluido", "sulcos", "controle", "furos")


@dataclass
class Param:
    """Parâmetro editável de uma estrutura, com faixa e justificativa."""
    nome: str
    rotulo: str
    valor: float
    unidade: str = "µm"
    minimo: float = 0.0
    maximo: float = 1e6
    passo: float = 1.0
    dica: str = ""
    inteiro: bool = False
    opcoes: tuple[str, ...] = ()   # parâmetro de escolha (valor = índice)


@dataclass
class Porta:
    nome: str
    x: float
    y: float
    angulo: float          # direção para fora, graus
    w: float
    camada: str = "fluido"


@dataclass
class Cota:
    """Cota de desenho. tipo: linear | raio | diametro | angulo | nota."""
    tipo: str
    p1: tuple[float, float]
    p2: tuple[float, float]
    valor: float
    unidade: str = "µm"
    rotulo: str = ""
    deslocamento: float = 0.0   # afastamento da linha de cota (µm)


@dataclass
class Segmento:
    """Trecho de rede hidráulica gerado por uma estrutura (unidades µm)."""
    nome: str
    a: str
    b: str
    w: float
    h: float
    L: float
    camada: str = "fluido"
    nota: str = ""
    fator_secao: float = 1.0
    deformavel: bool = True


@dataclass
class Geometria:
    camadas: dict[str, list] = field(default_factory=lambda: {c: [] for c in CAMADAS})
    portas: dict[str, Porta] = field(default_factory=dict)
    cotas: list[Cota] = field(default_factory=list)
    segmentos: list[Segmento] = field(default_factory=list)
    notas: list[str] = field(default_factory=list)
    caminho_central: list[LineString] = field(default_factory=list)  # eixo dos canais (CAM / laser)

    def add(self, camada: str, geom) -> None:
        if geom is None or geom.is_empty:
            return
        self.camadas.setdefault(camada, []).append(geom)

    def uniao(self, camada: str):
        gs = self.camadas.get(camada, [])
        return unary_union(gs) if gs else Polygon()

    def transformar(self, dx: float, dy: float, rot: float, espelho: bool = False) -> "Geometria":
        def T(g):
            if espelho:
                g = affinity.scale(g, -1, 1, origin=(0, 0))
            g = affinity.rotate(g, rot, origin=(0, 0))
            return affinity.translate(g, dx, dy)

        def tp(x, y):
            if espelho:
                x = -x
            c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
            return (x * c - y * s + dx, x * s + y * c + dy)

        out = Geometria()
        for k, gs in self.camadas.items():
            out.camadas[k] = [T(g) for g in gs]
        for n, p in self.portas.items():
            x, y = tp(p.x, p.y)
            ang = (180 - p.angulo if espelho else p.angulo) + rot
            out.portas[n] = Porta(p.nome, x, y, ang % 360, p.w, p.camada)
        for c in self.cotas:
            out.cotas.append(Cota(c.tipo, tp(*c.p1), tp(*c.p2), c.valor, c.unidade, c.rotulo, c.deslocamento))
        out.segmentos = list(self.segmentos)
        out.notas = list(self.notas)
        out.caminho_central = [T(l) for l in self.caminho_central]
        return out


# ── construtores ─────────────────────────────────────────────────────────

def faixa(pontos, w: float, arredondado: bool = True):
    """Canal de largura w ao longo de uma polilinha; juntas arredondadas (raio interno ≥ 0)."""
    ls = LineString(pontos)
    return ls.buffer(w / 2, cap_style="flat", join_style="round" if arredondado else "mitre", quad_segs=16)


def arco(cx, cy, r, a0, a1, n=48):
    """Pontos de um arco (graus)."""
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def circulo(cx, cy, r, n=64):
    return Point(cx, cy).buffer(r, quad_segs=max(8, n // 4))


def retangulo(x0, y0, x1, y1):
    return Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def arredondar(poly, r: float):
    """Filete nos cantos convexos (abertura morfológica)."""
    return poly.buffer(-r, quad_segs=16).buffer(r, quad_segs=16) if r > 0 else poly


def arredondar_internos(poly, r: float):
    """Filete nos cantos côncavos (fechamento morfológico)."""
    return poly.buffer(r, quad_segs=16).buffer(-r, quad_segs=16) if r > 0 else poly


def chanfrar_retangulo(x0, y0, x1, y1, c: float):
    """Retângulo com chanfro de 45° de cateto c em cada canto."""
    c = min(c, (x1 - x0) / 2, (y1 - y0) / 2)
    return Polygon([(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c),
                    (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)])


def comprimento_polilinha(pontos) -> float:
    return LineString(pontos).length


def poligonos(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
