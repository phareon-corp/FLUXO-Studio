"""Processos de fabricação de chips microfluídicos: regras de projeto e tolerâncias.

Cada número tem fonte. Faixas "típicas" de equipamento (que variam de máquina
para máquina) estão marcadas como ``fonte="tipico"`` e devem ser calibradas
no laboratório — o programa mostra isso no memorial.

Tolerâncias: σ (1 desvio-padrão). A parcela sistemática (comum a todo o
chip/camada: espessura do spin, sobre-exposição, desgaste da ferramenta) é
separada da aleatória (de canal para canal), porque as duas propagam de
forma diferente: a sistemática não desequilibra divisores simétricos, a
aleatória sim.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Processo:
    chave: str
    nome: str
    materiais: tuple[str, ...]          # corpo do chip
    tampa: tuple[str, ...]              # material de fechamento possível
    perfil: str                          # retangular | D | gaussiano | escalonado | arredondado_fundo
    min_largura: float                   # µm
    min_espaco: float                    # µm (parede entre canais)
    min_raio_interno: float              # µm (0 = canto vivo possível)
    max_aspecto: float                   # h/w máximo fabricável
    sigma_lat_sis: float                 # µm, viés lateral comum
    sigma_lat_ale: float                 # µm, aleatório por canal
    sigma_prof_rel: float                # fração da profundidade, comum à camada
    sigma_prof_abs: float                # µm, parcela absoluta
    retracao: tuple[float, float] = (0.0, 0.0)   # fração linear (mín, máx)
    colagem: str = ""
    resistencia_colagem: tuple[float, float] = (0.0, 0.0)  # Pa (faixa)
    furo_min: float = 500.0              # µm, diâmetro mínimo de furo de acesso
    borda_min: float = 1000.0            # µm, distância mínima de estrutura à borda do chip
    multicamada: bool = True             # aceita mais de uma profundidade
    grade: float = 0.0                   # µm (pixel/passo de máquina); 0 = contínua
    fontes: dict = field(default_factory=dict)
    observacoes: list[str] = field(default_factory=list)


PROCESSOS: dict[str, Processo] = {
    "litografia_macia": Processo(
        "litografia_macia", "Litografia macia — molde SU-8 + PDMS", ("pdms",), ("borosilicato", "pdms"),
        "retangular", 10, 10, 0, 10, 1.5, 1.0, 0.03, 0.5, (0.01, 0.02),
        "plasma de O₂ (PDMS–vidro / PDMS–PDMS)", (2.0e5, 6.0e5), 500, 3000, True, 0,
        {"min_largura": "tipico (máscara de filme ≈ 10 µm; cromo ≈ 2 µm)", "max_aspecto": "delamarche1997",
         "retracao": "lee2008", "resistencia_colagem": "eddings2008 (pendente — faixa a conferir)",
         "sigma_prof_rel": "tipico (uniformidade de spin)", "perfil": "madou2011"},
        ["Máscara de cromo permite ~2 µm; máscara de filme (transparência) ~10–20 µm.",
         "Cada profundidade é uma camada de SU-8 com alinhamento (σ ≈ 2 µm em alinhadora, ≈ 10 µm à mão).",
         "Teto de PDMS deforma sob pressão: o programa usa Shidhore & Christov (2017).",
         "Retração do PDMS na cura: 1–2 % linear; compense na máscara se o chip tiver muitos centímetros."]),
    "fresagem": Processo(
        "fresagem", "Microfresagem CNC (termoplástico)", ("pmma", "pc", "coc", "pmp"), ("pmma", "pc", "coc", "pmp"),
        "retangular", 50, 50, 25, 3, 3.0, 3.0, 0.0, 4.0, (0.0, 0.0),
        "térmica (próximo de T_g) ou assistida por solvente", (7.3e5, 8.9e5), 500, 2000, True, 0,
        {"min_largura": "guckenberger2015 (fresas de topo ≥ 50 µm)", "resistencia_colagem": "giri2022 (PMMA, 808 ± 80 kPa)",
         "min_raio_interno": "guckenberger2015 (raio da ferramenta)", "max_aspecto": "tipico (fresa ≈ 3 × D de corte)"},
        ["Todo canto interno sai com o raio da fresa; cantos vivos exigem outro processo.",
         "Rebarba na borda do canal: passe de acabamento ou vapor de solvente.",
         "Colagem assistida por solvente chega a 28,5 MPa em PMMA (giri2022), mas deforma canais rasos."]),
    "laser_co2": Processo(
        "laser_co2", "Corte/gravação a laser de CO₂ (PMMA)", ("pmma", "pc"), ("pmma", "pc"),
        "gaussiano", 100, 150, 50, 5, 10.0, 8.0, 0.08, 10.0, (0.0, 0.0),
        "térmica", (7.3e5, 8.9e5), 300, 2000, False, 0,
        {"perfil": "snakenborg2004", "min_largura": "snakenborg2004 (cintura do feixe)", "resistencia_colagem": "giri2022"},
        ["Perfil em V/gaussiano; a profundidade cresce com P/v (balanço de energia, snakenborg2004).",
         "Bordas com refusão (bulge) atrapalham a colagem: lixar ou recozer.",
         "Tensão residual: PMMA cortado a laser trinca com etanol/IPA — recozer a ~80 °C."]),
    "impressao_sla": Processo(
        "impressao_sla", "Impressão 3D por fotopolimerização (SLA/DLP/MSLA)", ("resina_sla",), ("resina_sla",),
        "escalonado", 300, 200, 0, 4, 10.0, 8.0, 0.0, 12.0, (0.0, 0.01),
        "monolítico (sem colagem)", (4.0e4, 2.0e6), 500, 1000, True, 50.0,
        {"min_largura": "tipico (impressora de mesa; gong2017 chega a 18 µm com resina própria)",
         "perfil": "jacobs1992", "resistencia_colagem": "su2020 (> 40 kPa em elastômero impresso) — rígidas suportam mais"},
        ["Canais fechados encolhem em Z pela sobrecura da camada do teto (Jacobs: C_d = D_p ln(E/E_c)).",
         "Geometria quantizada no pixel XY e na espessura de camada; o programa encaixa as cotas na grade.",
         "Resina não curada presa no canal: canais longos e finos precisam de drenagem/lavagem.",
         "Citotoxicidade de resinas comerciais (ferraz2020)."]),
    "corrosao_umida": Processo(
        "corrosao_umida", "Corrosão úmida isotrópica de vidro (HF)", ("borosilicato",), ("borosilicato",),
        "D", 5, 20, 0, 0.5, 1.0, 0.5, 0.03, 0.3, (0.0, 0.0),
        "fusão térmica ou colagem anódica", (1.0e6, 5.0e6), 500, 3000, True, 0,
        {"perfil": "madou2011", "max_aspecto": "madou2011 (isotrópico: h/w ≤ 1/2)"},
        ["Largura do topo = abertura da máscara + 2 × profundidade (perfil em D).",
         "Furos de acesso por broca diamantada ou jateamento (Ø ≥ 0,5 mm).",
         "Colagem por fusão exige superfícies muito limpas e planas; falha = bolhas de não colagem."]),
    "drie": Processo(
        "drie", "DRIE (processo Bosch) em silício", ("silicio",), ("borosilicato",),
        "retangular", 2, 2, 0, 20, 0.3, 0.2, 0.02, 0.2, (0.0, 0.0),
        "anódica (Si–vidro)", (5.0e6, 2.0e7), 300, 3000, True, 0,
        {"max_aspecto": "madou2011", "perfil": "madou2011"},
        ["Paredes verticais com ondulação (scalloping) de 0,1–0,3 µm.",
         "ARDE: frestas estreitas gravam mais devagar — profundidade não uniforme em larguras diferentes.",
         "Silício é opaco: a observação é pela tampa de vidro."]),
    "estampagem": Processo(
        "estampagem", "Estampagem a quente (hot embossing)", ("pmma", "pc", "coc"), ("pmma", "pc", "coc"),
        "retangular", 10, 20, 2, 2, 1.0, 0.5, 0.01, 0.3, (0.003, 0.007),
        "térmica ou solvente", (7.3e5, 8.9e5), 500, 2000, True, 0,
        {"retracao": "juang2022", "max_aspecto": "juang2022 (desmoldagem)"},
        ["Réplica de molde (Si, SU-8 ou metal); ângulo de saída ≥ 1° facilita a desmoldagem.",
         "Retração térmica 0,3–0,7 %: compense no molde."]),
    "injecao": Processo(
        "injecao", "Moldagem por injeção", ("pmma", "pc", "coc"), ("pmma", "pc", "coc"),
        "retangular", 20, 30, 5, 1.5, 2.0, 1.0, 0.01, 0.5, (0.004, 0.007),
        "térmica, solvente, laser ou adesivo", (7.3e5, 8.9e5), 500, 2000, True, 0,
        {"retracao": "juang2022", "max_aspecto": "juang2022"},
        ["Escala de produção; molde de aço/níquel caro — só depois do projeto validado.",
         "Paredes de espessura uniforme evitam empenamento; ângulo de saída ≥ 1°."]),
}
