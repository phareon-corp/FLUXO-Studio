"""Simulações das etapas de fabricação.

Cada função modela uma etapa física e devolve números com incerteza e com a
hipótese explícita. Elas alimentam o chip: o perfil real do canal muda a
resistência hidráulica, a cura muda o módulo do PDMS, a sobrecura fecha o
canal impresso etc.
"""
from __future__ import annotations

import math

import numpy as np

from ..dados.materiais import pdms_E
from ..fisica import hidraulica as hid
from ..nucleo.incerteza import Entrada

# ══ espalhamento (spin coating) ══════════════════════════════════════════

def espessura_spin(omega_rpm, h_ref_um, omega_ref_rpm, expoente=0.5, u_rel=0.03):
    """h = h_ref (ω_ref/ω)^n. Teoria de Emslie–Bonner–Peck/Meyerhofer: n = 1/2 para fluido
    newtoniano com evaporação (emslie1958). h_ref vem da ficha do resiste (calibrar no lote)."""
    h = h_ref_um * (omega_ref_rpm / omega_rpm) ** expoente
    return Entrada("espessura SU-8", h, u_rel * h, "µm", "normal", "emslie1958")


def rpm_para_espessura(h_alvo_um, h_ref_um, omega_ref_rpm, expoente=0.5):
    return omega_ref_rpm * (h_ref_um / h_alvo_um) ** (1 / expoente)


# ══ cura do PDMS ═════════════════════════════════════════════════════════
_CURA_T = np.array([25, 100, 125, 150.0])          # °C — ficha do Sylgard 184
_CURA_t = np.array([48 * 60, 35, 20, 10.0])         # min


def tempo_cura_pdms(T_C: float) -> dict:
    """Tempo de cura por ajuste de Arrhenius, ln t = a + b/T, aos quatro pontos da ficha
    do Sylgard 184 (sylgard184). Devolve tempo, energia de ativação aparente e resíduo."""
    Tk = _CURA_T + 273.15
    A = np.vstack([np.ones_like(Tk), 1 / Tk]).T
    coef, res, *_ = np.linalg.lstsq(A, np.log(_CURA_t), rcond=None)
    t = math.exp(coef[0] + coef[1] / (T_C + 273.15))
    Ea = coef[1] * 8.314462618 / 1000                  # kJ/mol
    pred = A @ coef
    s = float(np.sqrt(np.mean((pred - np.log(_CURA_t)) ** 2)))
    return {"t_min": t, "Ea_kJmol": Ea, "u_rel": math.expm1(s), "fonte": "sylgard184"}


def cura_pdms(T_C: float) -> dict:
    """Propriedades do PDMS curado a T: módulo (johnston2014), tempo (sylgard184), retração (lee2008)."""
    t = tempo_cura_pdms(T_C)
    return {"E": pdms_E(T_C), "tempo": t,
            "retracao": Entrada("retração PDMS", 0.015, 0.005 / 3 ** 0.5, "", "retangular", "lee2008")}


# ══ perfis de seção transversal ══════════════════════════════════════════

def _grade(w, h, n=60, folga=1.4):
    """Grade para rasterizar a seção: x ∈ [−W/2, W/2], y ∈ [0, H]."""
    W = w * folga
    dx = min(W / n, h / 24)          # ≥ 24 células na altura: erro O(dx²) < 0,5 % mesmo em canal largo e raso
    nx, ny = int(math.ceil(W / dx)), max(4, int(math.ceil(h * 1.05 / dx)) + 1)
    x = (np.arange(nx) + 0.5) * dx - W / 2
    y = (np.arange(ny) + 0.5) * dx
    return np.meshgrid(x, y), dx


def perfil_retangular(w, h, n=60):
    (X, Y), dx = _grade(w, h, n, 1.0)
    return (np.abs(X) <= w / 2) & (Y <= h), dx


def perfil_D(w_mascara, d, n=60):
    """Corrosão isotrópica (madou2011): fundo plano de largura w₀ e paredes em quarto de círculo de raio d.
    Largura do topo = w₀ + 2d. Coordenada y medida do fundo; o vidro fica de y = 0 a y = d."""
    wt = w_mascara + 2 * d
    (X, Y), dx = _grade(wt, d, n, 1.02)
    ax = np.abs(X)
    plano = ax <= w_mascara / 2
    lateral = (ax - w_mascara / 2) ** 2 + (Y - d) ** 2 <= d ** 2
    return (Y <= d) & (plano | (lateral & (ax > w_mascara / 2))), dx


def perfil_gaussiano(largura_1e2, d, n=80):
    """Gravação a laser: fundo y(x) = d exp(−2x²/w₀²), w₀ = raio 1/e² (snakenborg2004)."""
    w0 = largura_1e2 / 2
    (X, Y), dx = _grade(4 * w0, d, n, 1.0)
    prof = d * np.exp(-2 * X ** 2 / w0 ** 2)
    return Y <= prof, dx


def perfil_fresa_esferica(w, h, r_ponta, n=60):
    """Fresa de ponta esférica: cantos do fundo com raio r_ponta."""
    (X, Y), dx = _grade(w, h, n, 1.0)
    m = (np.abs(X) <= w / 2) & (Y <= h)
    cx = w / 2 - r_ponta
    canto = (np.abs(X) > cx) & (Y < r_ponta) & ((np.abs(X) - cx) ** 2 + (Y - r_ponta) ** 2 > r_ponta ** 2)
    return m & ~canto, dx


def fator_perfil(mascara, dx, w_nom, h_nom) -> dict:
    """R(perfil real)/R(retângulo nominal) — entra como ``fator_secao`` no canal da rede."""
    num = hid.R_secao_numerica(mascara, dx, 1.0, 1.0)
    ret = hid.R_retangular(1.0, w_nom, h_nom, 1.0)
    return {"fator": num["R"] / ret, "area": num["area"], "area_nom": w_nom * h_nom, "campo": num["campo"]}


# ══ laser de CO₂ ═════════════════════════════════════════════════════════

def laser_profundidade(P_W, v_mm_s, w0_um, absorcao=Entrada("η absorção", 0.9, 0.05, "", "normal", "snakenborg2004"),
                       rho=1190.0, H=Entrada("H ablação PMMA", 2.0e6, 0.4e6, "J/kg", "normal", "snakenborg2004")):
    """Balanço de energia (snakenborg2004): área removida A = η P / (v ρ H); para perfil
    gaussiano A = d w₀ √(π/2) ⇒ d = η P / (v ρ H w₀ √(π/2)). H é a entalpia efetiva de remoção
    (aquecimento + despolimerização + vaporização); calibre com um corte de teste."""
    from ..nucleo.incerteza import Incerto
    eta, Hh = Incerto.de(absorcao), Incerto.de(H)
    v = v_mm_s * 1e-3
    w0 = w0_um * 1e-6
    d = eta * P_W / (v * rho * Hh * w0 * math.sqrt(math.pi / 2))
    return d * 1e6   # µm (Incerto)


# ══ fotopolimerização (SLA/DLP) ══════════════════════════════════════════

def sobrecura_canal(h_canal, camada, Dp, Ec, E0, n_camadas_teto=8):
    """Perda de altura de canal fechado impresso (jacobs1992; gong2017).

    A camada do teto i (i = 1 junto ao canal) recebe E0 na sua face superior; a dose dentro do
    canal, a uma distância z abaixo do teto, soma a luz de todas as camadas de teto:
        E(z) = Σᵢ E0 exp(−(z + (i−1)·Δz) / D_p)
    O líquido cura onde E(z) ≥ E_c. Devolve a altura efetiva do canal (µm)."""
    def dose(z):
        return sum(E0 * math.exp(-(z + (i - 1) * camada) / Dp) for i in range(1, n_camadas_teto + 1))
    # E(z) é decrescente: a fronteira curado/líquido é a raiz de E(z) = E_c (bisseção, erro < 1 nm)
    if dose(0.0) < Ec:
        perda = 0.0
    elif dose(h_canal) >= Ec:
        perda = h_canal
    else:
        a, b = 0.0, h_canal
        for _ in range(60):
            m = (a + b) / 2
            a, b = (m, b) if dose(m) >= Ec else (a, m)
        perda = (a + b) / 2
    return {"h_efetiva": max(0.0, h_canal - perda), "perda": perda,
            "Cd_uma_camada": Dp * math.log(E0 / Ec) if E0 > Ec else 0.0}


def quantizar(valor_um, pixel_um):
    """Cota encaixada na grade do pixel (DLP/MSLA): n·pixel mais próximo, com erro de quantização
    uniforme ±pixel/2 (σ = pixel/√12)."""
    if pixel_um <= 0:
        return valor_um, 0.0
    n = max(1, round(valor_um / pixel_um))
    return n * pixel_um, pixel_um / 12 ** 0.5


# ══ fresagem ═════════════════════════════════════════════════════════════

def tempo_fresagem(comprimento_caminho_um, profundidade_um, passo_z_um, avanco_mm_min, n_mergulhos=1, t_mergulho_s=3):
    """Tempo de usinagem ≈ passes × comprimento / avanço + mergulhos (estimativa de CAM)."""
    passes = max(1, math.ceil(profundidade_um / passo_z_um))
    t = passes * comprimento_caminho_um * 1e-3 / avanco_mm_min * 60 + n_mergulhos * passes * t_mergulho_s
    return {"passes": passes, "tempo_s": t}


# ══ corrosão úmida ═══════════════════════════════════════════════════════

def corrosao_tempo(d_alvo_um, taxa_um_min, u_taxa_rel=0.05):
    t = d_alvo_um / taxa_um_min
    return Entrada("tempo de corrosão", t, t * u_taxa_rel, "min", "normal", "madou2011")


# ══ fator de perfil por processo (liga a fabricação à rede) ══════════════
from functools import lru_cache


@lru_cache(maxsize=512)
def fator_processo(processo: str, w_um: float, h_um: float, sla=(50.0, 10.0, 30.0, 25.0)) -> dict:
    """R(seção que o processo produz)/R(retângulo w × h de projeto).

    * corrosão úmida: w de projeto = largura do topo; máscara = w − 2h (perfil em D);
    * laser: perfil gaussiano de largura 1/e² = w e profundidade h;
    * SLA: altura efetiva após a sobrecura do teto (Jacobs), parâmetros (D_p µm, E_c, E_0, camada µm);
    * demais: retangular (fator 1)."""
    if processo == "corrosao_umida":
        wm = max(0.0, w_um - 2 * h_um)
        m, dx = perfil_D(wm, h_um, 50)
        r = fator_perfil(m, dx, w_um, h_um)
        return {"fator": r["fator"], "nota": f"perfil em D (máscara {wm:.3g} µm)"}
    if processo == "laser_co2":
        m, dx = perfil_gaussiano(w_um, h_um, 70)
        r = fator_perfil(m, dx, w_um, h_um)
        return {"fator": r["fator"], "nota": "perfil gaussiano"}
    if processo == "impressao_sla":
        Dp, Ec, E0, cam = sla
        sc = sobrecura_canal(h_um, cam, Dp, Ec, E0)
        he = max(sc["h_efetiva"], 0.02 * h_um)
        f = hid.R_retangular(1.0, w_um, he, 1.0) / hid.R_retangular(1.0, w_um, h_um, 1.0)
        return {"fator": f, "nota": f"altura efetiva {he:.3g} µm (sobrecura {sc['perda']:.3g} µm)"}
    return {"fator": 1.0, "nota": "retangular"}
