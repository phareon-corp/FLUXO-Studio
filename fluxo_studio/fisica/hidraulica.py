"""Resistência hidráulica de canais — escoamento de Hagen–Poiseuille (Stokes, Re ≪ 1).

Equações (todas com o par p [Pa], Q [m³/s], R = Δp/Q [Pa·s/m³]):

* retangular, série exata (Bruus 2008, eq. 4.47; Mortensen et al. 2005, eq. 11):
      R = 12 μ L / (w h³) · [1 − (192 h)/(π⁵ w) Σ_{n ímpar} tanh(nπw/2h)/n⁵]⁻¹,  h ≤ w
* aproximação de 1ª ordem (Bruus 2008, eq. 4.48; erro < 13 % no pior caso, quadrado):
      R ≈ 12 μ L / (w h³ (1 − 0,630 h/w))
* circular: R = 8 μ L / (π a⁴)
* seção qualquer: R = α μ L / A², com α(C) ≈ (22/7) C − 65/3, C = P²/A
  (Mortensen et al. 2005, eq. 14 — expansão em torno de C = 18)
* seção numérica: resolve ∇²v = −1 na seção (diferenças finitas), Q = μ⁻¹ (Δp/L) ∫v dA.
"""
from __future__ import annotations

import math

import numpy as np

from ..nucleo import incerteza as inc
from ..nucleo.incerteza import Incerto

REFS = ["bruus2008", "mortensen2005"]


def _ordena(w, h):
    """(menor, maior) — funciona para float, Incerto (pelo nominal) e arrays."""
    if isinstance(w, np.ndarray) or isinstance(h, np.ndarray):
        return np.minimum(w, h), np.maximum(w, h)
    return (h, w) if inc.nominal(h) <= inc.nominal(w) else (w, h)


def fator_retangular(h_sobre_w, termos: int = 15):
    """Fator f(γ) = 1 − (192 γ/π⁵) Σ tanh(nπ/(2γ))/n⁵, γ = h/w ≤ 1."""
    s = 0.0
    for k in range(termos):
        n = 2 * k + 1
        s = s + inc.tanh(n * math.pi / (2 * h_sobre_w)) / n ** 5
    return 1 - 192 * h_sobre_w / math.pi ** 5 * s


def R_retangular(mu, w, h, L):
    """Resistência exata de canal retangular (série de Fourier)."""
    a, b = _ordena(w, h)            # a = menor lado, b = maior
    return 12 * mu * L / (b * a ** 3 * fator_retangular(a / b))


def R_retangular_aprox(mu, w, h, L):
    a, b = _ordena(w, h)
    return 12 * mu * L / (b * a ** 3 * (1 - 0.630 * a / b))


def R_circular(mu, raio, L):
    return 8 * mu * L / (math.pi * raio ** 4)


def alfa_compacidade(C):
    """α(C) de Mortensen et al. 2005, eq. 14 (válido perto de C ≈ 18, retângulos 1:1 a 1:4)."""
    return 22 / 7 * C - 65 / 3


def R_por_compacidade(mu, area, perimetro, L):
    C = perimetro ** 2 / area
    return alfa_compacidade(C) * mu * L / area ** 2


def diametro_hidraulico(w, h):
    return 2 * w * h / (w + h)


# ── seção arbitrária por diferenças finitas ──────────────────────────────
def R_secao_numerica(mascara: np.ndarray, dx: float, mu: float, L: float) -> dict:
    """Resolve ∇²v = −1 (unidade de −(1/μ)dp/dz) no domínio ``mascara`` (True = fluido).

    Parede sem deslizamento na face das células (célula-fantasma antissimétrica).
    Discretização de 5 pontos, erro O(dx²) para paredes alinhadas à grade. Devolve R, área, perímetro estimado e o campo adimensional.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve

    m = np.asarray(mascara, bool)
    idx = -np.ones(m.shape, int)
    pts = np.argwhere(m)
    idx[m] = np.arange(len(pts))
    lin, col, val = [], [], []
    for k, (i, j) in enumerate(pts):
        diag = -4.0
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ii, jj = i + di, j + dj
            if 0 <= ii < m.shape[0] and 0 <= jj < m.shape[1] and m[ii, jj]:
                lin.append(k); col.append(idx[ii, jj]); val.append(1.0)
            else:
                diag -= 1.0   # parede na face da célula: célula-fantasma com v = −v_i
        lin.append(k); col.append(k); val.append(diag)
    A = coo_matrix((val, (lin, col)), shape=(len(pts), len(pts))).tocsr()
    v = spsolve(A, -np.ones(len(pts)) * dx * dx)
    campo = np.zeros(m.shape); campo[m] = v
    Qn = v.sum() * dx * dx                          # Q = (Δp/(μL)) · Qn
    area = m.sum() * dx * dx
    borda = (m & ~(np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1))).sum()
    return {"R": mu * L / Qn, "area": area, "perimetro": borda * dx, "campo": campo, "Qn": Qn}


def comprimento_entrada(Re, Dh):
    """Comprimento de desenvolvimento laminar, Durst et al. (2005):
    L_e/D_h = [0,619^1,6 + (0,0567 Re)^1,6]^(1/1,6)."""
    return Dh * (0.619 ** 1.6 + (0.0567 * Re) ** 1.6) ** (1 / 1.6)


def vazao(dp, R):
    return dp / R


def tensao_parede_media(mu, Q, w, h):
    """Cisalhamento médio na parede em placas paralelas (w ≫ h): τ = 6 μ Q / (w h²)."""
    return 6 * mu * Q / (w * h ** 2)
