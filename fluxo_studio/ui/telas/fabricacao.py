"""Tela de fabricação: regras do processo, DRC e simulações das etapas
(seção real do canal, cura do PDMS, espalhamento do SU-8, sobrecura na
impressão, gravação a laser e rendimento por tolerância)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QListWidget,
                               QListWidgetItem, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from .. import theme
from ...dados.materiais import _JOHNSTON_E, _JOHNSTON_T, _JOHNSTON_uE
from ...fabricacao import simulacoes as fs
from ...fabricacao.processos import PROCESSOS
from ..widgets.common import button, eyebrow, label
from ..widgets.grafico import Grafico


def _num(v, a, b, passo, suf, casas=1):
    s = QDoubleSpinBox(); s.setRange(a, b); s.setDecimals(casas); s.setSingleStep(passo); s.setValue(v)
    s.setSuffix(" " + suf); s.setKeyboardTracking(False); s.setFont(theme.font("mono", "small"))
    return s


class TelaFabricacao(QWidget):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        sp = QSplitter(Qt.Orientation.Horizontal)
        # ── esquerda: processo + DRC
        esq = QWidget(); el = QVBoxLayout(esq); el.setContentsMargins(0, 0, 12, 0)
        el.addWidget(eyebrow("processo"))
        self.titulo = label("", "title", wrap=True)
        el.addWidget(self.titulo)
        self.regras = label("", "dim", wrap=True)
        self.regras.setTextFormat(Qt.TextFormat.RichText)
        el.addWidget(self.regras)
        self.perfil = QCheckBox("Usar a seção real do processo na rede (D, gaussiano, sobrecura)")
        self.perfil.toggled.connect(lambda b: self.doc.editar(lambda c: setattr(c, "perfil_processo", b)))
        el.addWidget(self.perfil)
        el.addWidget(eyebrow("verificação de regras (DRC)"))
        self.drc = QListWidget()
        self.drc.setWordWrap(True)
        self.drc.itemClicked.connect(self._ir)
        el.addWidget(self.drc, 1)
        sp.addWidget(esq)
        # ── direita: simulações
        self.abas = QTabWidget()
        self.abas.addTab(self._aba_secao(), "Seção do canal")
        self.abas.addTab(self._aba_cura(), "Cura do PDMS")
        self.abas.addTab(self._aba_spin(), "Espalhamento SU-8")
        self.abas.addTab(self._aba_sla(), "Impressão SLA")
        self.abas.addTab(self._aba_laser(), "Laser CO₂")
        self.abas.addTab(self._aba_rend(), "Rendimento")
        sp.addWidget(self.abas)
        sp.setSizes([420, 760])
        lay.addWidget(sp)
        doc.analisado.connect(self.atualizar)
        doc.mudou.connect(self._sinc)
        self._sinc()

    def _sinc(self):
        pr = self.doc.chip.proc()
        self.titulo.setText(pr.nome)
        self.perfil.blockSignals(True); self.perfil.setChecked(self.doc.chip.perfil_processo); self.perfil.blockSignals(False)
        lin = [("perfil de parede", pr.perfil), ("largura mínima", f"{pr.min_largura:g} µm"), ("parede mínima", f"{pr.min_espaco:g} µm"),
               ("raio interno mínimo", f"{pr.min_raio_interno:g} µm"), ("aspecto máx. h/w", f"{pr.max_aspecto:g}"),
               ("σ lateral (comum / por canal)", f"{pr.sigma_lat_sis:g} / {pr.sigma_lat_ale:g} µm"),
               ("σ profundidade", f"{pr.sigma_prof_rel*100:g} % + {pr.sigma_prof_abs:g} µm"),
               ("retração", f"{pr.retracao[0]*100:g}–{pr.retracao[1]*100:g} %"),
               ("colagem", f"{pr.colagem} · {pr.resistencia_colagem[0]/1e3:g}–{pr.resistencia_colagem[1]/1e3:g} kPa"),
               ("furo mínimo / borda", f"{pr.furo_min:g} µm / {pr.borda_min/1000:g} mm")]
        if pr.grade:
            lin.append(("grade (pixel)", f"{pr.grade:g} µm"))
        html = "<table cellspacing=4>" + "".join(f"<tr><td>{a}</td><td style='font-family:monospace'>{b}</td></tr>" for a, b in lin) + "</table>"
        html += "<ul>" + "".join(f"<li>{o}</li>" for o in pr.observacoes) + "</ul>"
        self.regras.setText(html)
        self._canais()

    def atualizar(self, R):
        self.drc.clear()
        if R is None:
            return
        ordem = {"erro": 0, "atencao": 1, "info": 2, "ok": 3}
        for v in sorted(R.violacoes, key=lambda v: ordem.get(v.status, 9)):
            sim = {"erro": "●", "atencao": "◐", "info": "○", "ok": "✓"}[v.status]
            it = QListWidgetItem(f"{sim}  {v.regra}\n{v.texto}")
            if v.status == "erro":
                it.setForeground(theme.qcolor("accent-ink"))
            elif v.status == "atencao":
                it.setForeground(theme.qcolor("amber"))
            it.setData(Qt.ItemDataRole.UserRole, v.alvo)
            self.drc.addItem(it)
        if not R.violacoes:
            self.drc.addItem("✓  nenhuma violação")
        self._canais()
        self._rend_canais(R)

    def _ir(self, it):
        alvo = it.data(Qt.ItemDataRole.UserRole)
        if alvo:
            self.doc.selecionar(alvo)

    # ── seção do canal ────────────────────────────────────────────────
    def _aba_secao(self):
        w = QWidget(); l = QVBoxLayout(w)
        l.addWidget(label("Seção transversal que o processo produz e o campo de velocidade (∇²v = −1, diferenças finitas). "
                          "O fator R_real/R_projeto entra na rede quando a opção da esquerda está ligada.", "dim", wrap=True))
        h = QHBoxLayout()
        self.cb_canal = QComboBox(); self.cb_canal.currentIndexChanged.connect(self._secao)
        h.addWidget(label("canal", "dim")); h.addWidget(self.cb_canal, 1)
        l.addLayout(h)
        self.txt_secao = label("", "mono", wrap=True)
        l.addWidget(self.txt_secao)
        self.g_secao = Grafico(6, 3.4)
        l.addWidget(self.g_secao, 1)
        return w

    def _canais(self):
        if not hasattr(self, "cb_canal"):
            return
        atual = self.cb_canal.currentData()
        self.cb_canal.blockSignals(True)
        self.cb_canal.clear()
        chip = self.doc.chip
        vistos = set()
        for inst in chip.instancias:
            for s in inst.geometria().segmentos:
                k = (round(s.w, 3), round(chip.h_camadas.get(s.camada, s.h), 3))
                if k not in vistos:
                    vistos.add(k)
                    self.cb_canal.addItem(f"{inst.id}/{s.nome} · {k[0]:g} × {k[1]:g} µm", k)
        for c in chip.conexoes:
            k = (round(c.w, 3), round(c.h or chip.h_camadas["fluido"], 3))
            if k not in vistos:
                vistos.add(k)
                self.cb_canal.addItem(f"{c.id} · {k[0]:g} × {k[1]:g} µm", k)
        i = self.cb_canal.findData(atual)
        self.cb_canal.setCurrentIndex(max(0, i))
        self.cb_canal.blockSignals(False)
        self._secao()

    def _secao(self):
        k = self.cb_canal.currentData()
        if not k:
            return
        w, h = k
        proc = self.doc.chip.processo
        if proc == "corrosao_umida":
            m, dx = fs.perfil_D(max(0, w - 2 * h), h, 60)
        elif proc == "laser_co2":
            m, dx = fs.perfil_gaussiano(w, h, 80)
        elif proc == "impressao_sla":
            sc = fs.sobrecura_canal(h, *self._sla_params())
            m, dx = fs.perfil_retangular(w, max(sc["h_efetiva"], 0.02 * h), 60)
        else:
            m, dx = fs.perfil_retangular(w, h, 60)
        r = fs.fator_perfil(m, dx, w, h)
        nota = fs.fator_processo(proc, float(w), float(h), tuple(self.doc.chip.sla))["nota"]
        self.txt_secao.setText(f"{nota} · área {r['area']:.4g} µm² ({r['area']/r['area_nom']*100:.1f} % do projeto) · "
                               f"R_real/R_projeto = {r['fator']:.3f}")
        self.g_secao.limpar()
        ax = self.g_secao.ax
        from matplotlib.colors import LinearSegmentedColormap
        cmap = LinearSegmentedColormap.from_list("phareon", [Grafico.cor("bg-2"), Grafico.cor("materia")])
        campo = np.ma.masked_where(~m, r["campo"])
        ny, nx = m.shape
        ext = [-nx * dx / 2, nx * dx / 2, 0, ny * dx]
        ax.imshow(campo, origin="lower", extent=ext, cmap=cmap, aspect="equal")
        ax.contour(np.linspace(ext[0], ext[1], nx), np.linspace(0, ext[3], ny), m.astype(float), [0.5],
                   colors=[Grafico.cor("ink")], linewidths=1)
        ax.plot([-w / 2, w / 2, w / 2, -w / 2, -w / 2], [0, 0, h, h, 0], ls="--", lw=0.8, color=Grafico.cor("ink-faint"))
        ax.set_xlabel("x (µm)"); ax.set_ylabel("y (µm)")
        self.g_secao.draw_idle()

    # ── cura do PDMS ──────────────────────────────────────────────────
    def _aba_cura(self):
        w = QWidget(); l = QVBoxLayout(w)
        l.addWidget(label("Módulo de Young × temperatura de cura (Johnston et al. 2014, tabela 5) e tempo de cura por ajuste de "
                          "Arrhenius aos pontos da ficha do Sylgard 184. O módulo escolhido aqui é o que a rede usa na deformação do teto.",
                          "dim", wrap=True))
        f = QFormLayout()
        self.T_cura = _num(self.doc.chip.T_cura, 25, 200, 5, "°C", 0)
        self.T_cura.valueChanged.connect(self._cura)
        f.addRow("Temperatura de cura", self.T_cura)
        l.addLayout(f)
        self.txt_cura = label("", "mono", wrap=True)
        l.addWidget(self.txt_cura)
        l.addWidget(button("Aplicar ao chip", "small", on_click=lambda: self.doc.editar(lambda c: setattr(c, "T_cura", self.T_cura.value()))))
        self.g_cura = Grafico(6, 3.2)
        l.addWidget(self.g_cura, 1)
        self._cura()
        return w

    def _cura(self):
        T = self.T_cura.value()
        c = fs.cura_pdms(T)
        t = c["tempo"]
        self.txt_cura.setText(f"E = {c['E'].valor/1e6:.3g} ± {2*c['E'].u/1e6:.2g} MPa (k=2) · tempo ≈ {t['t_min']:.0f} min "
                              f"(±{t['u_rel']*100:.0f} %, Eₐ ≈ {t['Ea_kJmol']:.0f} kJ/mol) · retração {c['retracao'].valor*100:.1f} ± "
                              f"{2*c['retracao'].u*100:.1f} %")
        self.g_cura.limpar()
        ax = self.g_cura.ax
        Ts = np.linspace(25, 200, 100)
        ax.plot(Ts, np.interp(Ts, _JOHNSTON_T, _JOHNSTON_E) / 1e6, color=Grafico.cor("materia"), lw=1.5)
        ax.errorbar(_JOHNSTON_T, _JOHNSTON_E / 1e6, yerr=_JOHNSTON_uE / 1e6, fmt="o", color=Grafico.cor("ink"), ms=4, capsize=3)
        ax.axvline(T, color=Grafico.cor("accent"), lw=1)
        ax.set_xlabel("temperatura de cura (°C)"); ax.set_ylabel("E (MPa)")
        self.g_cura.draw_idle()

    # ── spin ──────────────────────────────────────────────────────────
    def _aba_spin(self):
        w = QWidget(); l = QVBoxLayout(w)
        l.addWidget(label("Espessura do resiste × rotação: h = h_ref (ω_ref/ω)^n, n = 1/2 (Emslie–Bonner–Peck; Meyerhofer). "
                          "Calibre com um ponto da ficha do lote. A espessura é a profundidade dos canais do molde.", "dim", wrap=True))
        f = QFormLayout()
        self.h_ref = _num(50, 1, 500, 1, "µm", 1); self.w_ref = _num(3000, 300, 10000, 100, "rpm", 0)
        self.n_sp = _num(0.5, 0.2, 1.5, 0.05, "", 2)
        self.h_alvo = _num(self.doc.chip.h_camadas.get("fluido", 50), 1, 500, 5, "µm", 1)
        for rot, wdg in (("h de referência", self.h_ref), ("ω de referência", self.w_ref), ("expoente n", self.n_sp), ("espessura alvo", self.h_alvo)):
            wdg.valueChanged.connect(self._spin); f.addRow(rot, wdg)
        l.addLayout(f)
        self.txt_spin = label("", "mono", wrap=True); l.addWidget(self.txt_spin)
        self.g_spin = Grafico(6, 3); l.addWidget(self.g_spin, 1)
        self._spin()
        return w

    def _spin(self):
        rpm = fs.rpm_para_espessura(self.h_alvo.value(), self.h_ref.value(), self.w_ref.value(), self.n_sp.value())
        e = fs.espessura_spin(rpm, self.h_ref.value(), self.w_ref.value(), self.n_sp.value())
        self.txt_spin.setText(f"rotação para {self.h_alvo.value():g} µm: {rpm:.0f} rpm · espessura {e.valor:.3g} ± {2*e.u:.2g} µm (k=2, uniformidade 3 %)")
        self.g_spin.limpar()
        ax = self.g_spin.ax
        om = np.linspace(500, 6000, 200)
        ax.plot(om, self.h_ref.value() * (self.w_ref.value() / om) ** self.n_sp.value(), color=Grafico.cor("materia"))
        ax.plot([rpm], [self.h_alvo.value()], "o", color=Grafico.cor("accent"))
        ax.set_xlabel("rotação (rpm)"); ax.set_ylabel("espessura (µm)")
        self.g_spin.draw_idle()

    # ── SLA ───────────────────────────────────────────────────────────
    def _aba_sla(self):
        w = QWidget(); l = QVBoxLayout(w)
        l.addWidget(label("Canal fechado impresso: a luz das camadas do teto atravessa para dentro do canal e cura o líquido onde "
                          "a dose acumulada passa de E_c (curva de trabalho de Jacobs, C_d = D_p ln(E/E_c); Gong et al. 2017). "
                          "D_p e E_c dependem da resina: meça com a peça de calibração do fabricante.", "dim", wrap=True))
        f = QFormLayout()
        Dp, Ec, E0, cam = self.doc.chip.sla
        self.s_Dp = _num(Dp, 1, 1000, 5, "µm"); self.s_Ec = _num(Ec, 0.1, 200, 1, "mJ/cm²")
        self.s_E0 = _num(E0, 0.1, 500, 1, "mJ/cm²"); self.s_cam = _num(cam, 5, 200, 5, "µm")
        self.s_h = _num(self.doc.chip.h_camadas.get("fluido", 300), 10, 5000, 25, "µm")
        for rot, wdg in (("profundidade de penetração D_p", self.s_Dp), ("dose crítica E_c", self.s_Ec), ("dose por camada E_0", self.s_E0),
                         ("espessura de camada", self.s_cam), ("altura do canal (projeto)", self.s_h)):
            wdg.valueChanged.connect(self._sla); f.addRow(rot, wdg)
        l.addLayout(f)
        self.txt_sla = label("", "mono", wrap=True); l.addWidget(self.txt_sla)
        l.addWidget(button("Usar estes parâmetros no chip", "small",
                           on_click=lambda: self.doc.editar(lambda c: setattr(c, "sla", self._sla_params_full()))))
        self.g_sla = Grafico(6, 3); l.addWidget(self.g_sla, 1)
        self._sla()
        return w

    def _sla_params_full(self):
        return (self.s_Dp.value(), self.s_Ec.value(), self.s_E0.value(), self.s_cam.value())

    def _sla_params(self):
        if not hasattr(self, "s_Dp"):
            Dp, Ec, E0, cam = self.doc.chip.sla
        else:
            Dp, Ec, E0, cam = self._sla_params_full()
        return cam, Dp, Ec, E0

    def _sla(self):
        h = self.s_h.value()
        cam, Dp, Ec, E0 = self._sla_params()
        r = fs.sobrecura_canal(h, cam, Dp, Ec, E0)
        self.txt_sla.setText(f"C_d (uma camada) = {r['Cd_uma_camada']:.3g} µm · perda de altura {r['perda']:.3g} µm · "
                             f"altura efetiva {r['h_efetiva']:.3g} µm ({r['h_efetiva']/h*100:.0f} %)" +
                             ("  — canal FECHA" if r["h_efetiva"] <= 0 else ""))
        self.g_sla.limpar()
        ax = self.g_sla.ax
        z = np.linspace(0, h, 300)
        E = sum(E0 * np.exp(-(z + (i - 1) * cam) / Dp) for i in range(1, 9))
        ax.semilogy(z, E, color=Grafico.cor("materia"))
        ax.axhline(Ec, color=Grafico.cor("accent"), lw=1)
        ax.set_xlabel("distância abaixo do teto (µm)"); ax.set_ylabel("dose acumulada (mJ/cm²)")
        self.g_sla.draw_idle()

    # ── laser ─────────────────────────────────────────────────────────
    def _aba_laser(self):
        w = QWidget(); l = QVBoxLayout(w)
        l.addWidget(label("Gravação de canal em PMMA: balanço de energia d = η P / (v ρ H w₀ √(π/2)) com perfil gaussiano "
                          "(Snakenborg et al. 2004). H é a entalpia efetiva de remoção — calibre com um corte de teste.", "dim", wrap=True))
        f = QFormLayout()
        self.l_P = _num(10, 0.5, 150, 0.5, "W"); self.l_v = _num(100, 1, 2000, 10, "mm/s", 0); self.l_w0 = _num(60, 10, 500, 5, "µm", 0)
        for rot, wdg in (("potência", self.l_P), ("velocidade", self.l_v), ("raio do feixe w₀", self.l_w0)):
            wdg.valueChanged.connect(self._laser); f.addRow(rot, wdg)
        l.addLayout(f)
        self.txt_laser = label("", "mono", wrap=True); l.addWidget(self.txt_laser)
        self.g_laser = Grafico(6, 3); l.addWidget(self.g_laser, 1)
        self._laser()
        return w

    def _laser(self):
        d = fs.laser_profundidade(self.l_P.value(), self.l_v.value(), self.l_w0.value())
        w0 = self.l_w0.value()
        m, dx = fs.perfil_gaussiano(2 * w0, d.v, 80)
        r = fs.fator_perfil(m, dx, 2 * w0, d.v)
        self.txt_laser.setText(f"profundidade {d.v:.3g} ± {2*d.u:.2g} µm (k=2) · largura 1/e² {2*w0:g} µm · "
                               f"R_gaussiano/R_retângulo = {r['fator']:.2f}")
        self.g_laser.limpar()
        ax = self.g_laser.ax
        x = np.linspace(-2 * w0, 2 * w0, 300)
        for s, a in ((d.v - 2 * d.u, 0.3), (d.v + 2 * d.u, 0.3), (d.v, 1.0)):
            ax.plot(x, -s * np.exp(-2 * x ** 2 / w0 ** 2), color=Grafico.cor("materia"), alpha=a)
        ax.set_xlabel("x (µm)"); ax.set_ylabel("profundidade (µm)")
        self.g_laser.draw_idle()

    # ── rendimento ────────────────────────────────────────────────────
    def _aba_rend(self):
        w = QWidget(); l = QVBoxLayout(w)
        l.addWidget(label("Fração de chips fabricados dentro da especificação: Monte Carlo sobre as tolerâncias do processo "
                          "(profundidade da camada, viés lateral comum e variação de cada canal) e da operação.", "dim", wrap=True))
        f = QFormLayout()
        self.r_saida = QComboBox()
        self.r_tol = _num(10, 0.5, 100, 0.5, "%")
        self.r_n = _num(2000, 200, 50000, 500, "amostras", 0)
        f.addRow("saída", self.r_saida); f.addRow("tolerância de especificação (±)", self.r_tol); f.addRow("Monte Carlo", self.r_n)
        l.addLayout(f)
        l.addWidget(button("Calcular rendimento", "primary", on_click=self._rend))
        self.txt_rend = label("", "mono", wrap=True); l.addWidget(self.txt_rend)
        self.g_rend = Grafico(6, 3); l.addWidget(self.g_rend, 1)
        return w

    def _rend_canais(self, R):
        atual = self.r_saida.currentText()
        self.r_saida.clear()
        if R and R.circ:
            for c in R.circ.canais:
                self.r_saida.addItem(f"Q[{c.nome}]")
        i = self.r_saida.findText(atual)
        self.r_saida.setCurrentIndex(max(0, i))

    def _rend(self):
        R = self.doc.relatorio
        k = self.r_saida.currentText()
        if not R or not R.circ or not k:
            return
        mc = R.circ.monte_carlo(int(self.r_n.value()))
        y = mc[k]["amostras"] * 6e10
        alvo = R.res.Q[k[2:-1]] * 6e10
        tol = self.r_tol.value() / 100
        dentro = np.mean(np.abs(y - alvo) <= tol * abs(alvo))
        self.txt_rend.setText(f"nominal {alvo:.4g} µL/min · σ = {y.std(ddof=1):.3g} ({y.std(ddof=1)/abs(alvo)*100:.1f} %) · "
                              f"rendimento ±{tol*100:g} %: {dentro*100:.1f} % dos chips")
        self.g_rend.limpar()
        ax = self.g_rend.ax
        ax.hist(y, bins=60, color=Grafico.cor("materia"), alpha=0.8)
        for s in (-1, 1):
            ax.axvline(alvo * (1 + s * tol), color=Grafico.cor("accent"), lw=1)
        ax.set_xlabel(f"{k} (µL/min)"); ax.set_yticks([])
        self.g_rend.draw_idle()
