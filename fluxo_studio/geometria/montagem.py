"""O chip: estruturas posicionadas, conexões, substrato, material, processo e fluidos.

Daqui saem a geometria completa (para desenho, DRC e exportação), a rede
hidráulica com as incertezas de fabricação e o contexto de análise de cada
estrutura. Salvo em JSON (``.fluxo``).
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field

from shapely.geometry import LineString

from ..dados import fluidos as flu
from ..dados import materiais as mat
from ..fabricacao.processos import PROCESSOS
from ..fisica import rede
from ..nucleo.incerteza import Entrada
from .base import Geometria, Segmento, faixa, retangulo
from .biblioteca import ESTRUTURAS, ContextoAnalise, Porta_

UM = 1e-6


@dataclass
class Instancia:
    id: str
    tipo: str
    params: dict
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    espelho: bool = False
    rotulo: str = ""

    def estrutura(self):
        return ESTRUTURAS[self.tipo]()

    def geometria(self) -> Geometria:
        p = ESTRUTURAS[self.tipo].padrao() | self.params
        return self.estrutura().gerar(p).transformar(self.x, self.y, self.rot, self.espelho)

    def p(self):
        return ESTRUTURAS[self.tipo].padrao() | self.params


@dataclass
class Conexao:
    id: str
    de: tuple[str, str]           # (instância, porta)
    para: tuple[str, str]
    w: float = 100.0
    h: float | None = None        # None = profundidade da camada de fluido
    raio: float = 200.0           # raio das curvas (µm)
    rota: str = "auto"            # reta | L | Z | auto
    via: list = field(default_factory=list)   # pontos intermediários manuais


@dataclass
class Chip:
    nome: str = "Chip sem nome"
    largura: float = 25000.0       # µm (25 mm × 75 mm = lâmina de microscópio)
    altura: float = 15000.0
    espessura: float = 4000.0      # µm, corpo
    raio_canto: float = 1000.0
    chanfro_borda: float = 0.0
    furos_fixacao: float = 0.0     # Ø dos furos de fixação nos cantos (0 = sem)
    processo: str = "litografia_macia"
    material: str = "pdms"
    tampa: str = "borosilicato"
    T_cura: float = 65.0           # °C (PDMS)
    t_teto: float = 4000.0         # µm de material sobre os canais
    h_camadas: dict = field(default_factory=lambda: {"fluido": 50.0, "sulcos": 20.0, "controle": 50.0})
    fluido: str = "agua"
    fluido_disperso: str = "oleo_mineral"
    D_especie: float = 5e-10       # m²/s (molécula pequena ≈ 10⁻⁹; proteína ≈ 4·10⁻¹¹)
    temperatura: float = 20.0      # °C
    grade: float = 50.0            # µm (encaixe do editor)
    instancias: list[Instancia] = field(default_factory=list)
    conexoes: list[Conexao] = field(default_factory=list)
    incerteza_fabricacao: bool = True
    perfil_processo: bool = False  # usa a seção real do processo (D, gaussiano, sobrecura) na rede
    sla: tuple = (50.0, 10.0, 30.0, 25.0)   # D_p (µm), E_c, E_0 (mJ/cm²), camada (µm) — calibrar na resina

    # ── persistência ──────────────────────────────────────────────────
    def para_json(self) -> str:
        d = asdict(self)
        return json.dumps(d, ensure_ascii=False, indent=1)

    @classmethod
    def de_json(cls, s: str) -> "Chip":
        d = json.loads(s)
        insts = [Instancia(**i) for i in d.pop("instancias", [])]
        cons = []
        for c in d.pop("conexoes", []):
            c["de"], c["para"] = tuple(c["de"]), tuple(c["para"])
            cons.append(Conexao(**c))
        return cls(**d, instancias=insts, conexoes=cons)

    def inst(self, id_) -> Instancia:
        return next(i for i in self.instancias if i.id == id_)

    def novo_id(self, prefixo: str) -> str:
        n = 1
        ids = {i.id for i in self.instancias} | {c.id for c in self.conexoes}
        while f"{prefixo}{n}" in ids:
            n += 1
        return f"{prefixo}{n}"

    # ── materiais e processo ──────────────────────────────────────────
    def material_corpo(self):
        return mat.pdms(self.T_cura) if self.material == "pdms" else mat.MATERIAIS[self.material]

    def proc(self):
        return PROCESSOS[self.processo]

    def liquido(self):
        return flu.LIQUIDOS[self.fluido]

    # ── geometria ─────────────────────────────────────────────────────
    def geometrias(self) -> dict[str, Geometria]:
        return {i.id: i.geometria() for i in self.instancias}

    def rota_conexao(self, c: Conexao, geos=None) -> list[tuple[float, float]]:
        geos = geos or self.geometrias()
        pa = geos[c.de[0]].portas[c.de[1]]
        pb = geos[c.para[0]].portas[c.para[1]]
        A, B = (pa.x, pa.y), (pb.x, pb.y)
        if c.via:
            return [A, *map(tuple, c.via), B]
        rota = c.rota
        if rota == "auto":
            rota = "reta" if abs(A[0] - B[0]) < 1 or abs(A[1] - B[1]) < 1 else "Z"
        if rota == "reta":
            return [A, B]
        if rota == "L":
            return [A, (B[0], A[1]), B]
        # Z: sai na direção da porta de origem até o meio
        ang = math.radians(pa.angulo)
        if abs(math.cos(ang)) >= abs(math.sin(ang)):
            xm = (A[0] + B[0]) / 2
            return [A, (xm, A[1]), (xm, B[1]), B]
        ym = (A[1] + B[1]) / 2
        return [A, (A[0], ym), (B[0], ym), B]

    def geometria_conexao(self, c: Conexao, geos=None) -> tuple:
        pts = self.rota_conexao(c, geos)
        ls = LineString(pts)
        if c.raio > 0 and len(pts) > 2:
            # filete nas curvas: offset para fora (w/2 + r) e de volta (−r). As pontas são estendidas de r antes,
            # porque o offset negativo recua a ponta reta exatamente r — assim o canal termina na porta.
            def estende(p0, p1, d):
                dx, dy = p0[0] - p1[0], p0[1] - p1[1]
                L = math.hypot(dx, dy) or 1.0
                return (p0[0] + dx / L * d, p0[1] + dy / L * d)
            ext = [estende(pts[0], pts[1], c.raio), *pts[1:-1], estende(pts[-1], pts[-2], c.raio)]
            poly = LineString(ext).buffer(c.w / 2 + c.raio, cap_style="flat", join_style="round", quad_segs=16).buffer(-c.raio, quad_segs=16)
        else:
            poly = faixa(pts, c.w)
        return poly, ls

    def geometria_total(self) -> Geometria:
        geos = self.geometrias()
        tot = Geometria()
        for gid, g in geos.items():
            for k, gs in g.camadas.items():
                tot.camadas.setdefault(k, []).extend(gs)
            tot.cotas += g.cotas
            tot.caminho_central += g.caminho_central
            for n, pt in g.portas.items():
                tot.portas[f"{gid}.{n}"] = pt
        for c in self.conexoes:
            try:
                poly, ls = self.geometria_conexao(c, geos)
            except (KeyError, StopIteration):
                continue
            tot.add("fluido", poly)
            tot.caminho_central.append(ls)
        return tot

    def contorno(self):
        from .base import arredondar
        r = retangulo(0, 0, self.largura, self.altura)
        return arredondar(r, self.raio_canto) if self.raio_canto > 0 else r

    # ── rede hidráulica com incerteza de fabricação ───────────────────
    def _entradas_fabricacao(self):
        pr = self.proc()
        ents = {}
        for camada, h in self.h_camadas.items():
            u = (pr.sigma_prof_rel * h) ** 2 + pr.sigma_prof_abs ** 2
            ents[("h", camada)] = Entrada(f"profundidade {camada}", h * UM, u ** 0.5 * UM if self.incerteza_fabricacao else 0.0,
                                          "m", "normal", f"processo:{pr.chave}")
        ents["w_sis"] = Entrada("viés lateral do processo", 0.0, pr.sigma_lat_sis * UM if self.incerteza_fabricacao else 0.0,
                                "m", "normal", f"processo:{pr.chave}")
        return ents

    def circuito(self) -> tuple[rede.Circuito, dict]:
        """Monta a rede. Devolve (circuito, mapa) com mapa[(inst, segmento)] = nome do canal."""
        pr = self.proc()
        ents = self._entradas_fabricacao()
        liq = self.liquido()
        mu = liq.mu(self.temperatura)
        m = self.material_corpo()
        parede = rede.Parede(m.E, m.nu, self.t_teto * UM) if m.classe == "elastomero" else None
        circ = rede.Circuito()
        mapa = {}
        geos = self.geometrias()
        portas_no = {}
        for inst in self.instancias:
            g = geos[inst.id]
            if inst.tipo == "porta":
                portas_no[(inst.id, "p")] = f"{inst.id}"
                continue
            for s in g.segmentos:
                nome = f"{inst.id}/{s.nome}"
                h_base = self.h_camadas.get(s.camada, 50.0)
                # altura: parcela da camada (correlacionada) + diferença local da estrutura
                h_ent = ents[("h", s.camada)]
                h = (h_ent, (s.h - h_base) * UM) if abs(s.h - h_base) > 1e-9 else h_ent
                w_ale = Entrada(f"largura {nome}", 0.0, pr.sigma_lat_ale * UM if self.incerteza_fabricacao else 0.0,
                                "m", "normal", f"processo:{pr.chave}")
                w = (s.w * UM, ents["w_sis"], w_ale)
                fs = s.fator_secao * self._fator_perfil(s.w, s.h)
                circ.canais.append(rede.Canal(nome, f"{inst.id}:{s.a}", f"{inst.id}:{s.b}", w, h, s.L * UM, mu,
                                              parede if s.deformavel else None, fator_secao=fs, origem=inst.id))
                mapa[(inst.id, s.nome)] = nome
        # conexões entre portas (linhas pneumáticas da camada de controle ficam fora da rede de fluido)
        for c in self.conexoes:
            try:
                pts = self.rota_conexao(c, geos)
            except (KeyError, StopIteration):
                continue
            if "controle" in (geos[c.de[0]].portas[c.de[1]].camada, geos[c.para[0]].portas[c.para[1]].camada):
                continue
            L = max(LineString(pts).length, c.w / 2)   # porta sobre porta: abertura de comprimento ~w/2
            na = portas_no.get(tuple(c.de), f"{c.de[0]}:{c.de[1]}")
            nb = portas_no.get(tuple(c.para), f"{c.para[0]}:{c.para[1]}")
            h_ent = ents[("h", "fluido")]
            h = h_ent if c.h is None else (h_ent, (c.h - self.h_camadas["fluido"]) * UM)
            w_ale = Entrada(f"largura {c.id}", 0.0, pr.sigma_lat_ale * UM if self.incerteza_fabricacao else 0.0,
                            "m", "normal", f"processo:{pr.chave}")
            hc = c.h if c.h is not None else self.h_camadas["fluido"]
            circ.canais.append(rede.Canal(c.id, na, nb, (c.w * UM, ents["w_sis"], w_ale), h, L * UM, mu, parede,
                                          fator_secao=self._fator_perfil(c.w, hc), origem=c.id))
            mapa[(c.id, "conexao")] = c.id
        # condições de contorno nas portas
        nos_rede = set(circ.nos())
        for inst in self.instancias:
            if inst.tipo != "porta" or inst.id not in nos_rede:
                continue
            p = inst.p()
            cond = Porta_.CONDICOES[int(p["condicao"])]
            no = inst.id
            u = abs(p["valor"]) * p["u_valor"] / 100
            if cond == "pressão imposta":
                circ.fontes_p.append(rede.FontePressao(no, Entrada(f"pressão {inst.rotulo or inst.id}", p["valor"] * 1e3, u * 1e3, "Pa",
                                                                    "normal", "usuário")))
            elif cond == "vazão imposta":
                q = p["valor"] * 1e-9 / 60
                circ.fontes_q.append(rede.FonteVazao(no, Entrada(f"vazão {inst.rotulo or inst.id}", q, u * 1e-9 / 60, "m³/s",
                                                                 "normal", "usuário")))
            elif cond == "saída (atmosfera)":
                circ.fontes_p.append(rede.FontePressao(no, 0.0))
        self._atribuir_fases(circ)
        return circ, mapa

    def _atribuir_fases(self, circ: rede.Circuito) -> None:
        """Viscosidade por canal conforme a fase que o percorre.

        Resolve a rede com a fase contínua em tudo, orienta os canais pelas vazões e propaga a
        jusante: um nó só emite fase dispersa se todas as suas entradas forem dispersas; onde as
        fases se encontram (junção), segue a contínua — que é a portadora das gotas. A resistência
        extra das gotas no canal (fuerstman2007) não entra no N0 e é apontada no memorial."""
        dispersas = {i.id for i in self.instancias if i.tipo == "porta" and int(i.p().get("fase", 0)) == 1}
        circ.fases_instaveis = False
        if not dispersas:
            return
        mu_c = flu.LIQUIDOS[self.fluido].mu(self.temperatura)
        mu_d = flu.LIQUIDOS[self.fluido_disperso].mu(self.temperatura)
        historico = []
        for _ in range(8):   # ponto fixo: fases dependem das vazões, que dependem das viscosidades
            r = circ.resolver()
            entra: dict[str, list] = {}
            for c in circ.canais:
                a_, b_ = (c.a, c.b) if r.Q[c.nome] >= 0 else (c.b, c.a)
                entra.setdefault(b_, []).append(a_)
            fase_no: dict[str, str] = {}

            def fase(n, pilha=()):
                if n in fase_no:
                    return fase_no[n]
                if n in dispersas:
                    return "d"
                if n in pilha or n not in entra:
                    return "c"
                fs_ = {fase(a_, pilha + (n,)) for a_ in entra[n]}
                fase_no[n] = "d" if fs_ == {"d"} else "c"
                return fase_no[n]

            atrib = tuple(fase(c.a if r.Q[c.nome] >= 0 else c.b) for c in circ.canais)
            for c, f_ in zip(circ.canais, atrib):
                c.mu = mu_d if f_ == "d" else mu_c
            if historico and atrib == historico[-1]:
                return
            if atrib in historico:
                circ.fases_instaveis = True   # ciclo: regime intermitente, sem solução estacionária de fases
                return
            historico.append(atrib)
        circ.fases_instaveis = True

    def _fator_perfil(self, w_um, h_um) -> float:
        if not self.perfil_processo:
            return 1.0
        from ..fabricacao.simulacoes import fator_processo
        return fator_processo(self.processo, float(w_um), float(h_um), tuple(self.sla))["fator"]

    def contexto(self, res=None, mapa=None) -> dict[str, ContextoAnalise]:
        """Contexto de análise por instância, com as vazões locais da solução da rede."""
        liq = self.liquido()
        m = self.material_corpo()
        ctxs = {}
        for inst in self.instancias:
            Q = {}
            if res is not None:
                for (iid, seg), nome in mapa.items():
                    if iid == inst.id:
                        Q[seg] = res.Q.get(nome)
            try:
                gam = flu.tensao_interfacial(self.fluido, self.fluido_disperso).valor
                mud = flu.LIQUIDOS[self.fluido_disperso].viscosidade.valor
            except KeyError:
                gam, mud = liq.tensao_ar.valor, None
            ctxs[inst.id] = ContextoAnalise(liq.mu(self.temperatura).valor, liq.densidade.valor, self.D_especie, gam, mud,
                                            m.E.valor, m.nu.valor, self.t_teto * UM, Q)
        return ctxs
