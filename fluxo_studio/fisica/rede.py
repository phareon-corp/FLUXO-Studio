"""Nível N0 — rede hidráulica 1-D (analogia elétrica).

Leis usadas (oh2012; bruus2008, cap. 4):
* conservação de massa em cada nó (lei dos nós de Kirchhoff): Σ Q = 0;
* em cada canal rígido, Δp = R Q (Hagen–Poiseuille);
* em canal com teto deformável, Q = G₀ [F(p_a) − F(p_b)], F de Shidhore & Christov
  (2017, eq. 17; = Christov et al. 2018, eq. 4.2, para teto fino): a pressão manométrica local abre o canal.

A solução é por Newton–Raphson nas pressões dos nós livres, partindo da
solução linear. A incerteza vem de duas formas:
* :meth:`Circuito.propagar` — coeficientes de sensibilidade por diferença
  central (JCGM 100, §5.1.3) → :class:`Incerto` com orçamento;
* :meth:`Circuito.monte_carlo` — reavaliação da rede inteira com amostras
  das entradas (JCGM 101).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..nucleo.incerteza import Entrada, Incerto
from . import fenomenos as fen
from . import hidraulica as hid

Valor = "float | Entrada"


def _v(x, vals):
    """Valor de um parâmetro: float, Entrada ou soma (tupla) de floats/Entradas —
    a soma permite parcelas correlacionadas (viés comum da camada + parcela própria do canal)."""
    if isinstance(x, tuple):
        return sum(_v(t, vals) for t in x)
    if isinstance(x, Entrada):
        return vals.get(x, x.valor) if vals else x.valor
    return float(x)


@dataclass
class Parede:
    """Teto deformável sobre o canal (normalmente PDMS)."""
    E: Valor
    nu: Valor
    t: Valor                     # espessura do teto, m


@dataclass
class Canal:
    nome: str
    a: str
    b: str
    w: Valor
    h: Valor
    L: Valor
    mu: Valor
    parede: Parede | None = None
    R_extra: float = 0.0          # resistência adicional (gotas, conectores), Pa·s/m³
    fator_secao: float = 1.0      # R_real/R_retangular quando o perfil de fabricação não é retangular
    origem: str = ""              # feature que gerou o canal

    def entradas(self):
        xs = [self.w, self.h, self.L, self.mu]
        if self.parede:
            xs += [self.parede.E, self.parede.nu, self.parede.t]
        out = []
        for x in xs:
            out += [t for t in (x if isinstance(x, tuple) else (x,)) if isinstance(t, Entrada)]
        return out

    def G0(self, vals):
        R = hid.R_retangular(_v(self.mu, vals), _v(self.w, vals), _v(self.h, vals), _v(self.L, vals))
        return 1.0 / (R * self.fator_secao + self.R_extra)

    def k(self, vals):
        """Coeficientes de complacência (Shidhore & Christov 2017); None para canal rígido."""
        if not self.parede:
            return None
        return fen.coef_complacencia(_v(self.w, vals), _v(self.h, vals), _v(self.parede.E, vals),
                                     _v(self.parede.nu, vals), _v(self.parede.t, vals))


@dataclass
class FontePressao:
    no: str
    p: Valor                       # Pa manométrico


@dataclass
class FonteVazao:
    no: str
    Q: Valor                       # m³/s injetado no nó (seringa)


@dataclass
class Resultado:
    p: dict[str, float]
    Q: dict[str, float]
    iteracoes: int
    convergiu: bool


@dataclass
class Circuito:
    canais: list[Canal] = field(default_factory=list)
    fontes_p: list[FontePressao] = field(default_factory=list)
    fontes_q: list[FonteVazao] = field(default_factory=list)

    # ── montagem ──────────────────────────────────────────────────────
    def nos(self) -> list[str]:
        s = []
        for c in self.canais:
            for n in (c.a, c.b):
                if n not in s:
                    s.append(n)
        return s

    def entradas(self) -> list[Entrada]:
        out = []
        for c in self.canais:
            out += c.entradas()
        out += [f.p for f in self.fontes_p if isinstance(f.p, Entrada)]
        out += [f.Q for f in self.fontes_q if isinstance(f.Q, Entrada)]
        uniq = []
        for e in out:
            if e not in uniq:
                uniq.append(e)
        return uniq

    def verificar(self) -> list[str]:
        prob = []
        if not self.fontes_p:
            prob.append("Nenhum nó com pressão imposta: a rede não tem referência (ligue uma saída à atmosfera).")
        fixos = {f.no for f in self.fontes_p}
        # componentes conexas sem referência
        adj = {n: set() for n in self.nos()}
        for c in self.canais:
            adj[c.a].add(c.b); adj[c.b].add(c.a)
        vistos = set()
        for n in adj:
            if n in vistos:
                continue
            pilha, comp = [n], set()
            while pilha:
                x = pilha.pop()
                if x in comp:
                    continue
                comp.add(x); pilha.extend(adj[x] - comp)
            vistos |= comp
            if not comp & fixos:
                prob.append(f"Trecho isolado sem pressão de referência: {', '.join(sorted(comp))}.")
        return prob

    # ── solução ───────────────────────────────────────────────────────
    def resolver(self, vals: dict | None = None, tol: float = 1e-10, max_it: int = 60) -> Resultado:
        nos = self.nos()
        fixos = {f.no: _v(f.p, vals) for f in self.fontes_p}
        livres = [n for n in nos if n not in fixos]
        ix = {n: i for i, n in enumerate(livres)}
        inj = np.zeros(len(livres))
        for f in self.fontes_q:
            if f.no in ix:
                inj[ix[f.no]] += _v(f.Q, vals)
        G = [c.G0(vals) for c in self.canais]
        K = [c.k(vals) for c in self.canais]
        p = {n: fixos.get(n, 0.0) for n in nos}

        def fluxo(i, c, pa, pb):
            if K[i] is None:
                return G[i] * (pa - pb), G[i], -G[i]
            return (G[i] * (fen.F_complacente(pa, K[i]) - fen.F_complacente(pb, K[i])),
                    G[i] * fen.dF_complacente(pa, K[i]), -G[i] * fen.dF_complacente(pb, K[i]))

        conv, it = False, 0
        if livres:
            for it in range(1, max_it + 1):
                r = inj.copy()
                J = np.zeros((len(livres), len(livres)))
                for i, c in enumerate(self.canais):
                    q, dqa, dqb = fluxo(i, c, p[c.a], p[c.b])
                    if c.a in ix:
                        r[ix[c.a]] -= q; J[ix[c.a], ix[c.a]] -= dqa
                        if c.b in ix: J[ix[c.a], ix[c.b]] -= dqb
                    if c.b in ix:
                        r[ix[c.b]] += q; J[ix[c.b], ix[c.b]] += dqb
                        if c.a in ix: J[ix[c.b], ix[c.a]] += dqa
                try:
                    dp = np.linalg.solve(J, -r)
                except np.linalg.LinAlgError:
                    dp = np.linalg.lstsq(J, -r, rcond=None)[0]
                escala = max(1.0, max(abs(x) for x in p.values()))
                # amortecimento: passo no máximo do tamanho da escala de pressões
                fator = min(1.0, escala / (np.abs(dp).max() + 1e-300)) if np.abs(dp).max() > 10 * escala else 1.0
                for n, i in ix.items():
                    p[n] += fator * dp[i]
                if np.abs(dp).max() <= tol * escala and fator == 1.0:
                    conv = True
                    break
        else:
            conv = True
        Q = {}
        for i, c in enumerate(self.canais):
            Q[c.nome] = fluxo(i, c, p[c.a], p[c.b])[0]
        return Resultado(p, Q, it, conv)

    # ── incerteza ─────────────────────────────────────────────────────
    def propagar(self, derivadas=None) -> dict[str, Incerto]:
        """GUM com sensibilidades numéricas. ``derivadas(res, vals) -> {nome: valor}`` acrescenta
        saídas calculadas a partir do resultado (velocidades, Re, deflexões…)."""
        def saidas(vals):
            r = self.resolver(vals)
            out = {f"p[{n}]": v for n, v in r.p.items()}
            out.update({f"Q[{n}]": v for n, v in r.Q.items()})
            if derivadas:
                out.update(derivadas(r, vals))
            return out

        base = saidas(None)
        sens = {k: {} for k in base}
        for e in self.entradas():
            if e.u <= 0:
                continue
            d = e.u * 1e-3
            mais = saidas({e: e.valor + d})
            menos = saidas({e: e.valor - d})
            for k in base:
                sens[k][e] = (mais[k] - menos[k]) / (2 * d)
        return {k: Incerto(base[k], sens[k]) for k in base}

    def monte_carlo(self, n: int = 2000, semente: int = 11, derivadas=None) -> dict[str, dict]:
        rng = np.random.default_rng(semente)
        ents = [e for e in self.entradas() if e.u > 0]
        amostras = {e: e.amostras(n, rng) for e in ents}
        acum: dict[str, list] = {}
        for i in range(n):
            vals = {e: float(amostras[e][i]) for e in ents}
            r = self.resolver(vals)
            out = {f"p[{k}]": v for k, v in r.p.items()}
            out.update({f"Q[{k}]": v for k, v in r.Q.items()})
            if derivadas:
                out.update(derivadas(r, vals))
            for k, v in out.items():
                acum.setdefault(k, []).append(v)
        res = {}
        for k, ys in acum.items():
            y = np.array(ys)
            res[k] = {"media": float(y.mean()), "u": float(y.std(ddof=1)),
                      "p2.5": float(np.percentile(y, 2.5)), "p97.5": float(np.percentile(y, 97.5)), "amostras": y}
        return res
