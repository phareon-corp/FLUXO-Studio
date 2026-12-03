"""Biblioteca de estruturas paramétricas de microfluídica.

Cada estrutura gera, a partir dos parâmetros, a geometria por camada, as
portas, as cotas e o trecho de rede hidráulica — e sabe analisar o próprio
funcionamento (gotas, Dean, DLD, fechamento de válvula…) com a referência
de cada fórmula. Coordenadas locais em µm; a montagem posiciona e gira.
"""
from __future__ import annotations

import math

from shapely.geometry import LineString, Polygon

from ..fisica import fenomenos as fen
from ..fisica import hidraulica as hid
from ..nucleo import incerteza as inc
from .base import (Cota, Geometria, Param, Porta, Segmento, arco, arredondar, chanfrar_retangulo,
                   circulo, faixa, retangulo)

UM = 1e-6


class Estrutura:
    tipo = "base"
    nome = "Estrutura"
    categoria = "Canais"
    descricao = ""
    refs: tuple[str, ...] = ()

    @classmethod
    def parametros(cls) -> list[Param]:
        return []

    @classmethod
    def padrao(cls) -> dict:
        return {p.nome: p.valor for p in cls.parametros()}

    def gerar(self, p: dict) -> Geometria:
        raise NotImplementedError

    def analisar(self, p: dict, ctx: "ContextoAnalise") -> list["Achado"]:
        return []


class Achado:
    """Resultado de análise de uma estrutura. status: ok | atencao | erro | info."""

    def __init__(self, titulo, texto, status="info", refs=(), valor=None):
        self.titulo, self.texto, self.status, self.refs, self.valor = titulo, texto, status, tuple(refs), valor

    def __repr__(self):
        return f"[{self.status}] {self.titulo}: {self.texto}"


class ContextoAnalise:
    """O que a análise de uma estrutura precisa saber do resto do chip."""

    def __init__(self, mu, rho, D_especie=1e-9, gamma=0.03, mu_disperso=None, E=None, nu=None,
                 t_teto=None, Q=None, p=None, h_padrao=None):
        self.mu, self.rho, self.D, self.gamma = mu, rho, D_especie, gamma
        self.mu_d = mu_disperso if mu_disperso is not None else mu
        self.E, self.nu, self.t = E, nu, t_teto
        self._Q = Q or {}
        self._p = p or {}

    def Q(self, seg):
        return self._Q.get(seg)

    def p(self, no):
        return self._p.get(no)


def _cota_linear(g, p1, p2, valor, rot="", desl=0.0, un="µm"):
    g.cotas.append(Cota("linear", p1, p2, valor, un, rot, desl))


# ══════════════════════════════════════════════════════════════════════════
class CanalReto(Estrutura):
    tipo, nome, categoria = "canal", "Canal reto", "Canais"
    descricao = ("Canal de seção retangular. Resistência pela série exata de Bruus (2008); "
                 "em teto deformável, relação de Shidhore & Christov (2017).")
    refs = ("bruus2008", "shidhore2017")

    @classmethod
    def parametros(cls):
        return [Param("L", "Comprimento", 5000, minimo=10, passo=100),
                Param("w", "Largura", 100, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5, dica="Profundidade da camada de fluido.")]

    def gerar(self, p):
        g = Geometria()
        L, w = p["L"], p["w"]
        g.add("fluido", retangulo(0, -w / 2, L, w / 2))
        g.caminho_central.append(LineString([(0, 0), (L, 0)]))
        g.portas["a"] = Porta("a", 0, 0, 180, w)
        g.portas["b"] = Porta("b", L, 0, 0, w)
        g.segmentos.append(Segmento("canal", "a", "b", w, p["h"], L))
        _cota_linear(g, (0, -w / 2), (L, -w / 2), L, "L", -3 * w)
        _cota_linear(g, (L, -w / 2), (L, w / 2), w, "w", 2 * w)
        return g

    def analisar(self, p, ctx):
        Q = ctx.Q("canal")
        if Q is None:
            return []
        w, h, L = p["w"] * UM, p["h"] * UM, p["L"] * UM
        U = abs(Q) / (w * h)
        Dh = hid.diametro_hidraulico(w, h)
        Re = fen.reynolds(ctx.rho, U, Dh, ctx.mu)
        Le = hid.comprimento_entrada(Re, Dh)
        out = [Achado("Velocidade média", f"{U*1e3:.3g} mm/s; tempo de residência {L/U if U else float('inf'):.3g} s"),
               Achado("Reynolds", f"Re = {Re:.3g}", "ok" if Re < 10 else "atencao", ("squires2005",)),
               Achado("Comprimento de entrada", f"Lₑ = {Le*1e6:.3g} µm ({Le/L*100:.2g} % do canal)",
                      "ok" if Le < 0.1 * L else "atencao", ("durst2005",)),
               Achado("Cisalhamento na parede", f"τ ≈ {hid.tensao_parede_media(ctx.mu, abs(Q), max(w,h), min(w,h)):.3g} Pa",
                      "info", ("bruus2008",))]
        return out


# ══════════════════════════════════════════════════════════════════════════
class Serpentina(Estrutura):
    tipo, nome, categoria = "serpentina", "Serpentina", "Canais"
    descricao = ("Canal em zigue-zague com curvas em U de raio r: comprimento longo em área pequena "
                 "(retardo, mistura por difusão, PCR de fluxo contínuo — kopp1998). "
                 "Comprimento analítico: n·L + (n−1)·π·r.")
    refs = ("kopp1998", "dicarlo2009")

    @classmethod
    def parametros(cls):
        return [Param("n", "Trechos retos", 8, "", 1, 200, 1, inteiro=True),
                Param("Lr", "Comprimento do trecho", 3000, minimo=50, passo=100),
                Param("r", "Raio da curva (eixo)", 200, minimo=10, passo=10, dica="Passo entre trechos = 2r."),
                Param("w", "Largura", 100, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5)]

    @staticmethod
    def pontos(n, Lr, r):
        pts = []
        for i in range(n):
            y = 2 * r * i
            if i % 2 == 0:
                seg = [(0, y), (Lr, y)]
                curva = arco(Lr, y + r, r, -90, 90) if i < n - 1 else []
            else:
                seg = [(Lr, y), (0, y)]
                curva = arco(0, y + r, r, 270, 90) if i < n - 1 else []
            pts += seg + curva[1:-1]
        return pts

    def gerar(self, p):
        n, Lr, r, w = int(p["n"]), p["Lr"], p["r"], p["w"]
        pts = self.pontos(n, Lr, r)
        g = Geometria()
        g.add("fluido", faixa(pts, w))
        g.caminho_central.append(LineString(pts))
        L = n * Lr + (n - 1) * math.pi * r
        g.portas["a"] = Porta("a", 0, 0, 180, w)
        fim = pts[-1]
        g.portas["b"] = Porta("b", fim[0], fim[1], 0 if n % 2 == 1 else 180, w)
        g.segmentos.append(Segmento("serpentina", "a", "b", w, p["h"], L))
        _cota_linear(g, (0, -w / 2), (Lr, -w / 2), Lr, "L trecho", -3 * w)
        if n > 1:
            _cota_linear(g, (Lr + r + w, 0), (Lr + r + w, 2 * r), 2 * r, "passo", 2 * w)
            g.cotas.append(Cota("raio", (Lr, r), (Lr + r, r), r, "µm", "r"))
        if 2 * r - w < w / 2:
            g.notas.append("Parede entre trechos mais fina que w/2: risco de colapso/fusão na fabricação.")
        return g

    def analisar(self, p, ctx):
        Q = ctx.Q("serpentina")
        if Q is None:
            return []
        w, h, r = p["w"] * UM, p["h"] * UM, p["r"] * UM
        L = (p["n"] * p["Lr"] + (p["n"] - 1) * math.pi * p["r"]) * UM
        U = abs(Q) / (w * h)
        Dh = hid.diametro_hidraulico(w, h)
        Re = fen.reynolds(ctx.rho, U, Dh, ctx.mu)
        De = fen.dean(Re, Dh, r)
        Lmix = fen.comprimento_mistura_difusiva(U, w, ctx.D)
        return [Achado("Comprimento desenvolvido", f"{L*1e3:.4g} mm; residência {L/U if U else float('inf'):.3g} s"),
                Achado("Dean nas curvas", f"De = {De:.3g}" + (" — vórtices de Dean ajudam a misturar" if De > 1 else " — curvas sem efeito secundário"),
                       "info", ("dicarlo2009",)),
                Achado("Mistura por difusão", f"L_mix ≈ U w²/D = {Lmix*1e3:.3g} mm " + ("(cabe na serpentina)" if Lmix < L else "(não cabe: mistura incompleta)"),
                       "ok" if Lmix < L else "atencao", ("squires2005",))]


# ══════════════════════════════════════════════════════════════════════════
class Espiral(Estrutura):
    tipo, nome, categoria = "espiral", "Espiral (Arquimedes)", "Separação"
    descricao = ("Espiral r = r₀ + (p/2π)θ. A curvatura cria vórtices de Dean; com forças de sustentação "
                 "inercial, partículas com a/D_h ≳ 0,07 focalizam e se separam por tamanho "
                 "(kuntaegowdanahalli2009; dicarlo2009).")
    refs = ("kuntaegowdanahalli2009", "dicarlo2009")

    @classmethod
    def parametros(cls):
        return [Param("r0", "Raio interno", 1500, minimo=100, passo=100),
                Param("passo", "Passo entre voltas", 600, minimo=20, passo=10),
                Param("voltas", "Voltas", 5, "", 0.5, 50, 0.5),
                Param("w", "Largura", 300, minimo=10, passo=10),
                Param("h", "Altura", 100, minimo=5, passo=5),
                Param("a_part", "Diâmetro da partícula", 10, minimo=0.1, passo=1, dica="Para o critério de focalização.")]

    @staticmethod
    def pontos(r0, passo, voltas, passo_ang=2.0):
        b = passo / (2 * math.pi)
        n = max(8, int(360 * voltas / passo_ang))
        out = []
        for i in range(n + 1):
            th = 2 * math.pi * voltas * i / n
            r = r0 + b * th
            out.append((r * math.cos(th), r * math.sin(th)))
        return out

    def gerar(self, p):
        pts = self.pontos(p["r0"], p["passo"], p["voltas"])
        w = p["w"]
        g = Geometria()
        g.add("fluido", faixa(pts, w))
        g.caminho_central.append(LineString(pts))
        L = LineString(pts).length

        def ang(a, b):
            return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        g.portas["a"] = Porta("a", *pts[0], ang(pts[1], pts[0]), w)
        g.portas["b"] = Porta("b", *pts[-1], ang(pts[-2], pts[-1]), w)
        g.segmentos.append(Segmento("espiral", "a", "b", w, p["h"], L))
        g.cotas.append(Cota("raio", (0, 0), pts[0], p["r0"], "µm", "r₀"))
        r_ext = p["r0"] + p["passo"] * p["voltas"]
        g.cotas.append(Cota("raio", (0, 0), pts[-1], r_ext, "µm", "r ext"))
        if p["passo"] - w < 50:
            g.notas.append("Parede entre voltas < 50 µm: verifique a regra de espaçamento do processo.")
        return g

    def analisar(self, p, ctx):
        Q = ctx.Q("espiral")
        if Q is None:
            return []
        w, h = p["w"] * UM, p["h"] * UM
        a = p["a_part"] * UM
        U = abs(Q) / (w * h)
        Dh = hid.diametro_hidraulico(w, h)
        Re = fen.reynolds(ctx.rho, U, Dh, ctx.mu)
        r_in = p["r0"] * UM
        r_ex = (p["r0"] + p["passo"] * p["voltas"]) * UM
        De_in, De_ex = fen.dean(Re, Dh, r_in), fen.dean(Re, Dh, r_ex)
        foc = fen.focaliza_inercial(a, min(w, h))
        Rp = fen.reynolds_particula(Re, a, Dh)
        return [Achado("Reynolds", f"Re = {Re:.3g}", "info"),
                Achado("Dean", f"De = {De_ex:.3g} (borda externa) a {De_in:.3g} (interna)", "info", ("kuntaegowdanahalli2009",)),
                Achado("Focalização inercial", f"a/D_h = {a/min(w,h):.3g} " + ("≥ 0,07: focaliza" if foc else "< 0,07: não focaliza"),
                       "ok" if foc else "atencao", ("dicarlo2009",)),
                Achado("Reynolds de partícula", f"R_p = {Rp:.3g}" + (" (≳ 1 para sustentação inercial efetiva)" if Rp < 1 else ""),
                       "ok" if Rp >= 1 else "atencao", ("dicarlo2009",))]


# ══════════════════════════════════════════════════════════════════════════
class JuncaoT(Estrutura):
    tipo, nome, categoria = "juncao_t", "Junção T (gotas)", "Gotas"
    descricao = ("Fase dispersa entra perpendicular à contínua. No regime de espremimento (Ca < 0,015), "
                 "L/w = 1 + α Q_d/Q_c (garstecki2006); acima disso, dripping — tamanho depende de Ca e da "
                 "razão de viscosidades (demenech2008; nekouei2017): use o nível N2 (VOF).")
    refs = ("garstecki2006", "demenech2008", "nekouei2017")

    @classmethod
    def parametros(cls):
        return [Param("wc", "Largura (contínua)", 100, minimo=5, passo=5),
                Param("wd", "Largura (dispersa)", 50, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5),
                Param("La", "Braço de entrada", 2000, minimo=50, passo=100),
                Param("Ld", "Braço da dispersa", 2000, minimo=50, passo=100),
                Param("Lb", "Canal de saída", 5000, minimo=50, passo=100),
                Param("alfa", "α de Garstecki", 1.0, "", 0.1, 5, 0.1, dica="≈1; depende de wd/wc e h/wc.")]

    def gerar(self, p):
        wc, wd = p["wc"], p["wd"]
        g = Geometria()
        g.add("fluido", retangulo(-p["La"], -wc / 2, p["Lb"], wc / 2))
        g.add("fluido", retangulo(-wd / 2, -p["Ld"], wd / 2, 0))
        g.portas["continua"] = Porta("continua", -p["La"], 0, 180, wc)
        g.portas["dispersa"] = Porta("dispersa", 0, -p["Ld"], 270, wd)
        g.portas["saida"] = Porta("saida", p["Lb"], 0, 0, wc)
        g.segmentos += [Segmento("continua", "continua", "j", wc, p["h"], p["La"]),
                        Segmento("dispersa", "dispersa", "j", wd, p["h"], p["Ld"]),
                        Segmento("saida", "j", "saida", wc, p["h"], p["Lb"])]
        _cota_linear(g, (p["Lb"] * 0.5, -wc / 2), (p["Lb"] * 0.5, wc / 2), wc, "w_c", 2 * wc)
        _cota_linear(g, (-wd / 2, -p["Ld"] * 0.5), (wd / 2, -p["Ld"] * 0.5), wd, "w_d", 0)
        return g

    def analisar(self, p, ctx):
        Qc, Qd = ctx.Q("continua"), ctx.Q("dispersa")
        if Qc is None or Qd is None or Qc == 0:
            return []
        if Qc < 0 or Qd < 0:
            fase = "contínua" if Qc < 0 else "dispersa"
            return [Achado("Refluxo", f"a fase {fase} volta para a própria entrada: não há geração de gotas — "
                           "ajuste as pressões ou use vazão imposta", "erro")]
        wc, h = p["wc"] * UM, p["h"] * UM
        Uc = Qc / (wc * h)
        Ca = fen.capilar(ctx.mu, Uc, ctx.gamma)
        out = [Achado("Número capilar", f"Ca = {Ca:.3g}", "info", ("garstecki2006",))]
        lam = ctx.mu_d / ctx.mu
        if Ca < fen.CA_SQUEEZING:
            L = fen.gota_T_squeezing(Qd, Qc, wc, p["alfa"])
            V = fen.volume_tampao(L, wc, h)
            f = fen.frequencia_gotas(Qd, V)
            out += [Achado("Regime", "espremimento (squeezing): escalonamento de Garstecki vale", "ok", ("garstecki2006", "demenech2008")),
                    Achado("Tamanho da gota", f"L = {L*1e6:.3g} µm (L/w = {L/wc:.3g}); V = {V*1e12:.3g} nL", "ok", ("garstecki2006",)),
                    Achado("Frequência", f"f = {f:.3g} Hz", "info")]
        else:
            out.append(Achado("Regime", f"Ca ≥ {fen.CA_SQUEEZING}: dripping/jetting; o modelo 1-D não prevê o tamanho — "
                               "rode o nível N2 (VOF) ou um substituto treinado", "atencao", ("demenech2008", "nekouei2017")))
        if lam > 1:
            out.append(Achado("Razão de viscosidades", f"λ = {lam:.3g} > 1: o tamanho passa a depender de λ (Nekouei & Vanapalli 2017)",
                              "atencao", ("nekouei2017",)))
        return out


# ══════════════════════════════════════════════════════════════════════════
class FlowFocusing(Estrutura):
    tipo, nome, categoria = "flow_focusing", "Focalização de fluxo (gotas)", "Gotas"
    descricao = ("Fase dispersa central espremida por duas correntes laterais da contínua através de um "
                 "orifício. Gotas menores e mais monodispersas que a junção T; o tamanho depende de Ca, Q_d/Q_c "
                 "e da geometria do orifício — use substituto treinado (DAFD, lashkaripour2021) ou N2.")
    refs = ("lashkaripour2021",)

    @classmethod
    def parametros(cls):
        return [Param("wd", "Largura (dispersa)", 100, minimo=5, passo=5),
                Param("wc", "Largura (contínua)", 100, minimo=5, passo=5),
                Param("wo", "Largura do orifício", 50, minimo=5, passo=5),
                Param("Lo", "Comprimento do orifício", 100, minimo=5, passo=5),
                Param("ws", "Largura de saída", 200, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5),
                Param("Ld", "Braço da dispersa", 2000, minimo=50, passo=100),
                Param("Lc", "Braço da contínua", 2000, minimo=50, passo=100),
                Param("Ls", "Canal de saída", 5000, minimo=50, passo=100)]

    def gerar(self, p):
        wd, wc, wo, Lo, ws = p["wd"], p["wc"], p["wo"], p["Lo"], p["ws"]
        g = Geometria()
        g.add("fluido", retangulo(-p["Ld"], -wd / 2, 0, wd / 2))
        g.add("fluido", retangulo(-wc, -p["Lc"], 0, p["Lc"]))
        g.add("fluido", retangulo(0, -wo / 2, Lo, wo / 2))
        g.add("fluido", Polygon([(Lo, -wo / 2), (Lo + ws, -ws / 2), (Lo + p["Ls"], -ws / 2),
                                 (Lo + p["Ls"], ws / 2), (Lo + ws, ws / 2), (Lo, wo / 2)]))
        g.portas["dispersa"] = Porta("dispersa", -p["Ld"], 0, 180, wd)
        g.portas["cont_sup"] = Porta("cont_sup", -wc / 2, p["Lc"], 90, wc)
        g.portas["cont_inf"] = Porta("cont_inf", -wc / 2, -p["Lc"], 270, wc)
        g.portas["saida"] = Porta("saida", Lo + p["Ls"], 0, 0, ws)
        h = p["h"]
        g.segmentos += [Segmento("dispersa", "dispersa", "j", wd, h, p["Ld"]),
                        Segmento("cont_sup", "cont_sup", "j", wc, h, p["Lc"]),
                        Segmento("cont_inf", "cont_inf", "j", wc, h, p["Lc"]),
                        Segmento("orificio", "j", "o", wo, h, Lo),
                        Segmento("saida", "o", "saida", ws, h, p["Ls"])]
        _cota_linear(g, (0, -wo / 2), (0, wo / 2), wo, "w_o", -2 * wo)
        _cota_linear(g, (0, wo / 2), (Lo, wo / 2), Lo, "L_o", 2 * wo)
        return g

    def analisar(self, p, ctx):
        Qd = ctx.Q("dispersa"); Qs, Qi = ctx.Q("cont_sup"), ctx.Q("cont_inf")
        if None in (Qd, Qs, Qi):
            return []
        Qc = abs(Qs) + abs(Qi)
        wo, h = p["wo"] * UM, p["h"] * UM
        Uo = (abs(Qd) + Qc) / (wo * h)
        Ca = fen.capilar(ctx.mu, Uo, ctx.gamma)
        out = [Achado("Ca no orifício", f"Ca = {Ca:.3g}; Q_d/Q_c = {abs(Qd)/Qc:.3g}", "info")]
        if abs(abs(Qs) - abs(Qi)) > 0.05 * Qc:
            out.append(Achado("Assimetria das laterais", f"{abs(Qs)/Qc*100:.0f} % / {abs(Qi)/Qc*100:.0f} % — gotas descentradas e polidispersas",
                              "atencao"))
        out.append(Achado("Tamanho", "flow-focusing não tem lei de escala 1-D confiável: use substituto (DAFD) ou N2 (VOF)",
                          "info", ("lashkaripour2021",)))
        return out


# ══════════════════════════════════════════════════════════════════════════
class JuncaoY(Estrutura):
    tipo, nome, categoria = "juncao_y", "Junção Y", "Mistura"
    descricao = ("Duas correntes se encontram em ângulo e seguem lado a lado; mistura por difusão através da "
                 "interface (L_mix ≈ U w²/D). Base do filtro-H e de estudos de cinética.")
    refs = ("squires2005",)

    @classmethod
    def parametros(cls):
        return [Param("w", "Largura das entradas", 100, minimo=5, passo=5),
                Param("ws", "Largura de saída", 200, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5),
                Param("ang", "Ângulo entre entradas", 60, "°", 10, 170, 5),
                Param("Le", "Braços de entrada", 2000, minimo=50, passo=100),
                Param("Ls", "Canal de saída", 10000, minimo=50, passo=100)]

    def gerar(self, p):
        a = math.radians(p["ang"] / 2)
        Le, w, ws = p["Le"], p["w"], p["ws"]
        A = (-Le * math.cos(a), Le * math.sin(a))
        B = (-Le * math.cos(a), -Le * math.sin(a))
        g = Geometria()
        g.add("fluido", faixa([A, (0, 0)], w)); g.add("fluido", faixa([B, (0, 0)], w))
        g.add("fluido", circulo(0, 0, max(w, ws) / 2))
        g.add("fluido", retangulo(0, -ws / 2, p["Ls"], ws / 2))
        g.portas["a"] = Porta("a", *A, 180 - p["ang"] / 2, w)
        g.portas["b"] = Porta("b", *B, 180 + p["ang"] / 2, w)
        g.portas["saida"] = Porta("saida", p["Ls"], 0, 0, ws)
        g.segmentos += [Segmento("a", "a", "j", w, p["h"], Le), Segmento("b", "b", "j", w, p["h"], Le),
                        Segmento("saida", "j", "saida", ws, p["h"], p["Ls"])]
        g.cotas.append(Cota("angulo", A, B, p["ang"], "°", "θ"))
        return g

    def analisar(self, p, ctx):
        Q = ctx.Q("saida")
        if Q is None:
            return []
        ws, h, L = p["ws"] * UM, p["h"] * UM, p["Ls"] * UM
        U = abs(Q) / (ws * h)
        Pe = fen.peclet(U, ws, ctx.D)
        Lmix = fen.comprimento_mistura_difusiva(U, ws, ctx.D)
        Qa, Qb = ctx.Q("a"), ctx.Q("b")
        out = [Achado("Péclet", f"Pe = {Pe:.3g}", "info", ("squires2005",)),
               Achado("Mistura", f"L_mix ≈ {Lmix*1e3:.3g} mm vs canal {L*1e3:.3g} mm",
                      "ok" if Lmix < L else "atencao", ("squires2005",))]
        if Qa is not None and Qb is not None and (abs(Qa) + abs(Qb)) > 0:
            out.append(Achado("Partição na saída", f"interface a {abs(Qa)/(abs(Qa)+abs(Qb))*100:.0f} % da largura (vazões)", "info"))
        return out


# ══════════════════════════════════════════════════════════════════════════
class Camara(Estrutura):
    tipo, nome, categoria = "camara", "Câmara", "Câmaras"
    descricao = ("Câmara de reação/cultura com difusores de entrada e saída (cone de ângulo θ), cantos "
                 "chanfrados ou arredondados e pilares de suporte opcionais contra colapso do teto "
                 "(delamarche1997). Resistência dos difusores: R = 12μL_t ln(W/w₀)/[h³(W − w₀)] (placas paralelas).")
    refs = ("delamarche1997", "bruus2008")
    FORMAS = ("retangular", "circular", "losango")

    @classmethod
    def parametros(cls):
        return [Param("forma", "Forma", 0, "", 0, 2, 1, inteiro=True, opcoes=cls.FORMAS),
                Param("L", "Comprimento", 3000, minimo=50, passo=100),
                Param("W", "Largura", 2000, minimo=50, passo=100),
                Param("h", "Altura", 50, minimo=1, passo=5),
                Param("w0", "Largura do acesso", 100, minimo=5, passo=5),
                Param("ang", "Ângulo do difusor", 60, "°", 5, 170, 5, dica="Ângulo total do cone; ≤ 60° evita zonas mortas."),
                Param("chanfro", "Chanfro / raio dos cantos", 200, minimo=0, passo=10),
                Param("pilares", "Pilares de suporte", 1, "", 0, 1, 1, inteiro=True, opcoes=("não", "sim")),
                Param("d_pilar", "Diâmetro do pilar", 100, minimo=10, passo=10),
                Param("passo_pilar", "Passo dos pilares", 600, minimo=50, passo=50)]

    def _lt(self, p):
        a = math.radians(max(5, p["ang"]) / 2)
        return max(0.0, (p["W"] - p["w0"]) / 2 / math.tan(a))

    def gerar(self, p):
        L, W, w0 = p["L"], p["W"], p["w0"]
        Lt = self._lt(p)
        forma = self.FORMAS[int(p["forma"])]
        g = Geometria()
        if forma == "circular":
            corpo = circulo(0, 0, W / 2)
            x_e = -W / 2
            Lt = 0.0
            g.add("fluido", retangulo(x_e - 1, -w0 / 2, W / 2 + 1, w0 / 2))
        elif forma == "losango":
            corpo = Polygon([(-L / 2, -w0 / 2), (0, -W / 2), (L / 2, -w0 / 2), (L / 2, w0 / 2), (0, W / 2), (-L / 2, w0 / 2)])
            x_e, Lt = -L / 2, 0.0
        else:
            corpo = chanfrar_retangulo(-L / 2, -W / 2, L / 2, W / 2, p["chanfro"])
            x_e = -L / 2
            if Lt > 0:
                g.add("fluido", Polygon([(x_e - Lt, -w0 / 2), (x_e, -W / 2), (x_e, W / 2), (x_e - Lt, w0 / 2)]))
                g.add("fluido", Polygon([(L / 2 + Lt, -w0 / 2), (L / 2, -W / 2), (L / 2, W / 2), (L / 2 + Lt, w0 / 2)]))
        if int(p["pilares"]) and forma != "losango":
            furos = []
            ps, d = p["passo_pilar"], p["d_pilar"]
            nx, ny = int(L // ps), int(W // ps)
            for i in range(-nx // 2, nx // 2 + 1):
                for j in range(-ny // 2, ny // 2 + 1):
                    x, y = i * ps, j * ps
                    if corpo.buffer(-d).contains(circulo(x, y, d / 2)):
                        furos.append(circulo(x, y, d / 2, 24))
            for f in furos:
                corpo = corpo.difference(f)
            if furos:
                g.notas.append(f"{len(furos)} pilares de suporte (Ø {d:g} µm, passo {ps:g} µm).")
        g.add("fluido", corpo)
        xin = x_e - Lt if forma == "retangular" else x_e
        xout = -xin
        g.portas["entrada"] = Porta("entrada", xin, 0, 180, w0)
        g.portas["saida"] = Porta("saida", xout, 0, 0, w0)
        h = p["h"]
        if Lt > 0:
            w_eq = (W - w0) / math.log(W / w0) if W > w0 else w0
            g.segmentos += [Segmento("difusor_e", "entrada", "c0", w_eq, h, Lt, nota="difusor (largura equivalente)"),
                            Segmento("corpo", "c0", "c1", W, h, L),
                            Segmento("difusor_s", "c1", "saida", w_eq, h, Lt, nota="difusor (largura equivalente)")]
        else:
            Lc = W if forma == "circular" else L
            g.segmentos.append(Segmento("corpo", "entrada", "saida", W * (math.pi / 4 if forma == "circular" else 0.5 if forma == "losango" else 1),
                                        h, Lc, nota="largura média equivalente"))
        _cota_linear(g, (-L / 2 if forma != "circular" else -W / 2, -W / 2), (L / 2 if forma != "circular" else W / 2, -W / 2),
                     L if forma != "circular" else W, "L", -W * 0.15)
        _cota_linear(g, (L / 2 if forma != "circular" else W / 2, -W / 2), (L / 2 if forma != "circular" else W / 2, W / 2), W, "W", W * 0.12)
        if forma == "retangular" and p["chanfro"] > 0:
            g.cotas.append(Cota("nota", (L / 2 - p["chanfro"], W / 2), (L / 2, W / 2), p["chanfro"], "µm", "chanfro 45°"))
        if Lt > 0:
            g.cotas.append(Cota("angulo", (xin, 0), (x_e, W / 2), p["ang"], "°", "θ difusor"))
        return g

    def analisar(self, p, ctx):
        out = []
        h, W = p["h"], p["W"]
        vao = p["passo_pilar"] - p["d_pilar"] if int(p["pilares"]) else W
        razao = vao / h
        st = "ok" if razao <= 10 else "atencao" if razao <= 20 else "erro"
        out.append(Achado("Colapso do teto (PDMS)", f"vão livre/altura = {razao:.3g}" +
                          ("" if st == "ok" else " — acima da regra empírica de ~10; use pilares ou teto mais rígido"),
                          st, ("delamarche1997", "hui2002")))
        Q = ctx.Q("corpo")
        if Q:
            V = (p["L"] * W * h) * 1e-18 if self.FORMAS[int(p["forma"])] != "circular" else math.pi * (W / 2) ** 2 * h * 1e-18
            out.append(Achado("Tempo de residência", f"V/Q = {V/abs(Q):.3g} s (volume {V*1e12:.3g} nL)", "info"))
        if p["ang"] > 60 and self.FORMAS[int(p["forma"])] == "retangular":
            out.append(Achado("Difusor", f"θ = {p['ang']:g}° > 60°: zonas de recirculação/estagnação nos cantos; bolhas ficam presas",
                              "atencao"))
        return out


# ══════════════════════════════════════════════════════════════════════════
class Porta_(Estrutura):
    tipo, nome, categoria = "porta", "Porta / furo de acesso", "Interfaces"
    descricao = ("Furo passante para tubo ou reservatório. Diâmetros de punção usuais 0,5/0,75/1,0/1,5 mm; "
                 "em termoplástico, chanfro de entrada guia o tubo e reduz bolhas. A condição de contorno "
                 "(pressão, vazão ou saída livre) é definida aqui.")
    refs = ("juang2022",)
    CONDICOES = ("pressão imposta", "vazão imposta", "saída (atmosfera)", "fechada")

    @classmethod
    def parametros(cls):
        return [Param("D", "Diâmetro do furo", 750, minimo=100, passo=50),
                Param("chanfro", "Chanfro de entrada (diâmetro)", 0, minimo=0, passo=50, dica="0 = sem chanfro."),
                Param("condicao", "Condição", 2, "", 0, 3, 1, inteiro=True, opcoes=cls.CONDICOES),
                Param("valor", "Valor (kPa ou µL/min)", 10, "", -1e4, 1e6, 1),
                Param("u_valor", "Incerteza do valor (%)", 1, "%", 0, 100, 0.5,
                      dica="Controlador de pressão típico ±0,1–1 %; bomba de seringa ±0,35–2 %."),
                Param("fase", "Fluido que entra", 0, "", 0, 1, 1, inteiro=True, opcoes=("fase contínua", "fase dispersa"))]

    def gerar(self, p):
        g = Geometria()
        D = p["D"]
        g.add("furos", circulo(0, 0, D / 2))
        g.add("fluido", circulo(0, 0, D / 2 + 50))
        if p["chanfro"] > D:
            g.cotas.append(Cota("diametro", (-p["chanfro"] / 2, 0), (p["chanfro"] / 2, 0), p["chanfro"], "µm", "chanfro"))
        g.portas["p"] = Porta("p", 0, 0, 0, D)
        g.cotas.append(Cota("diametro", (-D / 2, 0), (D / 2, 0), D, "µm", ""))
        return g


# ══════════════════════════════════════════════════════════════════════════
class Herringbone(Estrutura):
    tipo, nome, categoria = "herringbone", "Misturador espinha de peixe (SHM)", "Mistura"
    descricao = ("Sulcos em V assimétricos no piso geram escoamento helicoidal; a inversão a cada meio ciclo "
                 "produz advecção caótica e L_mix ≈ λ ln(Pe) (stroock2002). Os sulcos ficam na camada "
                 "'sulcos' (segunda profundidade).")
    refs = ("stroock2002",)

    @classmethod
    def parametros(cls):
        return [Param("w", "Largura do canal", 200, minimo=20, passo=10),
                Param("h", "Altura do canal", 80, minimo=5, passo=5),
                Param("d_sulco", "Profundidade do sulco", 20, minimo=1, passo=1),
                Param("w_sulco", "Largura do sulco", 50, minimo=5, passo=5),
                Param("passo", "Passo entre sulcos", 100, minimo=10, passo=5),
                Param("ang", "Ângulo do sulco", 45, "°", 15, 75, 5),
                Param("assim", "Assimetria (ápice)", 0.667, "", 0.5, 0.9, 0.01, dica="Fração da largura; Stroock usa 2/3."),
                Param("por_meio", "Sulcos por meio ciclo", 6, "", 1, 30, 1, inteiro=True),
                Param("ciclos", "Ciclos", 8, "", 1, 100, 1, inteiro=True)]

    def gerar(self, p):
        w, h = p["w"], p["h"]
        n = int(p["por_meio"]) * 2 * int(p["ciclos"])
        pg = p["passo"]
        tg = math.tan(math.radians(p["ang"]))
        L = n * pg + w / tg + pg
        g = Geometria()
        canal = retangulo(0, -w / 2, L, w / 2)
        g.add("fluido", canal)
        sulcos = []
        for j in range(n):
            k = j // int(p["por_meio"])
            ya = -w / 2 + w * (p["assim"] if k % 2 == 0 else 1 - p["assim"])
            x0 = j * pg + pg / 2
            xa = x0 + (ya + w / 2) / tg
            x1 = xa - (w / 2 - ya) / tg
            linha = LineString([(x0, -w / 2 - 1), (xa, ya), (x1, w / 2 + 1)])
            sulcos.append(linha.buffer(p["w_sulco"] / 2, cap_style="flat", join_style="mitre").intersection(canal))
        for s in sulcos:
            g.add("sulcos", s)
        g.portas["a"] = Porta("a", 0, 0, 180, w)
        g.portas["b"] = Porta("b", L, 0, 0, w)
        fr = min(1.0, p["w_sulco"] / pg)
        h_eff = h + p["d_sulco"] * fr
        g.segmentos.append(Segmento("shm", "a", "b", w, h_eff, L,
                                    nota=f"altura equivalente h + d·(w_s/passo) = {h_eff:.3g} µm (aproximação; confirme no N1)"))
        _cota_linear(g, (0, w / 2), (L, w / 2), L, "L", 2 * w)
        _cota_linear(g, (pg / 2, -w / 2), (pg * 1.5, -w / 2), pg, "passo", -w)
        g.cotas.append(Cota("angulo", (pg / 2, -w / 2), (pg / 2 + (w * p["assim"]) / tg, -w / 2 + w * p["assim"]), p["ang"], "°", "θ"))
        if p["d_sulco"] / h > 0.4:
            g.notas.append("Sulco mais fundo que 40 % da altura: o escoamento pode se desviar para os sulcos.")
        return g

    def analisar(self, p, ctx):
        Q = ctx.Q("shm")
        if Q is None:
            return []
        w, h = p["w"] * UM, p["h"] * UM
        U = abs(Q) / (w * h)
        Pe = fen.peclet(U, w, ctx.D)
        lam = 2 * p["por_meio"] * p["passo"] * UM
        Lm = fen.comprimento_mistura_sh(U, w, ctx.D, lam)
        Ltot = (2 * p["por_meio"] * p["ciclos"] * p["passo"]) * UM
        Ld = fen.comprimento_mistura_difusiva(U, w, ctx.D)
        return [Achado("Péclet", f"Pe = {Pe:.3g}", "info"),
                Achado("Comprimento de mistura", f"L_mix ≈ λ ln Pe = {inc.nominal(Lm)*1e3:.3g} mm (só difusão: {Ld*1e3:.3g} mm)",
                       "ok" if inc.nominal(Lm) < Ltot else "atencao", ("stroock2002",)),
                Achado("Ciclos necessários", f"≈ {math.ceil(inc.nominal(Lm)/lam)} de {int(p['ciclos'])}", "info", ("stroock2002",))]


# ══════════════════════════════════════════════════════════════════════════
class MatrizDLD(Estrutura):
    tipo, nome, categoria = "dld", "Matriz DLD (deslocamento lateral determinístico)", "Separação"
    descricao = ("Pilares com fileiras deslocadas de ε·λ: partículas maiores que D_c seguem o deslocamento "
                 "(modo 'bump'), menores ziguezagueiam. D_c = 1,4 G ε^0,48 (regra de Davis; mcgrath2014). "
                 "Resistência estimada por fileiras de frestas em série — confirme no N1.")
    refs = ("huang2004", "mcgrath2014")

    @classmethod
    def parametros(cls):
        return [Param("Dp", "Diâmetro do pilar", 20, minimo=2, passo=1),
                Param("G", "Fresta", 15, minimo=1, passo=1),
                Param("N", "Período (1/ε)", 20, "", 3, 200, 1, inteiro=True),
                Param("colunas", "Pilares por fileira", 20, "", 2, 500, 1, inteiro=True),
                Param("fileiras", "Fileiras", 60, "", 2, 5000, 1, inteiro=True),
                Param("h", "Altura", 30, minimo=1, passo=1)]

    def gerar(self, p):
        Dp, G = p["Dp"], p["G"]
        lam = Dp + G
        eps = 1 / int(p["N"])
        W = int(p["colunas"]) * lam
        L = int(p["fileiras"]) * lam
        g = Geometria()
        area = retangulo(0, 0, L + lam, W)
        furos = []
        for k in range(int(p["fileiras"])):
            x = (k + 1) * lam
            desl = (k * eps * lam) % lam
            for m in range(int(p["colunas"]) + 1):
                y = m * lam + desl
                if Dp / 2 < y < W - Dp / 2:
                    furos.append(circulo(x, y, Dp / 2, 20))
        from shapely.ops import unary_union
        g.add("fluido", area.difference(unary_union(furos)))
        g.portas["a"] = Porta("a", 0, W / 2, 180, W)
        g.portas["b"] = Porta("b", L + lam, W / 2, 0, W)
        n_frestas = int(p["colunas"])
        # cada fileira = n frestas G × h × D_p em paralelo; as fileiras ficam em série.
        R_fresta = hid.R_retangular(1.0, G, p["h"], Dp) / n_frestas
        R_equiv = hid.R_retangular(1.0, G * n_frestas, p["h"], Dp)
        g.segmentos.append(Segmento("dld", "a", "b", G * n_frestas, p["h"], int(p["fileiras"]) * Dp,
                                    fator_secao=R_fresta / R_equiv,
                                    nota="fileiras de frestas em série, frestas em paralelo (aproximação de rede; confirme no N1)"))
        _cota_linear(g, (lam - Dp / 2, -lam), (lam + Dp / 2, -lam), Dp, "D_p", 0)
        _cota_linear(g, (lam, Dp / 2 + (0)), (lam, Dp / 2 + G), G, "G", -lam)
        g.notas.append(f"ε = 1/{int(p['N'])}; λ = {lam:g} µm; {len(furos)} pilares.")
        return g

    def analisar(self, p, ctx):
        G = p["G"] * UM
        eps = 1 / int(p["N"])
        Dc = fen.dld_diametro_critico(G, eps)
        out = [Achado("Diâmetro crítico", f"D_c = 1,4 G ε^0,48 = {Dc*1e6:.3g} µm (ε = {eps:.3g})", "ok", ("mcgrath2014",))]
        if not (0.01 <= eps <= 0.1):
            out.append(Achado("Faixa da correlação", "ε fora de 0,01–0,1, onde a regra de Davis foi ajustada", "atencao", ("mcgrath2014",)))
        if p["h"] / p["G"] < 1:
            out.append(Achado("Altura", "h < G: partículas ficam confinadas pela altura, a regra de Davis assume h ≳ G", "atencao"))
        return out


# ══════════════════════════════════════════════════════════════════════════
class ValvulaQuake(Estrutura):
    tipo, nome, categoria = "valvula", "Válvula de membrana (Quake)", "Controle"
    descricao = ("Linha pneumática (camada 'controle') cruza o canal de fluido; a membrana de PDMS deflete e "
                 "fecha o canal (unger2000). Pressão de fechamento estimada pela deflexão de placa de Mindlin "
                 "engastada, u_max(p) = h (shidhore2017). Canal de fluido precisa de perfil arredondado para "
                 "vedar os cantos (unger2000).")
    refs = ("unger2000", "shidhore2017")

    @classmethod
    def parametros(cls):
        return [Param("wf", "Largura do canal de fluido", 100, minimo=10, passo=5),
                Param("hf", "Altura do canal de fluido", 12, minimo=1, passo=1),
                Param("wc", "Largura da linha de controle", 200, minimo=10, passo=10),
                Param("tm", "Espessura da membrana", 25, minimo=2, passo=1),
                Param("Lf", "Comprimento do canal", 2000, minimo=100, passo=100),
                Param("Lc", "Comprimento da linha de controle", 1500, minimo=100, passo=100),
                Param("perfil", "Perfil do canal", 1, "", 0, 1, 1, inteiro=True, opcoes=("retangular", "arredondado"))]

    def gerar(self, p):
        wf, wc = p["wf"], p["wc"]
        g = Geometria()
        g.add("fluido", retangulo(-p["Lf"] / 2, -wf / 2, p["Lf"] / 2, wf / 2))
        g.add("controle", retangulo(-wc / 2, -p["Lc"] / 2, wc / 2, p["Lc"] / 2))
        g.portas["a"] = Porta("a", -p["Lf"] / 2, 0, 180, wf)
        g.portas["b"] = Porta("b", p["Lf"] / 2, 0, 0, wf)
        g.portas["ctrl"] = Porta("ctrl", 0, p["Lc"] / 2, 90, wc, "controle")
        g.segmentos.append(Segmento("valvula", "a", "b", wf, p["hf"], p["Lf"],
                                    fator_secao=1.5 if int(p["perfil"]) else 1.0,
                                    nota="perfil arredondado ≈ semi-elíptico: R ≈ 1,5 × R retangular"))
        _cota_linear(g, (-wc / 2, -wf / 2), (wc / 2, -wf / 2), wc, "w_c", -wf)
        _cota_linear(g, (p["Lf"] / 2 * 0.6, -wf / 2), (p["Lf"] / 2 * 0.6, wf / 2), wf, "w_f", wf)
        return g

    def analisar(self, p, ctx):
        if ctx.E is None:
            return []
        w, h, t = p["wf"] * UM, p["hf"] * UM, p["tm"] * UM
        E, nu = ctx.E, ctx.nu
        u1 = fen.deflexao_maxima_mindlin(1.0, w, E, nu, t)       # deflexão por Pa
        p_f = h / u1
        out = [Achado("Pressão de fechamento", f"≈ {inc.nominal(p_f)/1e3:.3g} kPa (placa engastada, sem pré-tensão; linear)",
                      "info", ("shidhore2017", "unger2000"))]
        if u1 * p_f > 0.3 * t:
            out.append(Achado("Regime de membrana", "deflexão > 30 % da espessura: o estiramento (Föppl–von Kármán) passa a "
                              "dominar e a pressão real é maior que a estimada", "atencao", ("shidhore2017",)))
        if not int(p["perfil"]):
            out.append(Achado("Vedação", "canal retangular não veda nos cantos: use perfil arredondado (refluxo de resiste positivo)",
                              "erro", ("unger2000",)))
        if p["wc"] < p["wf"]:
            out.append(Achado("Linha de controle", "mais estreita que o canal: a membrana não cobre a largura toda", "atencao"))
        return out


# ══════════════════════════════════════════════════════════════════════════
class ContracaoExpansao(Estrutura):
    tipo, nome, categoria = "contracao", "Contração–expansão", "Separação"
    descricao = ("Sequência de trechos estreitos e largos: vórtices de expansão e focalização inercial; também "
                 "usada como restritor/filtro. Trechos em série na rede.")
    refs = ("dicarlo2009",)

    @classmethod
    def parametros(cls):
        return [Param("n", "Unidades", 10, "", 1, 200, 1, inteiro=True),
                Param("we", "Largura estreita", 50, minimo=5, passo=5),
                Param("Le", "Comprimento estreito", 200, minimo=5, passo=10),
                Param("wl", "Largura larga", 300, minimo=5, passo=10),
                Param("Ll", "Comprimento largo", 400, minimo=5, passo=10),
                Param("h", "Altura", 50, minimo=1, passo=5)]

    def gerar(self, p):
        g = Geometria()
        x = 0.0
        for i in range(int(p["n"])):
            g.add("fluido", retangulo(x, -p["we"] / 2, x + p["Le"], p["we"] / 2)); x += p["Le"]
            g.add("fluido", retangulo(x, -p["wl"] / 2, x + p["Ll"], p["wl"] / 2)); x += p["Ll"]
        g.portas["a"] = Porta("a", 0, 0, 180, p["we"])
        g.portas["b"] = Porta("b", x, 0, 0, p["wl"])
        n = int(p["n"])
        g.segmentos += [Segmento("estreitos", "a", "m", p["we"], p["h"], n * p["Le"]),
                        Segmento("largos", "m", "b", p["wl"], p["h"], n * p["Ll"])]
        _cota_linear(g, (0, -p["wl"] / 2), (p["Le"], -p["wl"] / 2), p["Le"], "L_e", -p["wl"] / 2)
        _cota_linear(g, (p["Le"], p["wl"] / 2), (p["Le"] + p["Ll"], p["wl"] / 2), p["Ll"], "L_l", p["wl"] / 2)
        return g


# ══════════════════════════════════════════════════════════════════════════
class DivisorBinario(Estrutura):
    tipo, nome, categoria = "divisor", "Divisor em árvore (1 → 2ⁿ)", "Distribuição"
    descricao = ("Bifurcações simétricas para dividir um fluxo em 2ⁿ saídas iguais (paralelização de "
                 "geradores de gotas, câmaras). A uniformidade depende das tolerâncias de fabricação: "
                 "a análise de Monte Carlo mostra o desvio entre saídas.")
    refs = ("oh2012",)

    @classmethod
    def parametros(cls):
        return [Param("niveis", "Níveis", 3, "", 1, 6, 1, inteiro=True),
                Param("w", "Largura", 100, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5),
                Param("Lnivel", "Avanço por nível", 1500, minimo=100, passo=100),
                Param("esp", "Espaçamento final das saídas", 800, minimo=50, passo=50)]

    def gerar(self, p):
        n = int(p["niveis"])
        w, h = p["w"], p["h"]
        g = Geometria()
        S = p["esp"] * 2 ** n
        nos = [("r", 0.0, 0.0)]
        g.portas["entrada"] = Porta("entrada", -p["Lnivel"] * 0.5, 0, 180, w)
        g.add("fluido", faixa([(-p["Lnivel"] * 0.5, 0), (0, 0)], w))
        g.segmentos.append(Segmento("tronco", "entrada", "r", w, h, p["Lnivel"] * 0.5))
        for k in range(n):
            dy = S / 2 ** (k + 2)
            novos = []
            for (nome, x, y) in nos:
                for s, suf in ((+1, "s"), (-1, "i")):
                    nx, ny = x + p["Lnivel"], y + s * dy
                    pts = [(x, y), (x + p["Lnivel"] * 0.3, y), (x + p["Lnivel"] * 0.3, ny), (nx, ny)]
                    g.add("fluido", faixa(pts, w))
                    filho = nome + suf
                    g.segmentos.append(Segmento(f"r{filho}", nome, filho, w, h, LineString(pts).length))
                    novos.append((filho, nx, ny))
            nos = novos
        for i, (nome, x, y) in enumerate(sorted(nos, key=lambda t: -t[2])):
            g.portas[f"s{i+1}"] = Porta(f"s{i+1}", x, y, 0, w)
            # o nó final da árvore é a própria porta
            for s in g.segmentos:
                if s.b == nome:
                    s.b = f"s{i+1}"
        g.add("fluido", circulo(0, 0, w / 2))
        _cota_linear(g, (0, -S / 2 - w), (p["Lnivel"], -S / 2 - w), p["Lnivel"], "avanço", 0)
        return g


# ══════════════════════════════════════════════════════════════════════════
class GeradorGradiente(Estrutura):
    tipo, nome, categoria = "gradiente", "Gerador de gradiente (árvore de Jeon)", "Mistura"
    descricao = ("Duas soluções entram, são divididas e recombinadas em níveis com serpentinas de mistura; "
                 "cada saída tem concentração diferente, formando um gradiente (jeon2000). A concentração "
                 "de cada nó é a média ponderada pela vazão, válida se cada serpentina for maior que L_mix.")
    refs = ("jeon2000",)

    @classmethod
    def parametros(cls):
        return [Param("niveis", "Níveis de mistura", 3, "", 1, 6, 1, inteiro=True),
                Param("w", "Largura", 50, minimo=5, passo=5),
                Param("h", "Altura", 50, minimo=1, passo=5),
                Param("esp", "Espaçamento entre ramos", 600, minimo=100, passo=50),
                Param("Ls", "Comprimento de cada serpentina", 6000, minimo=200, passo=200),
                Param("alt", "Altura de cada nível", 1500, minimo=200, passo=100)]

    @staticmethod
    def _zigue(x, y, alt, esp, Ls, w):
        """Serpentina vertical (curvas em U de raio r = 2w) entre y e y − alt, com comprimento ≈ Ls.
        A largura das fileiras é limitada a 0,6·esp; se não couber, o comprimento desenhado fica menor e é ele
        que entra na rede (desenho e rede sempre iguais)."""
        r = 2.0 * w
        a0, a1 = y - alt * 0.08, y - alt * 0.92
        H = a0 - a1
        n = max(1, int(H // (2 * r)) + 1)
        Lz = max(Ls - alt * 0.16, H)
        Lrow = min(max((Lz - (n - 1) * math.pi * r) / n, 2 * r), 0.6 * esp)
        pts = [(x, y), (x, a0), (x - Lrow / 2, a0)]
        lado = -1
        for i in range(n - 1):
            yi = a0 - 2 * r * i
            cx = x + lado * Lrow / 2
            arc_ = arco(cx, yi - r, r, 90, 270) if lado < 0 else arco(cx, yi - r, r, 90, -90)
            pts += arc_[1:]
            lado = -lado
            pts.append((x + lado * Lrow / 2, yi - 2 * r))
        yf = a0 - 2 * r * (n - 1)
        pts[-1] = (x, yf)            # a última fileira termina no eixo: sem toco morto
        pts.append((x, y - alt))
        return pts

    @staticmethod
    def _xs(m, esp):
        return [(i - (m - 1) / 2) * esp for i in range(m)]

    def gerar(self, p):
        nv = int(p["niveis"]); w, h, esp, alt = p["w"], p["h"], p["esp"], p["alt"]
        g = Geometria()
        m0 = 2
        xs_prev = self._xs(m0, esp * (nv + 1) / 1)
        g.portas["A"] = Porta("A", xs_prev[0], alt * 0.5, 90, w)
        g.portas["B"] = Porta("B", xs_prev[1], alt * 0.5, 90, w)
        for x in xs_prev:   # trechos de entrada até o primeiro barramento
            g.add("fluido", faixa([(x, alt * 0.5), (x, 0)], w))
        nos_prev = ["A", "B"]
        y = 0.0
        for k in range(1, nv + 1):
            m = 2 + k
            xs = self._xs(m, esp * (nv + 1) / (m - 1) * 1)
            # barramento horizontal no nível k
            pos = sorted([(x, f"in{k}_{i}") for i, x in enumerate(xs_prev)] + [(x, f"out{k}_{i}") for i, x in enumerate(xs)])
            g.add("fluido", faixa([(pos[0][0], y), (pos[-1][0], y)], w))
            for (xa, na), (xb, nb) in zip(pos, pos[1:]):
                # pontos coincidentes no barramento viram junção de comprimento desprezível
                g.segmentos.append(Segmento(f"bar{k}_{na}_{nb}", f"b{k}_{na}", f"b{k}_{nb}", w, h, max(xb - xa, w / 2),
                                            deformavel=xb - xa > 1e-9))
            for i, xp in enumerate(xs_prev):   # ligação do nível anterior ao barramento
                Llig = alt * 0.5 if k == 1 else w / 2
                g.segmentos.append(Segmento(f"lig{k}_{i}", nos_prev[i], f"b{k}_in{k}_{i}", w, h, Llig, deformavel=k == 1,
                                            nota="trecho de entrada" if k == 1 else "junção (comprimento desprezível)"))
            novos = []
            for i, x in enumerate(xs):          # serpentinas descendo
                zig = self._zigue(x, y, alt, esp, p["Ls"], w)
                g.add("fluido", faixa(zig, w))
                Lz = LineString(zig).length
                g.segmentos.append(Segmento(f"serp{k}_{i}", f"b{k}_out{k}_{i}", f"n{k}_{i}", w, h, Lz,
                                            nota="serpentina de mistura (comprimento desenhado)"))
                novos.append(f"n{k}_{i}")
            xs_prev, nos_prev = xs, novos
            y -= alt
        for i, x in enumerate(xs_prev):
            g.portas[f"s{i+1}"] = Porta(f"s{i+1}", x, y, 270, w)
            for s in g.segmentos:
                if s.b == nos_prev[i]:
                    s.b = f"s{i+1}"
        g.notas.append(f"{len(xs_prev)} saídas; ligue-as a um canal largo de observação ou a portas individuais.")
        return g

    def analisar(self, p, ctx):
        Q = ctx.Q(f"serp1_0")
        if Q is None:
            return []
        w, h = p["w"] * UM, p["h"] * UM
        U = abs(Q) / (w * h)
        Lmix = fen.comprimento_mistura_difusiva(U, w, ctx.D)
        Ls = p["Ls"] * UM
        return [Achado("Mistura por serpentina", f"L_mix ≈ {Lmix*1e3:.3g} mm vs serpentina {Ls*1e3:.3g} mm",
                       "ok" if Lmix < Ls else "erro", ("jeon2000", "squires2005"))]


ESTRUTURAS: dict[str, type[Estrutura]] = {c.tipo: c for c in (
    CanalReto, Serpentina, Espiral, JuncaoT, FlowFocusing, JuncaoY, Camara, Porta_, Herringbone,
    MatrizDLD, ValvulaQuake, ContracaoExpansao, DivisorBinario, GeradorGradiente)}
