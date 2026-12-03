"""Nível N1 — escoamento 2-D promediado na profundidade (Brinkman–Hele-Shaw).

Equações (canal raso de profundidade h(x, y), Re ≪ 1):

    μ ∇²u − (12 μ / h²) u − ∇p = 0        (quantidade de movimento promediada)
    ∇·(h u) = q                           (massa; q = fonte das portas, m/s)

O termo 12μ/h² é o atrito do piso e do teto (perfil parabólico na
profundidade — Hele-Shaw); o termo μ∇²u impõe o não deslizamento nas
paredes laterais (Brinkman). Para canal com w ≫ h recupera Hele-Shaw; a
validação compara a resistência com a série exata de Bruus.

Discretização: malha MAC (pressão no centro, u e v nas faces), parede sem
deslizamento por célula-fantasma antissimétrica, entradas como fonte de
massa distribuída no furo da porta, saídas com p = 0. Variáveis
adimensionais (comprimento dx, viscosidade 1) para o sistema ficar bem
condicionado; um único fatoramento LU serve para todas as entradas.

Linearidade (Stokes): o campo para vazões Q₁…Qₙ é Σ Qᵢ uᵢ, com uᵢ o campo
para vazão unitária na entrada i. Isso permite mudar o bombeio em tempo real
sem resolver de novo.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from .malha import Malha


@dataclass
class Campo:
    """Campo de velocidade em faces (m/s) e pressão em células (Pa), já dimensional."""
    u: np.ndarray        # (ny, nx+1) faces verticais (índice i = face à esquerda da célula i)
    v: np.ndarray        # (ny+1, nx)
    p: np.ndarray        # (ny, nx)

    def __add__(self, o):
        return Campo(self.u + o.u, self.v + o.v, self.p + o.p)

    def __mul__(self, k):
        return Campo(self.u * k, self.v * k, self.p * k)
    __rmul__ = __mul__

    def centro(self):
        uc = 0.5 * (self.u[:, :-1] + self.u[:, 1:])
        vc = 0.5 * (self.v[:-1, :] + self.v[1:, :])
        return uc, vc


@dataclass
class Solucao:
    malha: Malha
    base: dict = field(default_factory=dict)     # id da entrada → Campo para Q = 1 m³/s
    entradas: list = field(default_factory=list)
    saidas: list = field(default_factory=list)
    n_incognitas: int = 0
    tempo_s: float = 0.0

    def combinar(self, vazoes: dict) -> Campo:
        m = self.malha
        c = Campo(np.zeros((m.ny, m.nx + 1)), np.zeros((m.ny + 1, m.nx)), np.zeros((m.ny, m.nx)))
        for k, Q in vazoes.items():
            if k in self.base and Q:
                c = c + self.base[k] * Q
        return c


def resolver(malha: Malha, mu: float, progresso=None) -> Solucao:
    import time
    t0 = time.time()
    F = malha.fluido
    ny, nx = F.shape
    hd = malha.h / malha.dx                      # profundidade adimensional (em dx)
    saida = np.zeros_like(F)
    entradas, saidas = [], []
    for k, pt in malha.portas.items():
        if pt["papel"] == "saida":
            saida |= pt["mascara"]; saidas.append(k)
        elif pt["papel"] == "entrada":
            entradas.append(k)
    # índices
    Fu = np.zeros((ny, nx + 1), bool); Fu[:, 1:-1] = F[:, :-1] & F[:, 1:]
    Fv = np.zeros((ny + 1, nx), bool); Fv[1:-1, :] = F[:-1, :] & F[1:, :]
    iu = -np.ones(Fu.shape, int); iu[Fu] = np.arange(Fu.sum())
    nu_ = int(Fu.sum())
    iv = -np.ones(Fv.shape, int); iv[Fv] = nu_ + np.arange(Fv.sum())
    nv_ = int(Fv.sum())
    ip = -np.ones(F.shape, int); ip[F] = nu_ + nv_ + np.arange(F.sum())
    N = nu_ + nv_ + int(F.sum())
    L, C, V = [], [], []

    def add(r, c, v):
        L.append(r); C.append(c); V.append(v)

    # ── momento x nas faces u (vetorizado) ───────────────────────────────
    def momento(Fm, im, eixo):
        jj, ii = np.nonzero(Fm)
        rows = im[jj, ii]
        if eixo == 0:   # face u entre células (j, i−1) e (j, i)
            hf = 0.5 * (hd[jj, ii - 1] + hd[jj, ii])
            pa, pb = ip[jj, ii - 1], ip[jj, ii]
            viz_par = [(jj, ii - 1), (jj, ii + 1)]          # mesma direção: parede ⇒ valor 0
            viz_tan = [(jj - 1, ii), (jj + 1, ii)]          # tangencial: parede ⇒ fantasma −u
        else:           # face v entre (j−1, i) e (j, i)
            hf = 0.5 * (hd[jj - 1, ii] + hd[jj, ii])
            pa, pb = ip[jj - 1, ii], ip[jj, ii]
            viz_par = [(jj - 1, ii), (jj + 1, ii)]
            viz_tan = [(jj, ii - 1), (jj, ii + 1)]
        diag = -4.0 - 12.0 / np.maximum(hf, 1e-9) ** 2
        for (a, b) in viz_par:
            ok = (a >= 0) & (a < Fm.shape[0]) & (b >= 0) & (b < Fm.shape[1])
            ok2 = np.zeros_like(ok); ok2[ok] = Fm[a[ok], b[ok]]
            add(rows[ok2], im[a[ok2], b[ok2]], np.ones(ok2.sum()))
        for (a, b) in viz_tan:
            ok = (a >= 0) & (a < Fm.shape[0]) & (b >= 0) & (b < Fm.shape[1])
            ok2 = np.zeros_like(ok); ok2[ok] = Fm[a[ok], b[ok]]
            add(rows[ok2], im[a[ok2], b[ok2]], np.ones(ok2.sum()))
            diag = diag - (~ok2) * 1.0
        add(rows, rows, diag)
        add(rows, pb, -np.ones(len(rows)))   # −∂p/∂x ≈ −(p_b − p_a)
        add(rows, pa, np.ones(len(rows)))

    momento(Fu, iu, 0)
    momento(Fv, iv, 1)
    if progresso:
        progresso(0.2)
    # ── continuidade nas células ─────────────────────────────────────────
    jj, ii = np.nonzero(F & ~saida)
    rows = ip[jj, ii]
    for (fj, fi, sgn, hviz) in ((jj, ii + 1, 1.0, (jj, ii + 1)), (jj, ii, -1.0, (jj, ii - 1))):
        ok = Fu[fj, fi]
        hv = 0.5 * (hd[jj[ok], ii[ok]] + hd[hviz[0][ok], hviz[1][ok]])
        add(rows[ok], iu[fj[ok], fi[ok]], sgn * hv)
    for (fj, fi, sgn, hviz) in ((jj + 1, ii, 1.0, (jj + 1, ii)), (jj, ii, -1.0, (jj - 1, ii))):
        ok = Fv[fj, fi]
        hv = 0.5 * (hd[jj[ok], ii[ok]] + hd[hviz[0][ok], hviz[1][ok]])
        add(rows[ok], iv[fj[ok], fi[ok]], sgn * hv)
    js, is_ = np.nonzero(saida)
    add(ip[js, is_], ip[js, is_], np.ones(len(js)))     # p = 0 nas saídas
    A = coo_matrix((np.concatenate(V), (np.concatenate(L), np.concatenate(C))), shape=(N, N)).tocsc()
    if progresso:
        progresso(0.35)
    lu = splu(A, permc_spec="COLAMD", diag_pivot_thresh=0.1)
    if progresso:
        progresso(0.8)
    sol = Solucao(malha, entradas=entradas, saidas=saidas, n_incognitas=N)
    dx = malha.dx * 1e-6
    for k in entradas:
        mk = malha.portas[k]["mascara"]
        area = mk.sum() * dx * dx
        q = 1.0 / area                          # Q = 1 m³/s distribuído no furo → m/s
        b = np.zeros(N)
        b[ip[mk & ~saida]] = q                  # adimensional com U0 = 1 m/s
        x = lu.solve(b)
        u = np.zeros(Fu.shape); u[Fu] = x[iu[Fu]]
        v = np.zeros(Fv.shape); v[Fv] = x[iv[Fv]]
        p = np.zeros(F.shape); p[F] = x[ip[F]] * mu * 1.0 / dx      # p = p̃ μ U0 / dx
        sol.base[k] = Campo(u, v, p)
    sol.tempo_s = time.time() - t0
    if progresso:
        progresso(1.0)
    return sol


def vazao_por_porta(campo: Campo, malha: Malha, porta: str) -> float:
    """Fluxo líquido que sai do furo da porta pelas faces da borda (m³/s); > 0 = entrando no chip."""
    mk = malha.portas[porta]["mascara"]
    dx = malha.dx * 1e-6
    h = malha.h * 1e-6
    hu = np.zeros_like(campo.u); hu[:, 1:-1] = 0.5 * (h[:, :-1] + h[:, 1:]) * campo.u[:, 1:-1]
    hv = np.zeros_like(campo.v); hv[1:-1, :] = 0.5 * (h[:-1, :] + h[1:, :]) * campo.v[1:-1, :]
    out = (hu[:, 1:] - hu[:, :-1]) + (hv[1:, :] - hv[:-1, :])
    return float(out[mk].sum() * dx)
