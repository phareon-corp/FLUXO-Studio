"""Memorial de cálculo em HTML autocontido (abre offline, imprime em PDF pelo navegador).

Seções: geometria · processo e materiais · hipóteses · equações · grandezas de
entrada · método · resultados com incerteza · orçamento · análises das
estruturas · verificações (DRC) · referências.

Visual Phareon: terreno claro, títulos em Bricolage Grotesque, corpo em Geist,
números em Geist Mono, laranja só para sinal (erro/atenção), cobalto para
matéria (o desenho do chip). Equações renderizadas pelo mathtext do matplotlib.
"""
from __future__ import annotations

import datetime
import html
import io
from functools import lru_cache

from ..dados.referencias import REF
from ..geometria import exportar
from ..nucleo.analise import EQUACOES
from ..ui.theme import tokens

C = tokens.palette("claro")


@lru_cache(maxsize=64)
def eq_svg(tex: str) -> str:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import mathtext
    from matplotlib.font_manager import FontProperties
    matplotlib.rcParams["mathtext.fontset"] = "stix"
    buf = io.BytesIO()
    mathtext.math_to_image(tex, buf, prop=FontProperties(size=13), dpi=72, format="svg", color=C["ink"])
    s = buf.getvalue().decode()
    return s[s.index("<svg"):]


def _e(x):
    return html.escape(str(x))


def _fmt_num(v, un=""):
    if v == 0:
        return f"0 {un}".strip()
    return f"{v:.4g} {un}".strip()


UNID = {"Q": (6e10, "µL/min"), "p": (1e-3, "kPa"), "U": (1e3, "mm/s")}


def _saida(k, inc_obj, mc):
    tipo = k.split("[")[0]
    esc, un = UNID.get(tipo, (1, ""))
    v, u = inc_obj.v * esc, inc_obj.u * esc
    m = mc.get(k)
    mc_txt = ""
    if m:
        mc_txt = f"{m['media']*esc:.4g} ± {2*m['u']*esc:.2g} [{m['p2.5']*esc:.4g}; {m['p97.5']*esc:.4g}]"
    return v, u, un, mc_txt


ESTILO = f"""
:root{{--bg:{C['bg']};--bg2:{C['bg-2']};--bg3:{C['bg-3']};--ink:{C['ink']};--dim:{C['ink-dim']};--faint:{C['ink-faint']};
--accent:{C['accent']};--accent-ink:{C['accent-ink']};--amber:{C['amber']};--line:{C['line']};--line-strong:{C['line-strong']};--cobalt:{C['materia']}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 'Geist',system-ui,sans-serif}}
main{{max-width:1080px;margin:0 auto;padding:48px clamp(16px,4vw,56px) 96px}}
h1{{font:600 40px/1.05 'Bricolage Grotesque',system-ui,sans-serif;letter-spacing:-.03em;margin:8px 0 12px}}
h1 em{{font-family:'Instrument Serif',Georgia,serif;font-weight:400}}
h2{{font:600 22px/1.2 'Bricolage Grotesque',system-ui,sans-serif;letter-spacing:-.02em;margin:48px 0 12px;padding-top:16px;border-top:1px solid var(--line-strong)}}
h3{{font:600 15px/1.3 'Bricolage Grotesque',system-ui,sans-serif;margin:20px 0 6px}}
p,li{{max-width:60ch;color:var(--dim)}}
.eyebrow{{font:500 11px/1 'Geist Mono',monospace;letter-spacing:.2em;text-transform:uppercase;color:var(--faint)}}
.mono,td.n{{font-family:'Geist Mono',monospace;font-size:12.5px;letter-spacing:.02em}}
table{{border-collapse:collapse;width:100%;margin:8px 0}}
.tabela{{overflow-x:auto}}
th{{text-align:left;font:500 11px 'Geist Mono',monospace;letter-spacing:.1em;text-transform:uppercase;color:var(--faint);padding:8px 10px;border-bottom:1px solid var(--line-strong)}}
td{{padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}}
td.n{{text-align:right;white-space:nowrap}}
.st{{display:inline-block;font:500 10.5px 'Geist Mono',monospace;letter-spacing:.1em;text-transform:uppercase;padding:2px 7px;border-radius:999px;border:1px solid var(--line-strong);color:var(--dim)}}
.st.erro{{color:var(--accent-ink);border-color:var(--accent)}}
.st.atencao{{color:var(--amber);border-color:var(--amber)}}
.chip svg{{width:100%;height:auto;background:var(--bg2);border:1px solid var(--line-strong);border-radius:10px}}
.eq{{display:grid;grid-template-columns:minmax(180px,1fr) 2fr minmax(120px,.6fr);gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line)}}
.eq svg{{max-width:100%;height:auto}}
.ref{{font:12px 'Geist Mono',monospace;color:var(--faint)}}
.barra{{height:8px;background:var(--cobalt);border-radius:2px}}
.resumo{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:16px 0}}
.resumo div{{background:var(--bg);padding:14px 16px}}
.resumo b{{display:block;font:600 24px 'Bricolage Grotesque',sans-serif;letter-spacing:-.02em}}
.acervo{{color:var(--cobalt)}}
@media print{{h2{{break-before:auto}} .chip svg{{max-height:60vh}}}}
@media (max-width:700px){{.eq{{grid-template-columns:1fr}}}}
"""


def gerar_html(R) -> str:
    chip = R.chip
    pr = chip.proc()
    m = chip.material_corpo()
    citadas: list[str] = []

    def cite(*ks):
        out = []
        for k in ks:
            if not k:
                continue
            k = k.split(" ")[0]
            if k in REF:
                if k not in citadas:
                    citadas.append(k)
                out.append(f"[{citadas.index(k) + 1}]")
        return " ".join(out)

    def st(s):
        rot = {"ok": "ok", "atencao": "atenção", "erro": "erro", "info": "info"}.get(s, s)
        return f'<span class="st {s}">{rot}</span>'

    H = [f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>Memorial — {_e(chip.nome)}</title><style>{ESTILO}</style></head><body><main>"]
    H.append(f"<div class='eyebrow'>Phareon · FLUXO-Studio · memorial de cálculo · {datetime.date.today():%d/%m/%Y}</div>")
    H.append(f"<h1>{_e(chip.nome)}</h1>")
    geral = R.status_geral()
    n_err = sum(1 for v in R.violacoes if v.status == "erro")
    H.append("<div class='resumo'>"
             f"<div><span class='eyebrow'>situação</span><b>{st(geral)}</b></div>"
             f"<div><span class='eyebrow'>canais na rede</span><b>{len(R.circ.canais) if R.circ else 0}</b></div>"
             f"<div><span class='eyebrow'>erros de regra</span><b>{n_err}</b></div>"
             f"<div><span class='eyebrow'>tempo de cálculo</span><b>{R.tempo_s:.2f} s</b></div></div>")
    if R.problemas:
        H.append("<h3>Problemas que impedem a solução</h3><ul>" + "".join(f"<li>{_e(p)}</li>" for p in R.problemas) + "</ul>")

    # 1 geometria
    H.append("<h2>1 · Geometria</h2>")
    H.append(f"<p>Chip de {chip.largura/1000:g} × {chip.altura/1000:g} mm, espessura {chip.espessura/1000:g} mm, "
             f"cantos com raio {chip.raio_canto/1000:g} mm. Profundidades: " +
             ", ".join(f"{k} {v:g} µm" for k, v in chip.h_camadas.items()) + ".</p>")
    H.append(f"<div class='chip'>{exportar.svg(chip, 'claro')}</div>")
    H.append("<div class='tabela'><table><tr><th>id</th><th>estrutura</th><th>posição (mm)</th><th>parâmetros</th></tr>")
    from ..geometria.biblioteca import ESTRUTURAS
    for i in chip.instancias:
        ps = ESTRUTURAS[i.tipo].parametros()
        pv = i.p()
        txt = "; ".join(f"{p.rotulo} {p.opcoes[int(pv[p.nome])] if p.opcoes else f'{pv[p.nome]:g} {p.unidade}'}" for p in ps)
        H.append(f"<tr><td class='mono'>{_e(i.id)}</td><td>{_e(ESTRUTURAS[i.tipo].nome)}{' — ' + _e(i.rotulo) if i.rotulo else ''}</td>"
                 f"<td class='n'>{i.x/1000:.3g}, {i.y/1000:.3g} · {i.rot:g}°</td><td>{_e(txt)}</td></tr>")
    H.append("</table></div>")

    # 2 processo e materiais
    H.append("<h2>2 · Fabricação e materiais</h2>")
    H.append(f"<p><b>{_e(pr.nome)}</b>. Perfil de parede: {pr.perfil}. Largura mínima {pr.min_largura:g} µm, parede mínima "
             f"{pr.min_espaco:g} µm, razão de aspecto máxima {pr.max_aspecto:g}. Colagem: {_e(pr.colagem)}.</p>")
    H.append("<ul>" + "".join(f"<li>{_e(o)}</li>" for o in pr.observacoes) + "</ul>")
    H.append("<div class='tabela'><table><tr><th>propriedade</th><th>valor</th><th>u (1σ)</th><th>distribuição</th><th>fonte</th></tr>")
    for e in m.propriedades():
        H.append(f"<tr><td>{_e(e.nome)}</td><td class='n'>{_fmt_num(e.valor, e.unidade)}</td><td class='n'>{_fmt_num(e.u, e.unidade)}</td>"
                 f"<td>{e.distribuicao}</td><td class='ref'>{cite(e.fonte) or _e(e.fonte)}</td></tr>")
    H.append("</table></div><ul>" + "".join(f"<li>{_e(n)}</li>" for n in m.notas) + "</ul>")

    # 3 hipóteses
    H.append("<h2>3 · Hipóteses assumidas</h2><p>Cada hipótese do nível N0 com o número que a sustenta. "
             "Uma hipótese em atenção ou erro indica que o resultado precisa de um nível de simulação mais alto.</p>")
    H.append("<div class='tabela'><table><tr><th>hipótese</th><th>critério</th><th>neste chip</th><th></th><th>ref.</th></tr>")
    for h in R.hipoteses:
        H.append(f"<tr><td>{_e(h.nome)}</td><td>{_e(h.criterio)}</td><td class='mono'>{_e(h.valor)}</td><td>{st(h.status)}</td>"
                 f"<td class='ref'>{cite(*h.refs)}</td></tr>")
    H.append("</table></div>")

    # 4 equações
    H.append("<h2>4 · Equações</h2>")
    for k in R.equacoes:
        tit, tex, ref = EQUACOES[k]
        try:
            img = eq_svg(tex)
        except Exception:
            img = f"<code>{_e(tex)}</code>"
        H.append(f"<div class='eq'><div>{_e(tit)}</div><div>{img}</div><div class='ref'>{cite(ref)}</div></div>")

    # 5 entradas
    if R.circ:
        H.append("<h2>5 · Grandezas de entrada</h2><p>Todas as grandezas com incerteza que entram na rede. As parcelas "
                 "<em>comuns</em> (profundidade da camada, viés lateral do processo) são compartilhadas por todos os canais "
                 "da camada — é assim que a correlação de fabricação entra no cálculo.</p>")
        H.append("<div class='tabela'><table><tr><th>grandeza</th><th>valor</th><th>u (1σ)</th><th>distribuição</th><th>origem</th></tr>")
        for e in R.circ.entradas():
            if e.u <= 0 and e.valor == 0:
                continue
            esc, un = (1e6, "µm") if e.unidade == "m" else (1e3, "mPa·s") if e.unidade == "Pa·s" else (1e-3, "kPa") if e.unidade == "Pa" \
                else (6e10, "µL/min") if e.unidade == "m³/s" else (1, e.unidade)
            fonte = e.fonte.replace("processo:", "processo ") if e.fonte.startswith("processo") else (cite(e.fonte) or e.fonte)
            H.append(f"<tr><td>{_e(e.nome)}</td><td class='n'>{e.valor*esc:.4g} {un}</td><td class='n'>{e.u*esc:.3g} {un}</td>"
                     f"<td>{e.distribuicao}</td><td class='ref'>{fonte}</td></tr>")
        H.append("</table></div>")

    # 6 método
    H.append("<h2>6 · Método</h2>")
    if R.res:
        H.append(f"<p>Nível N0 — rede 1-D. Pressões dos nós por Newton–Raphson ({R.res.iteracoes} iterações, "
                 f"{'convergiu' if R.res.convergiu else 'NÃO convergiu'}; tolerância relativa 10⁻¹⁰). Coeficientes de sensibilidade por "
                 f"diferença central com passo 10⁻³·u (JCGM 100, §5.1.3) {cite('gum')}. Verificação por Monte Carlo com M = {R.n_mc} "
                 f"amostras (JCGM 101, §8) {cite('gum-mc')}: intervalo de 95 % probabilisticamente simétrico.</p>")

    # 7 resultados
    if R.gum:
        H.append("<h2>7 · Resultados com incerteza</h2><p>Valor ± U (k = 2) pela propagação linear, e média ± 2σ [intervalo de 95 %] "
                 "pelo Monte Carlo. Diferença grande entre os dois indica não linearidade relevante.</p>")
        H.append("<div class='tabela'><table><tr><th>saída</th><th>GUM (k=2)</th><th>Monte Carlo</th><th>maior contribuição</th></tr>")
        chaves = sorted([k for k in R.gum if k.startswith("Q[")]) + sorted([k for k in R.gum if k.startswith("p[")])
        for k in chaves:
            v, u, un, mc_txt = _saida(k, R.gum[k], R.mc)
            orc = R.gum[k].orcamento()
            maior = f"{orc[0][0].nome} ({orc[0][2]*100:.0f} %)" if orc else "—"
            H.append(f"<tr><td class='mono'>{_e(k)}</td><td class='n'>{v:.4g} ± {2*u:.2g} {un}</td><td class='n'>{mc_txt}</td><td>{_e(maior)}</td></tr>")
        H.append("</table></div>")
        # orçamento da saída principal
        alvo = next((k for k in chaves if k.startswith("Q[")), None)
        if alvo:
            H.append(f"<h3>Orçamento de incerteza — {_e(alvo)}</h3><div class='tabela'><table>"
                     "<tr><th>entrada</th><th>sensibilidade</th><th>fração de u²</th><th></th></tr>")
            for e, g, fr in R.gum[alvo].orcamento()[:10]:
                H.append(f"<tr><td>{_e(e.nome)}</td><td class='n'>{g:.3g}</td><td class='n'>{fr*100:.1f} %</td>"
                         f"<td style='width:30%'><div class='barra' style='width:{fr*100:.1f}%'></div></td></tr>")
            H.append("</table></div>")

    # 8 estruturas
    H.append("<h2>8 · Análise das estruturas</h2>")
    for i in chip.instancias:
        ach = R.achados.get(i.id, [])
        if not ach:
            continue
        H.append(f"<h3>{_e(i.id)} — {_e(i.estrutura().nome)}</h3><div class='tabela'><table>")
        for a in ach:
            H.append(f"<tr><td style='width:28%'>{_e(a.titulo)}</td><td>{_e(a.texto)}</td><td>{st(a.status)}</td><td class='ref'>{cite(*a.refs)}</td></tr>")
        H.append("</table></div>")

    # 9 verificações
    H.append("<h2>9 · Verificações de projeto (DRC)</h2>")
    if R.violacoes:
        H.append("<div class='tabela'><table><tr><th>regra</th><th>descrição</th><th></th><th>ref.</th></tr>")
        ordem = {"erro": 0, "atencao": 1, "info": 2, "ok": 3}
        for v in sorted(R.violacoes, key=lambda v: ordem.get(v.status, 9)):
            H.append(f"<tr><td>{_e(v.regra)}</td><td>{_e(v.texto)}</td><td>{st(v.status)}</td><td class='ref'>{cite(*v.refs)}</td></tr>")
        H.append("</table></div>")
    else:
        H.append("<p>Nenhuma violação.</p>")

    # 10 referências
    H.append("<h2>10 · Referências</h2><p>Em cobalto, as conferidas no texto completo do acervo "
             "(~/Documentos/Phareon/Pesquisa-Microfluidica); as demais são citadas de literatura consolidada.</p><ol>")
    for k in citadas:
        r = REF[k]
        cls = " class='acervo'" if r["acervo"] else ""
        H.append(f"<li{cls}>{_e(r['txt'])}{' doi:' + _e(r['doi']) if r['doi'] else ''}</li>")
    H.append("</ol></main></body></html>")
    return "\n".join(H)
