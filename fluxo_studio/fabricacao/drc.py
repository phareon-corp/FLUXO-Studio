"""Verificação de regras de projeto (DRC) do chip contra o processo de fabricação.

Regras geométricas (largura, parede, raio interno, borda, furos, aspecto,
camadas, grade) e regras físicas que dependem da solução da rede (pressão ×
colagem, deformação do teto, refluxo, compatibilidade química).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from shapely.geometry import Point
from shapely.ops import unary_union

from ..dados import materiais as mat
from ..fisica import fenomenos as fen
from ..geometria.base import poligonos
from ..geometria.biblioteca import ESTRUTURAS


@dataclass
class Violacao:
    regra: str
    status: str          # erro | atencao | info | ok
    texto: str
    onde: tuple | None = None
    refs: tuple = ()
    alvo: str = ""       # id da instância/conexão


def agrupar(vs: list[Violacao]) -> list[Violacao]:
    """Junta violações iguais (mesma regra e texto) numa linha com a contagem."""
    out, idx = [], {}
    for v in vs:
        k = (v.regra, v.status, v.texto, v.alvo)
        if k in idx:
            idx[k][1] += 1
        else:
            idx[k] = [v, 1]
            out.append(k)
    res = []
    for k in out:
        v, n = idx[k]
        if n > 1:
            v = Violacao(v.regra, v.status, f"{v.texto} (×{n})", v.onde, v.refs, v.alvo)
        res.append(v)
    return res


def drc_geometria(chip) -> list[Violacao]:
    return agrupar(_drc_geometria(chip))


def _drc_geometria(chip) -> list[Violacao]:
    pr = chip.proc()
    out: list[Violacao] = []
    if chip.material not in pr.materiais:
        out.append(Violacao("Material × processo", "erro",
                            f"{chip.material_corpo().nome} não é fabricado por {pr.nome} (aceita: {', '.join(pr.materiais)})."))
    geos = chip.geometrias()
    # larguras e aspecto
    for inst in chip.instancias:
        g = geos[inst.id]
        for s in g.segmentos:
            if s.w < pr.min_largura - 1e-9:
                out.append(Violacao("Largura mínima", "erro", f"{inst.id}/{s.nome}: w = {s.w:g} µm < {pr.min_largura:g} µm",
                                    _centro(g), (pr.fontes.get("min_largura", ""),), inst.id))
            h = chip.h_camadas.get(s.camada, s.h)
            if h / max(s.w, 1e-9) > pr.max_aspecto:
                out.append(Violacao("Razão de aspecto", "erro", f"{inst.id}/{s.nome}: h/w = {h/s.w:.3g} > {pr.max_aspecto:g}",
                                    _centro(g), (pr.fontes.get("max_aspecto", ""),), inst.id))
            if chip.material == "pdms" and s.w / max(h, 1e-9) > 20 and inst.tipo != "camara":
                out.append(Violacao("Colapso do teto", "atencao",
                                    f"{inst.id}/{s.nome}: w/h = {s.w/h:.3g} > 20 — risco de o teto de PDMS colar no fundo",
                                    _centro(g), ("delamarche1997",), inst.id))
        for n in g.notas:
            if "risco" in n or "Parede" in n or "Sulco" in n:
                out.append(Violacao("Nota da estrutura", "atencao", f"{inst.id}: {n}", _centro(g), (), inst.id))
        if inst.tipo == "porta":
            D = inst.p()["D"]
            if D < pr.furo_min:
                out.append(Violacao("Furo mínimo", "erro", f"{inst.id}: Ø {D:g} µm < {pr.furo_min:g} µm", (inst.x, inst.y), (), inst.id))
        if inst.tipo in ("herringbone",) and not pr.multicamada:
            out.append(Violacao("Multicamada", "erro", f"{inst.id}: sulcos exigem segunda profundidade; {pr.nome} não faz",
                                _centro(g), (), inst.id))
        if inst.tipo == "valvula" and chip.material != "pdms":
            out.append(Violacao("Válvula de membrana", "erro", f"{inst.id}: exige membrana elastomérica (PDMS) e litografia multicamada",
                                _centro(g), ("unger2000",), inst.id))
    for c in chip.conexoes:
        if c.w < pr.min_largura - 1e-9:
            out.append(Violacao("Largura mínima", "erro", f"conexão {c.id}: w = {c.w:g} µm < {pr.min_largura:g} µm", None, (), c.id))
        if pr.min_raio_interno > 0 and 0 < c.raio < pr.min_raio_interno:
            out.append(Violacao("Raio de curva", "atencao", f"conexão {c.id}: raio {c.raio:g} µm < raio da ferramenta {pr.min_raio_interno:g} µm",
                                None, (), c.id))
    tot = chip.geometria_total()
    fluido = tot.uniao("fluido")
    if not fluido.is_empty:
        # parede mínima: abertura morfológica do MATERIAL entre canais; o que some é parede mais fina que
        # o espaço mínimo. Resíduos de canto (junções) são pequenos e compactos — ficam de fora pelo
        # critério de alongamento (comprimento > 3 × espaço mínimo).
        sm = pr.min_espaco
        material = chip.contorno().difference(fluido)
        aberto = material.buffer(-sm / 2, quad_segs=8).buffer(sm / 2, quad_segs=8)
        fino = material.difference(aberto.buffer(0.5))
        for poly in poligonos(fino):
            if poly.area < 0.5 * sm * sm:
                continue
            r = poly.minimum_rotated_rectangle
            xs, ys = r.exterior.coords.xy
            lados = sorted({round(((xs[i+1]-xs[i])**2 + (ys[i+1]-ys[i])**2) ** 0.5, 6) for i in range(4)})
            if lados and lados[-1] > 3 * sm:
                c = poly.representative_point()
                out.append(Violacao("Parede mínima", "erro", f"parede mais fina que {sm:g} µm ao longo de {lados[-1]:.0f} µm",
                                    (c.x, c.y), (pr.fontes.get("min_largura", ""),)))
        # raio interno (fresa): região que a ferramenta não alcança
        if pr.min_raio_interno > 0:
            r = pr.min_raio_interno
            alcancavel = fluido.buffer(-r, quad_segs=8).buffer(r, quad_segs=8)
            perdido = fluido.difference(alcancavel.buffer(0.5))
            area = sum(p.area for p in poligonos(perdido))
            if area > 0:
                c = perdido.representative_point()
                out.append(Violacao("Raio interno", "atencao",
                                    f"{area/1e6:.3g} mm² de cantos/estruturas que a ferramenta de raio {r:g} µm não alcança "
                                    "(saem arredondados ou não saem)", (c.x, c.y), (pr.fontes.get("min_raio_interno", ""),)))
        # borda do chip
        cont = chip.contorno()
        miolo = cont.buffer(-pr.borda_min)
        tudo = unary_union([fluido, tot.uniao("furos")])
        fora = tudo.difference(cont)
        if not fora.is_empty and fora.area > 1:
            c = fora.representative_point()
            out.append(Violacao("Fora do chip", "erro", "estrutura além do contorno do chip", (c.x, c.y)))
        perto = fluido.difference(miolo)
        if not perto.is_empty and perto.area > 1:
            c = perto.representative_point()
            out.append(Violacao("Distância à borda", "atencao", f"estrutura a menos de {pr.borda_min/1000:g} mm da borda "
                                "(colagem fraca, vazamento)", (c.x, c.y)))
    # cruzamento de canais: geometrias que se sobrepõem sem estarem ligadas pela mesma porta
    out += _cruzamentos(chip, geos)
    # portas sem conexão
    ligadas = {tuple(c.de) for c in chip.conexoes} | {tuple(c.para) for c in chip.conexoes}
    for inst in chip.instancias:
        for n in geos[inst.id].portas:
            if (inst.id, n) not in ligadas:
                if inst.tipo == "porta":
                    out.append(Violacao("Porta isolada", "atencao", f"{inst.id} sem canal ligado", (inst.x, inst.y), (), inst.id))
                else:
                    pt = geos[inst.id].portas[n]
                    out.append(Violacao("Saída aberta", "atencao", f"{inst.id}.{n} não está ligada: o canal termina fechado",
                                        (pt.x, pt.y), (), inst.id))
    # grade (impressão)
    if pr.grade > 0:
        fora_grade = []
        for inst in chip.instancias:
            for p in ESTRUTURAS[inst.tipo].parametros():
                if p.unidade == "µm" and p.nome in inst.p() and (inst.p()[p.nome] % pr.grade) > 1e-6:
                    fora_grade.append(f"{inst.id}.{p.nome}")
        if fora_grade:
            out.append(Violacao("Grade de pixel", "info", f"{len(fora_grade)} cotas fora da grade de {pr.grade:g} µm serão "
                                f"arredondadas na impressão (σ = pixel/√12): {', '.join(fora_grade[:6])}"
                                + ("…" if len(fora_grade) > 6 else ""), None, ("jacobs1992",)))
    # química
    if chip.material == "pdms":
        for chave in {chip.fluido, chip.fluido_disperso}:
            if chave == "silicone50":
                out.append(Violacao("Compatibilidade química", "erro", "óleo de silicone incha o PDMS (mesma química)", None, ("lee2003",)))
    return out


def _cruzamentos(chip, geos) -> list[Violacao]:
    from shapely.strtree import STRtree
    itens = []   # (id, polígono, portas que toca: {(inst, porta)})
    for inst in chip.instancias:
        g = geos[inst.id].uniao("fluido")
        if not g.is_empty:
            itens.append((inst.id, g, {(inst.id, n) for n in geos[inst.id].portas}, 1e9))
    for c in chip.conexoes:
        try:
            poly, _ = chip.geometria_conexao(c, geos)
        except (KeyError, StopIteration):
            continue
        itens.append((c.id, poly, {tuple(c.de), tuple(c.para)}, c.w))
    arv = STRtree([it[1] for it in itens])
    out = []
    vistos = set()
    for a, (ida, ga, pa, wa) in enumerate(itens):
        for b in arv.query(ga):
            b = int(b)
            if b <= a:
                continue
            idb, gb, pb, wb = itens[b]
            if pa & pb or ida in {x[0] for x in pb} or idb in {x[0] for x in pa}:
                continue   # ligados (mesma porta ou conexão da própria estrutura)
            inter = ga.intersection(gb)
            if inter.is_empty or inter.area < 0.5 * min(wa, wb) ** 2:
                continue
            k = tuple(sorted((ida, idb)))
            if k in vistos:
                continue
            vistos.add(k)
            c = inter.representative_point()
            out.append(Violacao("Cruzamento de canais", "erro",
                                f"{ida} e {idb} se sobrepõem ({inter.area/1e6:.3g} mm²): os canais se comunicam — curto-circuito "
                                "hidráulico que a rede 1-D não vê", (c.x, c.y), (), ida))
    return out


def drc_fisica(chip, circ, res, mapa) -> list[Violacao]:
    """Regras que dependem da solução: pressão × colagem, deformação, refluxo."""
    pr = chip.proc()
    out = []
    pmax = max([abs(v) for v in res.p.values()] or [0.0])
    lim = pr.resistencia_colagem[0]
    if lim > 0:
        fs = lim / pmax if pmax > 0 else float("inf")
        st = "ok" if fs >= 2 else "atencao" if fs >= 1 else "erro"
        out.append(Violacao("Pressão × colagem", st,
                            f"pressão máxima {pmax/1e3:.3g} kPa; colagem ({pr.colagem}) ≥ {lim/1e3:.3g} kPa → fator de segurança {fs:.3g}",
                            None, (pr.fontes.get("resistencia_colagem", ""),)))
    m = chip.material_corpo()
    if m.classe == "elastomero":
        t = chip.t_teto * 1e-6
        pior = (0, None)
        for c in circ.canais:
            p = max(abs(res.p[c.a]), abs(res.p[c.b]))
            w = c.w[0] if isinstance(c.w, tuple) else float(c.w)
            hv = sum(x.valor if hasattr(x, "valor") else x for x in (c.h if isinstance(c.h, tuple) else (c.h,)))
            u = fen.deflexao_maxima_mindlin(p, w, m.E.valor, m.nu.valor, t)
            if u / hv > pior[0]:
                pior = (u / hv, c.nome)
        if pior[1]:
            st = "ok" if pior[0] < 0.1 else "atencao" if pior[0] < 0.5 else "erro"
            out.append(Violacao("Deformação do teto", st,
                                f"maior deflexão relativa u_max/h = {pior[0]*100:.3g} % em {pior[1]} "
                                "(Shidhore & Christov 2017 já incluem isso na vazão)", None, ("shidhore2017",), pior[1].split("/")[0]))
    if getattr(circ, "fases_instaveis", False):
        out.append(Violacao("Regime de fases", "erro", "a distribuição das fases não converge: com a fase contínua nos canais a "
                            "fase contínua reflui, e sem ela volta a entrar — regime intermitente. Aumente a pressão/vazão da fase "
                            "contínua ou a resistência da entrada dispersa.", None, ("garstecki2006",)))
    # refluxo nas entradas: porta com pressão imposta recebendo fluido
    entra = {}
    for c in circ.canais:
        q = res.Q[c.nome]
        entra[c.b] = entra.get(c.b, 0) + q
        entra[c.a] = entra.get(c.a, 0) - q
    for inst in chip.instancias:
        if inst.tipo == "porta":
            p = inst.p()
            if int(p["condicao"]) == 0 and entra.get(inst.id, 0) > 1e-15:
                out.append(Violacao("Refluxo", "erro", f"{inst.rotulo or inst.id}: o fluido entra na porta em vez de sair dela "
                                    f"({entra[inst.id]*6e10:.3g} µL/min de volta) — aumente a pressão desta entrada",
                                    (inst.x, inst.y), (), inst.id))
    return out


def _centro(g):
    from shapely.ops import unary_union as uu
    gs = [x for v in g.camadas.values() for x in v]
    if not gs:
        return None
    c = uu(gs).centroid
    return (c.x, c.y)
