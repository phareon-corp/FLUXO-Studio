"""Tela de simulação: resultados com incerteza (GUM × Monte Carlo), orçamento,
distribuição e hipóteses de validade."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QSpinBox, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import theme
from ..widgets.common import button, eyebrow, label, stretch
from ..widgets.grafico import Grafico

UNID = {"Q": (6e10, "µL/min"), "p": (1e-3, "kPa"), "U": (1e3, "mm/s")}


def _tabela(colunas):
    t = QTableWidget(0, len(colunas))
    t.setHorizontalHeaderLabels(colunas)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    t.setFont(theme.font("mono", "small"))
    t.setShowGrid(False)
    return t


class TelaSimulacao(QWidget):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        topo = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(eyebrow("nível N0 · rede 1-D"))
        col.addWidget(label("Resultados com incerteza", "title"))
        topo.addLayout(col)
        topo.addStretch(1)
        topo.addWidget(label("amostras Monte Carlo", "dim"))
        self.n = QSpinBox(); self.n.setRange(100, 100000); self.n.setSingleStep(500); self.n.setValue(2000)
        self.n.setFont(theme.font("mono", "small"))
        topo.addWidget(self.n)
        topo.addWidget(button("Simular", "primary", on_click=self.simular))
        lay.addLayout(topo)
        self.resumo = label("", "dim", wrap=True)
        lay.addWidget(self.resumo)
        sp = QSplitter(Qt.Orientation.Horizontal)
        esq = QWidget(); el = QVBoxLayout(esq); el.setContentsMargins(0, 0, 8, 0)
        self.tab = _tabela(["saída", "GUM (k=2)", "Monte Carlo · média ± 2σ", "intervalo 95 %", "maior contribuição"])
        self.tab.itemSelectionChanged.connect(self._detalhe)
        el.addWidget(self.tab, 3)
        el.addWidget(eyebrow("hipóteses do modelo"))
        self.hip = _tabela(["hipótese", "neste chip", "situação"])
        el.addWidget(self.hip, 2)
        sp.addWidget(esq)
        dir_ = QWidget(); dl = QVBoxLayout(dir_); dl.setContentsMargins(8, 0, 0, 0)
        dl.addWidget(eyebrow("orçamento de incerteza"))
        self.g_orc = Grafico(5, 3)
        dl.addWidget(self.g_orc, 1)
        dl.addWidget(eyebrow("distribuição (Monte Carlo) e normal do GUM"))
        self.g_mc = Grafico(5, 3)
        dl.addWidget(self.g_mc, 1)
        sp.addWidget(dir_)
        sp.setSizes([700, 500])
        lay.addWidget(sp, 1)
        doc.analisado.connect(self.preencher)

    def simular(self):
        self.doc.analisar_completo(self.n.value())

    def preencher(self, R):
        self.R = R
        self.tab.setRowCount(0)
        if R is None or not R.gum:
            self.resumo.setText("Sem solução: " + "; ".join(R.problemas) if R and R.problemas else
                                "A análise ao vivo usa só a propagação linear. Clique em Simular para o Monte Carlo.")
            if R and R.res and not R.gum:
                pass
            self._hip(R)
            return
        mc_txt = f"Monte Carlo com {R.n_mc} amostras" if R.n_mc else "sem Monte Carlo (clique em Simular)"
        self.resumo.setText(f"Newton: {R.res.iteracoes} iterações · {mc_txt} · {R.tempo_s:.2f} s. "
                            "Diferença entre GUM e Monte Carlo indica não linearidade (JCGM 101, §8).")
        chaves = sorted(k for k in R.gum if k.startswith("Q[")) + sorted(k for k in R.gum if k.startswith("p[")) + \
            sorted(k for k in R.gum if k.startswith("U["))
        self.tab.setRowCount(len(chaves))
        for i, k in enumerate(chaves):
            esc, un = UNID[k.split("[")[0]]
            g = R.gum[k]
            m = R.mc.get(k) if R.mc else None
            orc = g.orcamento()
            vals = [k, f"{g.v*esc:.4g} ± {2*g.u*esc:.2g} {un}",
                    f"{m['media']*esc:.4g} ± {2*m['u']*esc:.2g}" if m else "—",
                    f"[{m['p2.5']*esc:.4g}; {m['p97.5']*esc:.4g}]" if m else "—",
                    f"{orc[0][0].nome} · {orc[0][2]*100:.0f} %" if orc else "—"]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if j in (1, 2, 3):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tab.setItem(i, j, it)
        self._hip(R)
        if chaves:
            self.tab.selectRow(0)

    def _hip(self, R):
        self.hip.setRowCount(0)
        if not R:
            return
        self.hip.setRowCount(len(R.hipoteses))
        for i, h in enumerate(R.hipoteses):
            for j, v in enumerate([h.nome, h.valor, {"ok": "ok", "atencao": "atenção", "erro": "erro"}.get(h.status, h.status)]):
                it = QTableWidgetItem(v)
                if j == 2 and h.status != "ok":
                    it.setForeground(theme.qcolor("accent-ink" if h.status == "erro" else "amber"))
                self.hip.setItem(i, j, it)

    def _detalhe(self):
        rows = self.tab.selectionModel().selectedRows()
        if not rows or not getattr(self, "R", None):
            return
        k = self.tab.item(rows[0].row(), 0).text()
        esc, un = UNID[k.split("[")[0]]
        g = self.R.gum[k]
        orc = g.orcamento()[:8]
        self.g_orc.limpar()
        ax = self.g_orc.ax
        if orc:
            nomes = [o[0].nome for o in orc][::-1]
            fr = [o[2] * 100 for o in orc][::-1]
            ax.barh(nomes, fr, color=Grafico.cor("materia"), height=0.6)
            ax.set_xlabel("fração de u²  (%)")
            for t in ax.get_yticklabels():
                t.set_fontsize(8)
        self.g_orc.draw_idle()
        self.g_mc.limpar()
        ax = self.g_mc.ax
        m = self.R.mc.get(k) if self.R.mc else None
        if m is not None:
            y = m["amostras"] * esc
            ax.hist(y, bins=50, density=True, color=Grafico.cor("materia"), alpha=0.75)
            if g.u > 0:
                x = np.linspace(y.min(), y.max(), 200)
                mu, s = g.v * esc, g.u * esc
                ax.plot(x, np.exp(-0.5 * ((x - mu) / s) ** 2) / (s * np.sqrt(2 * np.pi)), color=Grafico.cor("ink"), lw=1.4)
            for p in (m["p2.5"], m["p97.5"]):
                ax.axvline(p * esc, color=Grafico.cor("ink-faint"), lw=0.8, ls="--")
            ax.set_xlabel(f"{k}  ({un})")
            ax.set_yticks([])
        else:
            ax.text(0.5, 0.5, "rode a simulação com Monte Carlo", ha="center", va="center", transform=ax.transAxes,
                    color=Grafico.cor("ink-faint"))
        self.g_mc.draw_idle()
