"""Grandezas com incerteza — GUM (JCGM 100:2008) e Monte Carlo (JCGM 101:2008).

Cada :class:`Incerto` carrega o valor e as derivadas parciais em relação às
*grandezas de entrada* que o originaram. Isso dá, sem custo extra:

* a incerteza-padrão combinada pela lei de propagação (JCGM 100, eq. 10,
  entradas não correlacionadas):  u_c² = Σ (∂f/∂x_i)² u(x_i)²;
* o orçamento de incerteza: a parcela de cada entrada em u_c².

As funções da física são escritas com os operadores do Python e com as
funções deste módulo (:func:`sqrt`, :func:`exp`, :func:`tanh`…). Elas aceitam
três tipos sem mudança de código:

* ``float``           → valor nominal;
* :class:`Incerto`    → valor + propagação linear (GUM);
* ``numpy.ndarray``   → amostras, para o Monte Carlo (JCGM 101).
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

_ids = itertools.count(1)


@dataclass(frozen=True)
class Entrada:
    """Uma grandeza de entrada: o que o usuário ou a biblioteca de dados fornece."""
    nome: str
    valor: float
    u: float                      # incerteza-padrão (1 σ)
    unidade: str = ""
    distribuicao: str = "normal"  # normal | retangular | triangular
    fonte: str = ""               # chave bibliográfica ou "usuário"
    id: int = field(default_factory=lambda: next(_ids))

    def amostras(self, n: int, rng: np.random.Generator) -> np.ndarray:
        """Amostras da distribuição atribuída (JCGM 101, §6.4)."""
        if self.u == 0:
            return np.full(n, self.valor)
        if self.distribuicao == "retangular":   # semi-largura a = u·√3
            a = self.u * math.sqrt(3)
            return rng.uniform(self.valor - a, self.valor + a, n)
        if self.distribuicao == "triangular":   # semi-largura a = u·√6
            a = self.u * math.sqrt(6)
            return rng.triangular(self.valor - a, self.valor, self.valor + a, n)
        return rng.normal(self.valor, self.u, n)


class Incerto:
    """Valor com derivadas parciais em relação às entradas."""
    __slots__ = ("v", "d")
    __array_priority__ = 1000

    def __init__(self, v: float, d: dict[Entrada, float] | None = None):
        self.v = float(v)
        self.d = d or {}

    # ── construção ────────────────────────────────────────────────────
    @classmethod
    def de(cls, e: Entrada) -> "Incerto":
        return cls(e.valor, {e: 1.0})

    # ── leitura ──────────────────────────────────────────────────────
    @property
    def u(self) -> float:
        return math.sqrt(sum((g * e.u) ** 2 for e, g in self.d.items()))

    def U(self, k: float = 2.0) -> float:
        """Incerteza expandida (k = 2 ≈ 95 % para resultado ~normal)."""
        return k * self.u

    def orcamento(self) -> list[tuple[Entrada, float, float]]:
        """[(entrada, coeficiente de sensibilidade, fração de u_c²)], maior primeiro."""
        tot = sum((g * e.u) ** 2 for e, g in self.d.items()) or 1.0
        lin = [(e, float(g), float((g * e.u) ** 2 / tot)) for e, g in self.d.items() if e.u > 0]
        return sorted(lin, key=lambda t: -t[2])

    def __float__(self):
        return self.v

    def __repr__(self):
        return f"{self.v:.6g} ± {self.u:.2g}"

    # ── aritmética (regra da cadeia) ─────────────────────────────────
    @staticmethod
    def _c(x):
        return x if isinstance(x, Incerto) else Incerto(float(x))

    def _lin(self, o: "Incerto", a: float, b: float, v: float) -> "Incerto":
        d = {e: a * g for e, g in self.d.items()}
        for e, g in o.d.items():
            d[e] = d.get(e, 0.0) + b * g
        return Incerto(v, d)

    def _un(self, v: float, dv: float) -> "Incerto":
        return Incerto(v, {e: dv * g for e, g in self.d.items()})

    def __add__(self, o):
        if isinstance(o, np.ndarray): return NotImplemented
        o = self._c(o); return self._lin(o, 1, 1, self.v + o.v)
    __radd__ = __add__

    def __sub__(self, o):
        if isinstance(o, np.ndarray): return NotImplemented
        o = self._c(o); return self._lin(o, 1, -1, self.v - o.v)

    def __rsub__(self, o):
        return self._c(o) - self

    def __mul__(self, o):
        if isinstance(o, np.ndarray): return NotImplemented
        o = self._c(o); return self._lin(o, o.v, self.v, self.v * o.v)
    __rmul__ = __mul__

    def __truediv__(self, o):
        if isinstance(o, np.ndarray): return NotImplemented
        o = self._c(o); return self._lin(o, 1 / o.v, -self.v / o.v ** 2, self.v / o.v)

    def __rtruediv__(self, o):
        return self._c(o) / self

    def __pow__(self, n):
        if isinstance(n, Incerto):
            return exp(n * log(self))
        return self._un(self.v ** n, n * self.v ** (n - 1) if self.v != 0 else 0.0)

    def __rpow__(self, a):
        return exp(self * math.log(a))

    def __neg__(self):
        return self._un(-self.v, -1.0)

    def __abs__(self):
        return self if self.v >= 0 else -self

    # comparações usam o valor nominal (para ramos de regime)
    def __lt__(self, o): return self.v < float(o)
    def __le__(self, o): return self.v <= float(o)
    def __gt__(self, o): return self.v > float(o)
    def __ge__(self, o): return self.v >= float(o)


Num = "float | Incerto | np.ndarray"


def nominal(x) -> float:
    return x.v if isinstance(x, Incerto) else float(np.mean(x)) if isinstance(x, np.ndarray) else float(x)


def _fn(f, df):
    def g(x):
        if isinstance(x, Incerto):
            return x._un(f(x.v), df(x.v))
        return getattr(np, f.__name__)(x) if isinstance(x, np.ndarray) else f(x)
    return g


sqrt = _fn(math.sqrt, lambda v: 0.5 / math.sqrt(v))
exp = _fn(math.exp, math.exp)
log = _fn(math.log, lambda v: 1 / v)
tanh = _fn(math.tanh, lambda v: 1 - math.tanh(v) ** 2)
cos = _fn(math.cos, lambda v: -math.sin(v))
sin = _fn(math.sin, math.cos)
atan = _fn(math.atan, lambda v: 1 / (1 + v * v))


def mc(funcao, entradas: list[Entrada], n: int = 20000, semente: int = 7) -> dict:
    """Monte Carlo (JCGM 101, §7): reavalia ``funcao`` com amostras das entradas.

    ``funcao`` recebe ``{nome: valores}`` e devolve um valor ou dict de valores.
    Devolve média, desvio-padrão e intervalo de abrangência de 95 % (probabilisticamente
    simétrico, §7.7) de cada saída.
    """
    rng = np.random.default_rng(semente)
    amostra = {e.nome: e.amostras(n, rng) for e in entradas}
    saida = funcao(amostra)
    if not isinstance(saida, dict):
        saida = {"y": saida}
    out = {}
    for k, y in saida.items():
        y = np.asarray(y, float)
        y = y[np.isfinite(y)]
        out[k] = {"media": float(y.mean()), "u": float(y.std(ddof=1)),
                  "p2.5": float(np.percentile(y, 2.5)), "p97.5": float(np.percentile(y, 97.5)),
                  "n": int(y.size), "amostras": y}
    return out


def fmt(x, unidade: str = "", k: float = 2.0, escala: float = 1.0) -> str:
    """Formata como 'v ± U unidade (k=2)' com 2 algarismos significativos na incerteza."""
    v = nominal(x) * escala
    if not isinstance(x, Incerto) or x.u == 0:
        return f"{v:.4g} {unidade}".strip()
    U = x.U(k) * escala
    casas = max(0, 1 - int(math.floor(math.log10(abs(U))))) if U > 0 else 3
    return f"{v:.{casas}f} ± {U:.{casas}f} {unidade} (k={k:g})".strip()
