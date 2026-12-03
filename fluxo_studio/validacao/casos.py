"""Bateria de validação: casos com resposta conhecida.

Cada caso compara o programa com um valor publicado, um limite assintótico
ou uma propriedade exata da teoria. Rodar: ``fluxo-studio --validar``.
"""
from __future__ import annotations

import math

import numpy as np

from ..dados.materiais import pdms_E
from ..fabricacao import simulacoes as fs
from ..fisica import fenomenos as fen
from ..fisica import hidraulica as hid
from ..fisica import rede
from ..nucleo.incerteza import Entrada, Incerto, mc

CASOS = []


def caso(nome, ref, tol):
    def deco(f):
        CASOS.append((nome, ref, tol, f))
        return f
    return deco


@caso("Canal quadrado: R h⁴/(μL) = 28,454", "bruus2008, tab. 4.1", 1e-4)
def _():
    return hid.R_retangular(1.0, 1.0, 1.0, 1.0), 28.454


@caso("Fenda larga (w/h = 100) → 12μL/(wh³)/(1 − 0,630 h/w)", "bruus2008, eq. 4.48", 2e-3)
def _():
    return hid.R_retangular(1.0, 100.0, 1.0, 1.0), 12 / 100 / (1 - 0.630 / 100)


@caso("α(C) de Mortensen em γ = 2 (C = 18)", "mortensen2005, eq. 14", 5e-3)
def _():
    return hid.alfa_compacidade(18.0), hid.R_retangular(1, 2, 1, 1) * 4


@caso("Seção numérica (80×80) = série exata do quadrado", "bruus2008", 2e-3)
def _():
    return hid.R_secao_numerica(np.ones((80, 80), bool), 1 / 80, 1.0, 1.0)["R"], hid.R_retangular(1.0, 1.0, 1.0, 1.0)


@caso("Seção numérica circular = 8μL/(πa⁴)", "Hagen–Poiseuille", 3e-2)
def _():
    n = 160
    y, x = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]
    dx = 2 / (n - 1)
    return hid.R_secao_numerica(x ** 2 + y ** 2 < 1, dx, 1.0, 1.0)["R"], hid.R_circular(1.0, 1.0, 1.0)


@caso("Mindlin → Kirchhoff para t/w → 0 (c1 = k/20)", "shidhore2017 eq. 17 × christov2018 eq. 4.2", 1e-6)
def _():
    E, nu, t, w, h = 1.5e6, 0.49, 1e-9, 500e-6, 30e-6
    B = fen.rigidez_placa(E, t, nu)
    k = w ** 4 / (24 * B * h)
    return fen.coef_complacencia(w, h, E, nu, t)[0], k / 20


@caso("Canal deformável: 1 trecho = 20 trechos em série (transformada de Kirchhoff exata)", "christov2018", 1e-6)
def _():
    par = rede.Parede(1.2e6, 0.49, 150e-6)
    um = rede.Circuito([rede.Canal("c", "a", "b", 400e-6, 25e-6, 0.02, 1e-3, par)],
                       [rede.FontePressao("a", 3e4), rede.FontePressao("b", 0.0)]).resolver().Q["c"]
    cs = [rede.Canal(f"c{i}", f"n{i}", f"n{i+1}", 400e-6, 25e-6, 0.001, 1e-3, par) for i in range(20)]
    vinte = rede.Circuito(cs, [rede.FontePressao("n0", 3e4), rede.FontePressao("n20", 0.0)]).resolver()
    return vinte.Q["c0"], um


@caso("Deflexão de placa fina: u_max = w⁴p/(384B)", "timoshenko1959; christov2018 eq. 3.8b", 1e-6)
def _():
    E, nu, t, w, p = 2e6, 0.49, 1e-9, 100e-6, 1e-2   # t/w = 10⁻⁵: correção de Mindlin < 10⁻⁹
    return fen.deflexao_maxima_mindlin(p, w, E, nu, t), w ** 4 * p / (384 * fen.rigidez_placa(E, t, nu))


@caso("Divisor simétrico: saídas iguais (rede nominal)", "simetria", 1e-10)
def _():
    from ..geometria.montagem import Chip, Conexao, Instancia
    c = Chip(incerteza_fabricacao=False, largura=40000, altura=30000)
    c.instancias = [Instancia("D", "divisor", {"niveis": 3}, 8000, 15000), Instancia("P", "porta", {"condicao": 0, "valor": 10}, 3000, 15000)]
    c.conexoes = [Conexao("c0", ("P", "p"), ("D", "entrada"))]
    for i in range(8):
        c.instancias.append(Instancia(f"S{i}", "porta", {"condicao": 2}, 0, 0))
    g = c.inst("D").geometria()
    for i in range(8):
        pt = g.portas[f"s{i+1}"]
        c.inst(f"S{i}").x, c.inst(f"S{i}").y = pt.x + 2000, pt.y
        c.conexoes.append(Conexao(f"cs{i}", ("D", f"s{i+1}"), (f"S{i}", "p")))
    circ, _ = c.circuito()
    r = circ.resolver()
    qs = [r.Q[f"cs{i}"] for i in range(8)]
    return max(qs) / min(qs), 1.0


@caso("Gota em T, Q_d = Q_c → L/w = 2", "garstecki2006", 1e-12)
def _():
    return fen.gota_T_squeezing(1.0, 1.0, 1.0, 1.0), 2.0


@caso("Gás: Π → 1 e Kn → 0 recupera Poiseuille incompressível", "arkilic1997", 1e-3)
def _():
    h, w, L, mu, R, T, po = 1e-6, 50e-6, 5e-3, 1.8e-5, 287.0, 300.0, 1e5
    dp = 10.0
    m = fen.gas_deslizamento_vazao_massica(h, w, L, mu, R, T, po + dp, po, 0.0)
    rho = (po + dp / 2) / (R * T)
    return m, rho * dp * h ** 3 * w / (12 * mu * L)


@caso("Taylor–Aris: Pe = 0 → D_eff = D", "taylor1953", 1e-12)
def _():
    return fen.taylor_aris_fenda(1e-9, 0.0, 50e-6), 1e-9


@caso("PDMS: E(25 °C) = 1,32 MPa e E(200 °C) = 2,97 MPa", "johnston2014, tab. 5", 1e-9)
def _():
    return pdms_E(25).valor + pdms_E(200).valor, (1.32 + 2.97) * 1e6


@caso("Sobrecura com uma camada = C_d = D_p ln(E₀/E_c)", "jacobs1992", 1e-6)
def _():
    r = fs.sobrecura_canal(500.0, 25.0, 50.0, 10.0, 30.0, n_camadas_teto=1)
    return r["perda"], 50 * math.log(3)


@caso("Espalhamento: dobrar a rotação divide a espessura por √2", "emslie1958", 1e-12)
def _():
    return fs.espessura_spin(6000, 50, 3000).valor, 50 / math.sqrt(2)


@caso("Placa espessa: correção de Mindlin 1 + 8(t/w)²/(κ(1−ν))", "shidhore2017, eq. 15", 1e-9)
def _():
    E, nu, t, w, p = 2e6, 0.49, 30e-6, 100e-6, 1e3
    fino = w ** 4 * p / (384 * fen.rigidez_placa(E, t, nu))
    return fen.deflexao_maxima_mindlin(p, w, E, nu, t) / fino, 1 + 8 * 0.09 / (fen.KAPPA_MINDLIN * (1 - nu))


@caso("GUM = Monte Carlo para modelo linear (u)", "gum; gum-mc", 2e-2)
def _():
    a, b = Entrada("a", 1.0, 0.1), Entrada("b", 2.0, 0.2, distribuicao="retangular")
    y = Incerto.de(a) * 3 + Incerto.de(b) * 2
    m = mc(lambda s: 3 * s["a"] + 2 * s["b"], [a, b], 200000)
    return m["y"]["u"], y.u


# ── nível N1 (escoamento 2-D) ────────────────────────────────────────────
def _canal_n1(w, h, n):
    from ..n1.escoamento import resolver
    from ..n1.malha import Malha
    dx = w / n
    nx, ny = int(40 * w / dx) + 4, n + 2
    F = np.zeros((ny, nx), bool); F[1:-1, :] = True
    m = Malha(dx, 0, 0, nx, ny, F, np.where(F, h, 0.0))
    ent = np.zeros_like(F); ent[1:-1, 0:2] = True
    sai = np.zeros_like(F); sai[1:-1, -2:] = True
    m.portas = {"a": {"mascara": ent, "papel": "entrada"}, "b": {"mascara": sai, "papel": "saida"}}
    return m, resolver(m, 1e-3)


@caso("N1: massa conservada (Q saída = Q entrada)", "∇·(hu) = q", 1e-9)
def _():
    from ..n1.escoamento import vazao_por_porta
    m, s = _canal_n1(100, 50, 10)
    c = s.base["a"] * 1e-11
    return -vazao_por_porta(c, m, "b"), 1e-11


@caso("N1: resistência = Brinkman analítico (discretização, w/h = 8)", "brinkman; malha 20 células", 2e-2)
def _():
    w, h = 400.0, 50.0
    m, s = _canal_n1(w, h, 20)
    c = s.base["a"] * 1e-11
    i1, i2 = m.nx // 4, 3 * m.nx // 4
    dp = c.p[1:-1, i1].mean() - c.p[1:-1, i2].mean()
    L = (i2 - i1) * m.dx * 1e-6
    k = math.sqrt(12) / (h * 1e-6); a = k * w * 1e-6 / 2
    RB = 12e-3 * L / (w * 1e-6 * (h * 1e-6) ** 3 * (1 - math.tanh(a) / a))
    return dp / 1e-11, RB


@caso("N1: Brinkman–Hele-Shaw × série exata (erro do modelo, w/h = 8)", "bruus2008", 1.5e-2)
def _():
    w, h = 400.0, 50.0
    k = math.sqrt(12) / h; a = k * w / 2
    RB = 12 / (w * h ** 3 * (1 - math.tanh(a) / a))
    return RB, hid.R_retangular(1.0, w, h, 1.0)


@caso("N1: corante — balanço de massa num canal (entra = sai em regime)", "conservação", 2e-2)
def _():
    from ..n1.transporte import Corantes
    m, s = _canal_n1(100, 50, 8)
    c = s.base["a"] * 1e-11
    co = Corantes(m, 1, 1e-9, gpu=False)
    co.definir_campo(c, [(m.portas["a"]["mascara"], 1e-11, [1.0])])
    V = float(m.fluido.sum()) * (m.dx * 1e-6) ** 2 * 50e-6
    co.passo(int(3 * V / 1e-11 / co.dt))
    _, cm = co.indice_mistura(m.portas["b"]["mascara"])
    return cm, 1.0


def rodar(verboso=True) -> bool:
    ok_tot = True
    linhas = []
    for nome, ref, tol, f in CASOS:
        try:
            obtido, esperado = f()
            obtido, esperado = float(obtido), float(esperado)
            erro = abs(obtido - esperado) / (abs(esperado) or 1.0)
            ok = erro <= tol
        except Exception as e:  # noqa: BLE001
            obtido, esperado, erro, ok = float("nan"), float("nan"), float("nan"), False
            nome += f"  [{e}]"
        ok_tot &= ok
        linhas.append((ok, nome, ref, obtido, esperado, erro, tol))
    if verboso:
        for ok, nome, ref, ob, es, er, tol in linhas:
            print(f"{'ok  ' if ok else 'FALHA'}  {nome}\n       obtido {ob:.6g} · esperado {es:.6g} · erro rel. {er:.2e} (tol {tol:.0e}) · {ref}")
        print(f"\n{sum(l[0] for l in linhas)}/{len(linhas)} casos dentro da tolerância")
    return ok_tot
