"""Biblioteca de fluidos: cada propriedade é uma :class:`Entrada` com incerteza e fonte.

Convenção: SI em tudo (Pa·s, kg/m³, N/m, m²/s, K).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..nucleo.incerteza import Entrada

R_UNIV = 8.314462618  # J/(mol·K), exato (SI 2019)


@dataclass
class Liquido:
    chave: str
    nome: str
    viscosidade: Entrada          # μ a 20 °C, Pa·s
    densidade: Entrada            # kg/m³
    tensao_ar: Entrada            # γ com o ar, N/m
    permissividade_rel: float = 80.0
    condutividade_termica: float = 0.6   # W/(m·K)
    calor_especifico: float = 4180.0     # J/(kg·K)
    reologia: dict = field(default_factory=dict)  # modelo não newtoniano, se houver
    notas: str = ""

    def mu(self, T_C: float = 20.0) -> Entrada:
        """Viscosidade na temperatura pedida (só a água tem correlação térmica)."""
        if self.chave == "agua":
            return Entrada("μ água", mu_agua(T_C), 0.025 * mu_agua(T_C), "Pa·s", fonte="crc")
        return self.viscosidade


def mu_agua(T_C: float) -> float:
    """Correlação de Vogel para a água, μ = A·10^(B/(T−C)); erro ≲ 2,5 % de 0 a 100 °C (CRC)."""
    T = T_C + 273.15
    return 2.414e-5 * 10 ** (247.8 / (T - 140.0))


def _e(nome, v, u, un, fonte, dist="normal"):
    return Entrada(nome, v, u, un, dist, fonte)


LIQUIDOS: dict[str, Liquido] = {
    "agua": Liquido("agua", "Água (DI)", _e("μ água", 1.002e-3, 2.5e-5, "Pa·s", "crc"),
                    _e("ρ água", 998.2, 0.5, "kg/m³", "crc"), _e("γ água–ar", 0.0728, 0.0005, "N/m", "crc"),
                    80.1, 0.598, 4182),
    "pbs": Liquido("pbs", "Tampão PBS 1×", _e("μ PBS", 1.02e-3, 5e-5, "Pa·s", "crc"),
                   _e("ρ PBS", 1005, 3, "kg/m³", "crc"), _e("γ PBS–ar", 0.072, 0.001, "N/m", "crc"),
                   notas="Condutividade elétrica ≈ 1,5 S/m; aquecimento Joule relevante em eletrocinética."),
    "glicerol50": Liquido("glicerol50", "Glicerol 50 % (m/m) em água", _e("μ glic50", 6.0e-3, 0.3e-3, "Pa·s", "crc"),
                          _e("ρ glic50", 1126, 2, "kg/m³", "crc"), _e("γ glic50–ar", 0.0695, 0.001, "N/m", "crc"), 64),
    "glicerol": Liquido("glicerol", "Glicerol puro", _e("μ glicerol", 1.41, 0.05, "Pa·s", "crc"),
                        _e("ρ glicerol", 1261, 2, "kg/m³", "crc"), _e("γ glicerol–ar", 0.0634, 0.001, "N/m", "crc"), 42.5),
    "oleo_mineral": Liquido("oleo_mineral", "Óleo mineral leve", _e("μ óleo mineral", 27e-3, 4e-3, "Pa·s", "fabricante"),
                            _e("ρ óleo mineral", 840, 10, "kg/m³", "fabricante"), _e("γ óleo–ar", 0.030, 0.002, "N/m", "fabricante"), 2.1,
                            notas="Viscosidade varia muito entre lotes e graus; medir antes de projetar geradores de gotas."),
    "hfe7500": Liquido("hfe7500", "HFE-7500 (óleo fluorado)", _e("μ HFE-7500", 1.24e-3, 0.05e-3, "Pa·s", "fabricante"),
                       _e("ρ HFE-7500", 1614, 5, "kg/m³", "fabricante"), _e("γ HFE–ar", 0.0162, 0.0005, "N/m", "fabricante"), 5.8,
                       notas="Padrão em gotas para biologia; não incha o PDMS."),
    "silicone50": Liquido("silicone50", "Óleo de silicone 50 cSt", _e("μ silicone", 48e-3, 2e-3, "Pa·s", "fabricante"),
                          _e("ρ silicone", 960, 3, "kg/m³", "fabricante"), _e("γ silicone–ar", 0.0208, 0.0005, "N/m", "fabricante"), 2.7,
                          notas="Incha o PDMS (mesma química); preferir canais de vidro ou termoplástico."),
    "sangue": Liquido("sangue", "Sangue total (Ht ≈ 45 %)", _e("μ∞ sangue", 3.45e-3, 0.3e-3, "Pa·s", "crc"),
                      _e("ρ sangue", 1060, 5, "kg/m³", "crc"), _e("γ sangue–ar", 0.056, 0.003, "N/m", "crc"),
                      reologia={"modelo": "carreau", "mu0": 0.056, "mu_inf": 3.45e-3, "lambda": 3.313, "n": 0.3568},
                      notas="Carreau com os parâmetros de Cho & Kensey (1991); vale para cisalhamento > ~1 s⁻¹, sem efeito Fåhræus."),
}

# Tensões interfaciais líquido–líquido (N/m) — fortemente dependentes de surfactante.
TENSAO_INTERFACIAL: dict[tuple[str, str], Entrada] = {
    ("agua", "oleo_mineral"): _e("γ água–óleo mineral", 0.045, 0.008, "N/m", "crc"),
    ("agua", "hfe7500"): _e("γ água–HFE (2 % surfactante)", 0.004, 0.0015, "N/m", "fabricante"),
    ("agua", "silicone50"): _e("γ água–silicone", 0.038, 0.004, "N/m", "crc"),
    ("pbs", "hfe7500"): _e("γ PBS–HFE (2 % surfactante)", 0.004, 0.0015, "N/m", "fabricante"),
}


def tensao_interfacial(a: str, b: str) -> Entrada:
    if b == "ar":
        return LIQUIDOS[a].tensao_ar
    return TENSAO_INTERFACIAL.get((a, b)) or TENSAO_INTERFACIAL[(b, a)]


@dataclass
class Gas:
    chave: str
    nome: str
    massa_molar: float     # kg/mol
    mu_ref: float          # Pa·s em T_ref
    T_ref: float           # K
    sutherland: float      # K
    u_rel: float = 0.02
    diametro_cinetico: float = 3.7e-10  # m

    def mu(self, T_K: float) -> float:
        """Lei de Sutherland: μ = μ_ref (T/T_ref)^{3/2} (T_ref + S)/(T + S)."""
        return self.mu_ref * (T_K / self.T_ref) ** 1.5 * (self.T_ref + self.sutherland) / (T_K + self.sutherland)

    def R_esp(self) -> float:
        return R_UNIV / self.massa_molar

    def livre_caminho(self, p: float, T_K: float) -> float:
        """λ = (μ/p)·√(π R T / 2) — definição de Maxwell usada por Arkilic et al. (1997)."""
        return self.mu(T_K) / p * math.sqrt(math.pi * self.R_esp() * T_K / 2)


GASES: dict[str, Gas] = {
    "ar": Gas("ar", "Ar seco", 0.028964, 1.716e-5, 273.15, 110.4),
    "n2": Gas("n2", "Nitrogênio", 0.028014, 1.663e-5, 273.15, 107.0),
    "o2": Gas("o2", "Oxigênio", 0.031999, 1.919e-5, 273.15, 139.0),
    "co2": Gas("co2", "Dióxido de carbono", 0.04401, 1.370e-5, 273.15, 222.0),
    "he": Gas("he", "Hélio", 0.0040026, 1.870e-5, 273.15, 79.4),
}
