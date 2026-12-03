"""Biblioteca de materiais de chip.

Cada propriedade é uma :class:`Entrada` (valor, incerteza-padrão, distribuição e
fonte). Faixas publicadas sem desvio viram distribuição retangular com
semi-largura igual à metade da faixa (JCGM 100, §4.3.7).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..nucleo.incerteza import Entrada


def faixa(nome, a, b, un, fonte):
    """Faixa [a, b] → retangular centrada, u = (b − a)/√12."""
    return Entrada(nome, (a + b) / 2, (b - a) / 12 ** 0.5, un, "retangular", fonte)


def ponto(nome, v, u, un, fonte):
    return Entrada(nome, v, u, un, "normal", fonte)


@dataclass
class Material:
    chave: str
    nome: str
    classe: str                     # elastomero | vidro | semicondutor | termoplastico | resina
    E: Entrada                      # módulo de Young, Pa
    nu: Entrada                     # coeficiente de Poisson
    resistencia: Entrada            # tensão de ruptura à tração, Pa
    rho: float                      # kg/m³
    k_termica: Entrada              # W/(m·K)
    alfa_termica: Entrada           # 1/K
    angulo_agua: Entrada            # graus (superfície nativa)
    zeta: Entrada | None = None     # V (pH ≈ 7)
    perm_O2: Entrada | None = None  # Barrer
    T_max: float = 80.0             # °C de uso contínuo
    transparente: bool = True
    processos: tuple[str, ...] = ()
    notas: list[str] = field(default_factory=list)

    def propriedades(self) -> list[Entrada]:
        return [p for p in (self.E, self.nu, self.resistencia, self.k_termica, self.alfa_termica,
                            self.angulo_agua, self.zeta, self.perm_O2) if p is not None]


# ── PDMS: módulo e resistência em função da cura (Johnston et al. 2014, tabela 5) ──
_JOHNSTON_T = np.array([25, 100, 125, 150, 200.0])
_JOHNSTON_E = np.array([1.32, 2.05, 2.46, 2.59, 2.97]) * 1e6
_JOHNSTON_uE = np.array([0.07, 0.12, 0.16, 0.08, 0.04]) * 1e6
_JOHNSTON_UTS = np.array([5.13, 6.25, 7.65, 5.24, 3.51]) * 1e6
_JOHNSTON_uUTS = np.array([0.55, 0.84, 0.27, 0.82, 1.11]) * 1e6


def pdms_E(T_cura_C: float) -> Entrada:
    """E(T_cura) por interpolação linear da tabela de Johnston 2014 (25–200 °C).

    A incerteza soma o desvio do ensaio e a variação lote a lote/razão de mistura,
    que o artigo não cobre — 8 % adicional, em quadratura (estimativa do programa).
    """
    T = float(np.clip(T_cura_C, 25, 200))
    E = float(np.interp(T, _JOHNSTON_T, _JOHNSTON_E))
    uE = float(np.interp(T, _JOHNSTON_T, _JOHNSTON_uE))
    u = (uE ** 2 + (0.08 * E) ** 2) ** 0.5
    return Entrada(f"E PDMS (cura {T:.0f} °C)", E, u, "Pa", "normal", "johnston2014")


def pdms_resistencia(T_cura_C: float) -> Entrada:
    T = float(np.clip(T_cura_C, 25, 200))
    return Entrada(f"σ_rup PDMS (cura {T:.0f} °C)", float(np.interp(T, _JOHNSTON_T, _JOHNSTON_UTS)),
                   float(np.interp(T, _JOHNSTON_T, _JOHNSTON_uUTS)), "Pa", "normal", "johnston2014")


def pdms(T_cura_C: float = 65.0) -> Material:
    return Material(
        "pdms", "PDMS Sylgard 184 (10:1)", "elastomero",
        pdms_E(T_cura_C), faixa("ν PDMS", 0.45, 0.5, "", "shidhore2017"), pdms_resistencia(T_cura_C),
        1030, faixa("k PDMS", 0.15, 0.27, "W/(m·K)", "fabricante"),
        ponto("α PDMS", 3.1e-4, 0.3e-4, "1/K", "fabricante"),
        ponto("θ água/PDMS", 108, 4, "°", "fabricante"),
        faixa("ζ PDMS", -0.110, -0.040, "V", "kirby2004"),
        ponto("P_O₂ PDMS", 732.7, 50, "Barrer", "sonstevold2023"),
        150, True, ("litografia_macia",),
        ["Hidrofóbico nativo; o plasma de O₂ deixa θ < 30° por algumas horas (recuperação hidrofóbica).",
         "Absorve moléculas pequenas hidrofóbicas e incha com solventes apolares (Lee et al. 2003).",
         "Moldes impressos em SLA lixiviam para o PDMS (Ferraz et al. 2020).",
         "Abaixo de ~200 µm de espessura o módulo passa a depender da dimensão (Johnston 2014)."])


MATERIAIS: dict[str, Material] = {
    "pdms": pdms(65.0),
    "borosilicato": Material(
        "borosilicato", "Vidro borossilicato (tipo Borofloat 33)", "vidro",
        ponto("E borossilicato", 64e9, 2e9, "Pa", "fabricante"), ponto("ν borossilicato", 0.20, 0.01, "", "fabricante"),
        faixa("σ_rup vidro (flexão)", 25e6, 60e6, "Pa", "fabricante"), 2230,
        ponto("k borossilicato", 1.2, 0.05, "W/(m·K)", "fabricante"), ponto("α borossilicato", 3.25e-6, 0.1e-6, "1/K", "fabricante"),
        faixa("θ água/vidro", 20, 45, "°", "fabricante"), faixa("ζ vidro", -0.100, -0.060, "V", "kirby2010"),
        ponto("P_O₂ vidro", 0.0, 0.0, "Barrer", "fabricante"), 450, True, ("corrosao_umida",),
        ["Corrosão em HF é isotrópica: perfil em D, largura do topo = abertura da máscara + 2 × profundidade."]),
    "silicio": Material(
        "silicio", "Silício monocristalino", "semicondutor",
        faixa("E silício", 130e9, 169e9, "Pa", "madou2011"), faixa("ν silício", 0.22, 0.28, "", "madou2011"),
        faixa("σ_rup silício", 1e9, 7e9, "Pa", "madou2011"), 2329,
        ponto("k silício", 148, 5, "W/(m·K)", "crc"), ponto("α silício", 2.6e-6, 0.1e-6, "1/K", "crc"),
        faixa("θ água/Si (óxido nativo)", 20, 50, "°", "madou2011"), None, None, 600, False, ("drie",),
        ["Anisotrópico: o E isotrópico é aproximação; use a direção cristalina em análise estrutural fina.",
         "Opaco no visível; feche com vidro por colagem anódica para observação."]),
    "pmma": Material(
        "pmma", "PMMA (acrílico)", "termoplastico",
        ponto("E PMMA", 3.1e9, 0.3e9, "Pa", "fabricante"), ponto("ν PMMA", 0.37, 0.02, "", "fabricante"),
        faixa("σ_rup PMMA", 48e6, 76e6, "Pa", "fabricante"), 1190,
        ponto("k PMMA", 0.19, 0.01, "W/(m·K)", "fabricante"), ponto("α PMMA", 7.0e-5, 0.5e-5, "1/K", "fabricante"),
        faixa("θ água/PMMA", 65, 78, "°", "fabricante"), ponto("ζ PMMA", -0.040, 0.010, "V", "kirby2004"),
        ponto("P_O₂ PMMA", 0.1, 0.05, "Barrer", "fabricante"), 85, True, ("fresagem", "laser_co2", "estampagem"),
        ["Tg ≈ 105 °C: colagem térmica em 100–110 °C.", "Trinca com etanol/IPA sob tensão residual (corte a laser)."]),
    "coc": Material(
        "coc", "COC (copolímero de olefina cíclica)", "termoplastico",
        ponto("E COC", 3.2e9, 0.3e9, "Pa", "fabricante"), ponto("ν COC", 0.35, 0.02, "", "fabricante"),
        faixa("σ_rup COC", 46e6, 63e6, "Pa", "fabricante"), 1020,
        ponto("k COC", 0.14, 0.02, "W/(m·K)", "fabricante"), ponto("α COC", 6.0e-5, 0.5e-5, "1/K", "fabricante"),
        faixa("θ água/COC", 85, 95, "°", "fabricante"), ponto("ζ COC", -0.020, 0.010, "V", "kirby2004"),
        ponto("P_O₂ COC", 0.5, 0.3, "Barrer", "fabricante"), 120, True, ("fresagem", "estampagem", "injecao"),
        ["Baixíssima absorção de água e de moléculas pequenas; bom para PCR e óptica UV."]),
    "pc": Material(
        "pc", "Policarbonato", "termoplastico",
        ponto("E PC", 2.4e9, 0.2e9, "Pa", "fabricante"), ponto("ν PC", 0.37, 0.02, "", "fabricante"),
        faixa("σ_rup PC", 55e6, 75e6, "Pa", "fabricante"), 1200,
        ponto("k PC", 0.20, 0.01, "W/(m·K)", "fabricante"), ponto("α PC", 6.5e-5, 0.5e-5, "1/K", "fabricante"),
        faixa("θ água/PC", 75, 85, "°", "fabricante"), ponto("ζ PC", -0.030, 0.010, "V", "kirby2004"),
        ponto("P_O₂ PC", 1.0, 0.2, "Barrer", "sonstevold2023"), 120, True, ("fresagem", "estampagem", "injecao", "laser_co2"),
        ["Tg ≈ 145 °C; aguenta autoclave melhor que o PMMA."]),
    "pmp": Material(
        "pmp", "PMP (polimetilpenteno)", "termoplastico",
        faixa("E PMP", 1.1e9, 1.9e9, "Pa", "fabricante"), ponto("ν PMP", 0.40, 0.03, "", "fabricante"),
        faixa("σ_rup PMP", 20e6, 28e6, "Pa", "fabricante"), 835,
        ponto("k PMP", 0.17, 0.02, "W/(m·K)", "fabricante"), ponto("α PMP", 1.17e-4, 0.1e-4, "1/K", "fabricante"),
        faixa("θ água/PMP", 95, 105, "°", "fabricante"), None,
        ponto("P_O₂ PMP", 31.2, 3, "Barrer", "sonstevold2023"), 120, True, ("fresagem", "estampagem", "injecao"),
        ["Termoplástico permeável a O₂ (≈ 1/23 do PDMS) sem absorver moléculas pequenas (Sønstevold 2023)."]),
    "resina_sla": Material(
        "resina_sla", "Resina fotopolimérica (SLA/DLP, padrão transparente)", "resina",
        faixa("E resina", 1.6e9, 2.8e9, "Pa", "fabricante"), ponto("ν resina", 0.38, 0.03, "", "fabricante"),
        faixa("σ_rup resina", 40e6, 65e6, "Pa", "fabricante"), 1180,
        ponto("k resina", 0.20, 0.03, "W/(m·K)", "fabricante"), faixa("α resina", 6e-5, 1.2e-4, "1/K", "fabricante"),
        faixa("θ água/resina", 60, 80, "°", "fabricante"), None, None, 60, True, ("impressao_sla",),
        ["Citotoxicidade de resinas comerciais: lavar e pós-curar (Ferraz et al. 2020).",
         "Propriedades variam com pós-cura e envelhecimento; medir o lote."]),
}

# ── Compatibilidade com solventes: razão de inchamento S = D/D₀ do PDMS ──
# Valores da tabela de Lee, Park & Whitesides (2003) — citados de memória, conferir no original (pendente).
INCHAMENTO_PDMS: dict[str, float] = {
    "água": 1.00, "DMSO": 1.00, "metanol": 1.02, "etanol": 1.04, "acetona": 1.06, "IPA": 1.09,
    "acetato de etila": 1.18, "diclorometano": 1.22, "tolueno": 1.31, "hexano": 1.35,
    "éter dietílico": 1.38, "THF": 1.38, "clorofórmio": 1.39,
}


def compatibilidade_pdms(solvente: str) -> tuple[str, str]:
    """Classificação de Lee et al. 2003: S ≤ 1,1 compatível; 1,1–1,2 atenção; > 1,2 incompatível."""
    S = INCHAMENTO_PDMS.get(solvente)
    if S is None:
        return "desconhecido", "sem dado de inchamento"
    if S <= 1.10:
        return "ok", f"S = {S:.2f}: incha pouco"
    if S <= 1.20:
        return "atencao", f"S = {S:.2f}: incha; geometria muda em horas"
    return "incompativel", f"S = {S:.2f}: incha muito, canais deformam e colagem falha"
