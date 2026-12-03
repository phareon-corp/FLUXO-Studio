"""Ligação N0 → N1: vazões das entradas a partir da rede e assinatura da geometria."""
from __future__ import annotations

import json


def vazoes_entrada(chip, relatorio) -> dict[str, float]:
    """Vazão que entra no chip por porta (m³/s), da solução N0 — vale para pressão ou vazão imposta."""
    if relatorio is None or relatorio.res is None:
        return {}
    out = {}
    for inst in chip.instancias:
        if inst.tipo != "porta":
            continue
        q = 0.0
        for c in relatorio.circ.canais:
            if c.a == inst.id:
                q += relatorio.res.Q[c.nome]
            if c.b == inst.id:
                q -= relatorio.res.Q[c.nome]
        out[inst.id] = q
    return out


def assinatura_geometria(chip) -> str:
    """Muda só quando muda o que afeta a malha/o campo-base (não o valor das bombas)."""
    d = json.loads(chip.para_json())
    for i in d["instancias"]:
        if i["tipo"] == "porta":
            for k in ("valor", "u_valor", "fase"):
                i["params"].pop(k, None)
    for k in ("nome", "fluido", "fluido_disperso", "D_especie", "temperatura", "incerteza_fabricacao", "T_cura"):
        d.pop(k, None)
    return json.dumps(d, sort_keys=True)


def gotas_juncao_t(chip, relatorio) -> list[dict]:
    """Parâmetros de gota (modelo de Garstecki) de cada junção T em espremimento, para a visualização."""
    from ..fisica import fenomenos as fen
    if relatorio is None or relatorio.res is None:
        return []
    out = []
    ctxs = chip.contexto(relatorio.res, relatorio.mapa)
    for inst in chip.instancias:
        if inst.tipo != "juncao_t":
            continue
        ctx = ctxs[inst.id]
        Qc, Qd = ctx.Q("continua"), ctx.Q("dispersa")
        if not Qc or not Qd or Qc <= 0 or Qd <= 0:
            continue
        p = inst.p()
        wc, h = p["wc"] * 1e-6, p["h"] * 1e-6
        Ca = fen.capilar(ctx.mu, Qc / (wc * h), ctx.gamma)
        L = fen.gota_T_squeezing(Qd, Qc, wc, p["alfa"])
        V = fen.volume_tampao(L, wc, h)
        out.append({"inst": inst.id, "origem": (inst.x, inst.y), "L": L * 1e6, "w": p["wc"], "f": Qd / V,
                    "Ca": Ca, "valido": Ca < fen.CA_SQUEEZING})
    return out
