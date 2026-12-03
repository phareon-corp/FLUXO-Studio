"""Fenômenos de microescala: adimensionais, gotas, transporte, gases, eletrocinética,
capilaridade, partículas, térmico e estrutura do canal.

Cada função documenta a equação, a hipótese e a referência (chave em
:mod:`fluxo_studio.dados.referencias`). Todas aceitam float, Incerto ou ndarray.
"""
from __future__ import annotations

import math

import numpy as np

from ..nucleo import incerteza as inc

KB = 1.380649e-23        # J/K (exato)
E_CARGA = 1.602176634e-19  # C (exato)
EPS0 = 8.8541878128e-12  # F/m
NA = 6.02214076e23

# ══ adimensionais ════════════════════════════════════════════════════════

def reynolds(rho, U, L, mu):
    """Re = ρUL/μ — inércia/viscosidade. Stokes vale para Re ≲ 1 (squires2005)."""
    return rho * U * L / mu


def capilar(mu, U, gamma):
    """Ca = μU/γ — viscosidade/tensão superficial (squires2005)."""
    return mu * U / gamma


def weber(rho, U, L, gamma):
    return rho * U ** 2 * L / gamma


def peclet(U, L, D):
    """Pe = UL/D — advecção/difusão (squires2005)."""
    return U * L / D


def bond(drho, g, L, gamma):
    return drho * g * L ** 2 / gamma


def knudsen(livre_caminho, L):
    """Kn = λ/L; contínuo Kn < 10⁻³, deslizamento 10⁻³–10⁻¹, transição 10⁻¹–10, molecular > 10 (karniadakis2005)."""
    return livre_caminho / L


def dean(Re, Dh, raio_curva):
    """De = Re √(D_h / 2R_c) (dicarlo2009; kuntaegowdanahalli2009)."""
    return Re * inc.sqrt(Dh / (2 * raio_curva))


def regime_knudsen(Kn: float) -> str:
    Kn = inc.nominal(Kn)
    if Kn < 1e-3: return "contínuo"
    if Kn < 0.1: return "deslizamento"
    if Kn < 10: return "transição"
    return "molecular livre"


# ══ gotas — junção T ═════════════════════════════════════════════════════
CA_SQUEEZING = 0.015   # transição squeezing → dripping (demenech2008)


def gota_T_squeezing(Qd, Qc, w, alfa=1.0):
    """Comprimento do tampão no regime squeezing: L/w = 1 + α Qd/Qc (garstecki2006).

    α é da ordem de 1 e depende da geometria (largura do canal de entrada da fase
    dispersa e altura); o padrão α = 1 ± 0,3 cobre os dados de Garstecki 2006.
    """
    return w * (1 + alfa * Qd / Qc)


def volume_tampao(L, w, h):
    """V ≈ w h (L − w/2) + π w² h / 4: corpo retangular e duas calotas semicirculares no plano
    (tampão 2-D, sem o filme lubrificante dos cantos — aproximação de ordem w/L)."""
    return w * h * (L - w / 2) + math.pi * w ** 2 * h / 4


def frequencia_gotas(Qd, V):
    return Qd / V


# ══ transporte de massa ══════════════════════════════════════════════════

def stokes_einstein(T_K, mu, raio):
    """D = k_B T / (6 π μ a) — esfera rígida, sem parede (kirby2010)."""
    return KB * T_K / (6 * math.pi * mu * raio)


def comprimento_mistura_difusiva(U, w, D):
    """L_mix ≈ Pe·w = U w²/D: distância para difundir pela largura (squires2005, §IV)."""
    return U * w ** 2 / D


def comprimento_mistura_sh(U, w, D, lambda_ciclo):
    """Misturador de espinha de peixe (SHM): L_mix ≈ λ ln(Pe) (stroock2002) —
    o crescimento logarítmico com Pe é o resultado do artigo; λ é o comprimento de um ciclo."""
    return lambda_ciclo * inc.log(peclet(U, w, D))


def taylor_aris_fenda(D, U, h):
    """Placas paralelas (h = altura): D_eff = D (1 + Pe²/210), Pe = U h / D (taylor1953)."""
    return D * (1 + (U * h / D) ** 2 / 210)


def taylor_aris_tubo(D, U, a):
    """Tubo circular raio a: D_eff = D (1 + Pe²/48), Pe = U a / D (taylor1953)."""
    return D * (1 + (U * a / D) ** 2 / 48)


# ══ gases ════════════════════════════════════════════════════════════════

def gas_deslizamento_vazao_massica(h, w, L, mu, R_esp, T, p_ent, p_sai, Kn_sai, sigma=1.0):
    """Arkilic, Schmidt & Breuer (1997), eq. (14), canal longo e raso (h ≪ w):

        ṁ = h³ w p_o² / (24 μ R T L) · [Π² − 1 + 12 (2−σ)/σ Kn_o (Π − 1)],  Π = p_i/p_o

    σ = coeficiente de acomodação tangencial (TMAC, ≈ 0,8–1).
    O primeiro termo é o escoamento compressível sem deslizamento; o segundo, a correção de Maxwell.
    """
    Pi = p_ent / p_sai
    return h ** 3 * w * p_sai ** 2 / (24 * mu * R_esp * T * L) * (Pi ** 2 - 1 + 12 * (2 - sigma) / sigma * Kn_sai * (Pi - 1))


# ══ eletrocinética ═══════════════════════════════════════════════════════

def eof_velocidade(eps_r, zeta, E, mu):
    """Helmholtz–Smoluchowski: u = −ε ζ E / μ — camada de Debye fina (λ_D ≪ h) (kirby2010)."""
    return -eps_r * EPS0 * zeta * E / mu


def debye(eps_r, T_K, c_molar):
    """λ_D = √(ε k_B T / (2 n e²)) para eletrólito 1:1, n = 1000·c·N_A (kirby2010)."""
    n = c_molar * 1000 * NA
    return inc.sqrt(eps_r * EPS0 * KB * T_K / (2 * n * E_CARGA ** 2))


def joule_potencia_volumetrica(sigma_el, E):
    """q''' = σ E² (erickson2003)."""
    return sigma_el * E ** 2


def joule_elevacao_temperatura(sigma_el, E, w, h, t_parede, k_parede):
    """Estimativa 1-D: calor gerado no canal (σE²·w·h por metro) sai pela parede de espessura t
    através de largura ≈ w: ΔT ≈ σ E² h t / k (erickson2003 mostra ser a parede de PDMS que domina)."""
    return sigma_el * E ** 2 * h * t_parede / k_parede


# ══ capilaridade ═════════════════════════════════════════════════════════

def pressao_capilar_retangular(gamma, w, h, th_topo, th_fundo, th_lados):
    """Δp = −γ [(cos θ_t + cos θ_b)/h + 2 cos θ_l / w] (olanrewaju2018). Ângulos em graus;
    Δp > 0 significa que o menisco puxa o líquido (enchimento espontâneo)."""
    c = lambda d: inc.cos(d * math.pi / 180)
    return gamma * ((c(th_topo) + c(th_fundo)) / h + 2 * c(th_lados) / w)


def washburn_tempo(L, dp_cap, R_por_metro, area):
    """Enchimento a pressão capilar constante: dL/dt = Δp/(R' L A) ⇒ t = R' A L² / (2 Δp)
    (washburn1921 generalizado para seção qualquer com R' = R/L)."""
    return R_por_metro * area * L ** 2 / (2 * dp_cap)


# ══ partículas ═══════════════════════════════════════════════════════════

def reynolds_particula(Re_canal, a, Dh):
    """R_p = Re (a/D_h)² (dicarlo2009)."""
    return Re_canal * (a / Dh) ** 2


def focaliza_inercial(a, Dh) -> bool:
    """Critério de Di Carlo (2009): focalização inercial exige a/D_h ≳ 0,07."""
    return inc.nominal(a) / inc.nominal(Dh) >= 0.07


def dld_diametro_critico(G, epsilon):
    """Regra empírica de Davis: D_c = 1,4 G ε^0,48 (mcgrath2014). ε = 1/N (fração de deslocamento da fileira)."""
    return 1.4 * G * epsilon ** 0.48


# ══ térmico ══════════════════════════════════════════════════════════════

def nusselt_retangular_T(aspecto):
    """Nu (parede a T constante) totalmente desenvolvido em duto retangular,
    α = menor/maior lado (shah1978):
    Nu_T = 7,541 (1 − 2,610α + 4,970α² − 5,119α³ + 2,702α⁴ − 0,548α⁵)."""
    a = aspecto
    return 7.541 * (1 - 2.610 * a + 4.970 * a ** 2 - 5.119 * a ** 3 + 2.702 * a ** 4 - 0.548 * a ** 5)


def comprimento_entrada_termica(Re, Pr, Dh):
    """L_t ≈ 0,05 Re Pr D_h (shah1978)."""
    return 0.05 * Re * Pr * Dh


# ══ estrutura do canal (teto deformável) ═════════════════════════════════

def rigidez_placa(E, t, nu):
    """B = E t³ / [12 (1 − ν²)] (timoshenko1959)."""
    return E * t ** 3 / (12 * (1 - nu ** 2))


def deflexao_maxima_teto(p, w, B):
    """u_max = w⁴ p / (384 B) — viga engastada nos dois lados (christov2018, eq. 3.8b)."""
    return w ** 4 * p / (384 * B)


KAPPA_MINDLIN = 5 / 6   # fator de correção de cisalhamento usual (Mindlin); shidhore2017 testa κ = 1


def coef_complacencia(w, h0, E, nu, t, kappa=KAPPA_MINDLIN):
    """Coeficientes (c1, c2, c3) da relação vazão × pressão de teto deformável,
    Shidhore & Christov (2017), eqs. (17)–(20) — placa de Mindlin (vale para t/w fino e espesso):

        q (ℓ − z) 12μ/(h₀³ w) = F(p) = p [1 + c1 p + c2 p² + c3 p³]
        c1 = (1/480 + f1) K,  c2 = (1/362 880 + f2) K²,  c3 = (1/664 215 552 + f3) K³,  K = w⁴/(B h₀)

    Para t/w → 0 recupera Christov et al. (2018), eq. (4.2): c1 = k/20 com k = w⁴/(24 B h₀)."""
    B = rigidez_placa(E, t, nu)
    K = w ** 4 / (B * h0)
    r = t / w
    km = kappa * (1 - nu)
    f1 = r ** 2 / (48 * km)
    f2 = r ** 2 / (20160 * km) + r ** 4 / (4320 * km ** 2)
    f3 = r ** 2 / (25546752 * km) + r ** 4 / (2903040 * km ** 2) + r ** 6 / (967680 * km ** 3)
    return ((1 / 480 + f1) * K, (1 / 362880 + f2) * K ** 2, (1 / 664215552 + f3) * K ** 3)


def F_complacente(p, c):
    """F(p) = p + c1 p² + c2 p³ + c3 p⁴ — vazão q = G₀ [F(p_ent) − F(p_sai)]."""
    c1, c2, c3 = c
    return p + c1 * p ** 2 + c2 * p ** 3 + c3 * p ** 4


def dF_complacente(p, c):
    c1, c2, c3 = c
    return 1 + 2 * c1 * p + 3 * c2 * p ** 2 + 4 * c3 * p ** 3


def deflexao_maxima_mindlin(p, w, E, nu, t, kappa=KAPPA_MINDLIN):
    """u_max = (w⁴ p / 384 B)[1 + 8 (t/w)² / (κ(1−ν))] (shidhore2017, eq. 15)."""
    B = rigidez_placa(E, t, nu)
    return w ** 4 * p / (384 * B) * (1 + 8 * (t / w) ** 2 / (kappa * (1 - nu)))


def tensao_flexao_teto(p, w, t):
    """Tensão máxima de flexão no engaste, viga engastada sob carga uniforme:
    σ = p w² / (2 t²) (timoshenko1959). Conservador para teto espesso (t ≳ w/2)."""
    return p * w ** 2 / (2 * t ** 2)
