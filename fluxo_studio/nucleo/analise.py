"""Orquestra a análise N0 de um chip e reúne tudo que o memorial e a interface mostram.

1. monta a rede com as incertezas de fabricação e de operação;
2. resolve (Newton) e propaga (GUM numérico + Monte Carlo de verificação, JCGM 101 §8);
3. analisa cada estrutura com as vazões locais;
4. roda o DRC geométrico e físico;
5. confere as hipóteses de cada modelo (validade) e diz quando subir de nível.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ..fabricacao import drc as drc_mod
from ..fisica import fenomenos as fen
from ..fisica import hidraulica as hid
from .incerteza import Incerto


@dataclass
class Hipotese:
    nome: str
    criterio: str
    valor: str
    status: str
    refs: tuple = ()


@dataclass
class Relatorio:
    chip: object
    circ: object = None
    mapa: dict = field(default_factory=dict)
    res: object = None
    gum: dict = field(default_factory=dict)
    mc: dict = field(default_factory=dict)
    achados: dict = field(default_factory=dict)
    violacoes: list = field(default_factory=list)
    hipoteses: list = field(default_factory=list)
    equacoes: list = field(default_factory=list)
    problemas: list = field(default_factory=list)
    tempo_s: float = 0.0
    n_mc: int = 0

    def status_geral(self) -> str:
        sts = [v.status for v in self.violacoes] + [h.status for h in self.hipoteses]
        sts += [a.status for lst in self.achados.values() for a in lst]
        if self.problemas or "erro" in sts:
            return "erro"
        return "atencao" if "atencao" in sts else "ok"


def _valor(x):
    if isinstance(x, tuple):
        return sum(_valor(t) for t in x)
    return getattr(x, "valor", x)


def derivadas_padrao(circ):
    """Saídas derivadas propagadas junto: velocidade e Reynolds por canal."""
    def f(res, vals):
        from ..fisica.rede import _v
        out = {}
        for c in circ.canais:
            w, h = _v(c.w, vals), _v(c.h, vals)
            U = abs(res.Q[c.nome]) / (w * h)
            out[f"U[{c.nome}]"] = U
        return out
    return f


def analisar(chip, n_mc: int = 400, gum: bool = True) -> Relatorio:
    t0 = time.time()
    R = Relatorio(chip)
    circ, mapa = chip.circuito()
    R.circ, R.mapa = circ, mapa
    R.problemas = circ.verificar()
    R.violacoes = drc_mod.drc_geometria(chip)
    if R.problemas or not circ.canais:
        R.tempo_s = time.time() - t0
        return R
    R.res = circ.resolver()
    if not R.res.convergiu:
        R.problemas.append(f"Newton não convergiu em {R.res.iteracoes} iterações (deformação muito grande?).")
    der = derivadas_padrao(circ)
    if gum:
        R.gum = circ.propagar(der)
    if n_mc:
        R.mc = circ.monte_carlo(n_mc, derivadas=der)
        R.n_mc = n_mc
    ctx = chip.contexto(R.res, mapa)
    for inst in chip.instancias:
        try:
            R.achados[inst.id] = inst.estrutura().analisar(inst.p(), ctx[inst.id])
        except Exception as e:  # análise de uma estrutura não derruba o resto
            R.achados[inst.id] = []
            R.problemas.append(f"Análise de {inst.id} falhou: {e}")
    R.violacoes += drc_mod.drc_fisica(chip, circ, R.res, mapa)
    R.hipoteses = hipoteses(chip, circ, R.res)
    R.equacoes = equacoes_usadas(chip)
    R.tempo_s = time.time() - t0
    return R


def hipoteses(chip, circ, res) -> list[Hipotese]:
    liq = chip.liquido()
    rho = liq.densidade.valor
    out = []
    Re_max, nome_Re, Lw_min, nome_Lw, Le_frac = 0.0, "", 1e9, "", 0.0
    for c in circ.canais:
        w, h, L = _valor(c.w), _valor(c.h), _valor(c.L)
        mu = _valor(c.mu)
        U = abs(res.Q[c.nome]) / (w * h)
        Dh = hid.diametro_hidraulico(w, h)
        Re = fen.reynolds(rho, U, Dh, mu)
        if Re > Re_max:
            Re_max, nome_Re = Re, c.nome
        if L / max(w, h) < Lw_min:
            Lw_min, nome_Lw = L / max(w, h), c.nome
        Le_frac = max(Le_frac, hid.comprimento_entrada(Re, Dh) / L)
    out.append(Hipotese("Escoamento de Stokes / lubrificação", "Re ≲ 1 (vale com erro pequeno até Re ≈ 10)",
                        f"Re máx = {Re_max:.3g} ({nome_Re})" + ("" if Re_max < 10 else " — inércia relevante: o N0 subestima a "
                                                                 "perda de carga; confirme no N1/N2"),
                        "ok" if Re_max < 1 else "atencao", ("squires2005", "bruus2008")))
    out.append(Hipotese("Canal longo (escoamento desenvolvido)", "L/max(w,h) ≳ 10",
                        f"menor L/w = {Lw_min:.3g} ({nome_Lw})", "ok" if Lw_min >= 10 else "atencao", ("bruus2008",)))
    out.append(Hipotese("Comprimento de entrada desprezível", "Lₑ/L < 10 %", f"maior Lₑ/L = {Le_frac*100:.3g} %",
                        "ok" if Le_frac < 0.1 else "atencao", ("durst2005",)))
    if liq.reologia:
        out.append(Hipotese("Fluido newtoniano", "viscosidade independente do cisalhamento",
                            f"{liq.nome} é {liq.reologia['modelo']} — μ∞ usado no N0", "atencao", ("cho1991",)))
    else:
        out.append(Hipotese("Fluido newtoniano", "viscosidade independente do cisalhamento", liq.nome, "ok", ("crc",)))
    m = chip.material_corpo()
    if m.classe == "elastomero":
        wmax = max(_valor(c.w) for c in circ.canais)
        r = chip.t_teto * 1e-6 / wmax
        out.append(Hipotese("Teto deformável — placa de Mindlin", "deformação por flexão (u_max ≪ t); vale de t/w fino a espesso",
                            f"t/w mín = {r:.3g}", "ok", ("shidhore2017",)))
    else:
        out.append(Hipotese("Paredes rígidas", f"E = {m.E.valor/1e9:.3g} GPa", "deformação desprezível", "ok", ()))
    disp = any(i.tipo == "porta" and int(i.p().get("fase", 0)) == 1 for i in chip.instancias)
    if disp:
        out.append(Hipotese("Resistência das gotas", "N0 trata o canal a jusante como monofásico (fase contínua)",
                            "gotas aumentam a resistência (fuerstman2007) — desvio típico de 10–50 %", "atencao", ("schindler2008",)))
    out.append(Hipotese("Isotérmico", "sem aquecimento Joule nem fontes de calor", f"T = {chip.temperatura:g} °C", "ok", ()))
    out.append(Hipotese("Grandezas de entrada não correlacionadas", "exceto as parcelas declaradas comuns (camada, viés)",
                        "profundidade e viés lateral compartilhados por camada", "ok", ("gum",)))
    return out


EQUACOES = {
    "kirchhoff": ("Conservação de massa nos nós", r"$\sum_{j} Q_{ij} = 0$", "oh2012"),
    "poiseuille": ("Resistência de canal retangular (série exata)",
                   r"$R=\dfrac{12\,\mu L}{w h^{3}}\left[1-\dfrac{192\,h}{\pi^{5} w}\sum_{n\,\mathrm{ímpar}}\dfrac{\tanh(n\pi w/2h)}{n^{5}}\right]^{-1}$",
                   "bruus2008"),
    "complacente": ("Canal com teto deformável (Mindlin)",
                    r"$Q = G_0\,[F(p_a)-F(p_b)],\quad F(p)=p+c_1p^2+c_2p^3+c_3p^4,\quad c_1=\left(\frac{1}{480}+f_1\right)\frac{w^4}{Bh_0}$",
                    "shidhore2017"),
    "deflexao": ("Deflexão máxima do teto", r"$u_{max}=\dfrac{w^{4}p}{384B}\left[1+\dfrac{8(t/w)^2}{\kappa(1-\nu)}\right],\quad B=\dfrac{Et^{3}}{12(1-\nu^{2})}$",
                 "shidhore2017"),
    "reynolds": ("Reynolds", r"$Re=\dfrac{\rho U D_h}{\mu},\quad D_h=\dfrac{2wh}{w+h}$", "squires2005"),
    "entrada": ("Comprimento de entrada", r"$L_e/D_h=\left[0.619^{1.6}+(0.0567\,Re)^{1.6}\right]^{1/1.6}$", "durst2005"),
    "gum": ("Lei de propagação de incerteza", r"$u_c^2(y)=\sum_i \left(\dfrac{\partial f}{\partial x_i}\right)^2 u^2(x_i)$", "gum"),
    "mc": ("Monte Carlo", r"$y^{(r)} = f\left(x_1^{(r)},\ldots,x_N^{(r)}\right),\ r=1\ldots M$", "gum-mc"),
    "garstecki": ("Gota em junção T (espremimento)", r"$\dfrac{L}{w}=1+\alpha\,\dfrac{Q_d}{Q_c},\quad Ca=\dfrac{\mu_c U_c}{\gamma}<0.015$", "garstecki2006"),
    "dean": ("Número de Dean", r"$De = Re\,\sqrt{\dfrac{D_h}{2R_c}}$", "dicarlo2009"),
    "dld": ("Diâmetro crítico de DLD", r"$D_c = 1.4\,G\,\varepsilon^{0.48}$", "mcgrath2014"),
    "stroock": ("Mistura em espinha de peixe", r"$L_{mix}\approx\lambda\,\ln Pe,\quad Pe=\dfrac{Uw}{D}$", "stroock2002"),
    "difusao": ("Mistura por difusão", r"$L_{mix}\approx\dfrac{U w^{2}}{D}$", "squires2005"),
}


def equacoes_usadas(chip) -> list[str]:
    ids = ["kirchhoff", "poiseuille", "reynolds", "entrada", "gum", "mc"]
    if chip.material_corpo().classe == "elastomero":
        ids[2:2] = ["complacente", "deflexao"]
    tipos = {i.tipo for i in chip.instancias}
    if "juncao_t" in tipos: ids.append("garstecki")
    if tipos & {"espiral", "serpentina"}: ids.append("dean")
    if "dld" in tipos: ids.append("dld")
    if "herringbone" in tipos: ids.append("stroock")
    if tipos & {"serpentina", "juncao_y", "gradiente"}: ids.append("difusao")
    return ids
