"""Telas de início, materiais e memorial."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import theme
from ...dados import fluidos as flu
from ...dados import materiais as mat
from ...dados.referencias import REF
from ...fabricacao.processos import PROCESSOS
from ...geometria.biblioteca import ESTRUTURAS
from ..widgets.common import button, eyebrow, hline, label


class TelaInicio(QWidget):
    def __init__(self, ao_novo, ao_abrir, ao_exemplo, exemplos: dict):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(64, 56, 64, 40)
        lay.addWidget(eyebrow("Phareon · simulador de microfluídica"))
        t = label("Projete o chip. A física vem junto.", "display", wrap=True)
        lay.addWidget(t)
        lay.addWidget(label("Monte o circuito com estruturas paramétricas e acompanhe vazões, pressões, gotas, mistura, deformação "
                            "e regras de fabricação a cada edição. Cada número sai com incerteza, hipótese e referência, e o "
                            "memorial de cálculo se escreve sozinho.", "dim", wrap=True))
        lay.addSpacing(18)
        h = QHBoxLayout()
        h.addWidget(button("Novo chip", "primary", on_click=ao_novo))
        h.addWidget(button("Abrir…", "", on_click=ao_abrir))
        h.addStretch(1)
        lay.addLayout(h)
        lay.addSpacing(28)
        lay.addWidget(eyebrow("exemplos"))
        g = QGridLayout(); g.setSpacing(12)
        for i, (nome, (desc, fab)) in enumerate(exemplos.items()):
            card = QWidget(); theme.mark(card, surface="raised")
            cl = QVBoxLayout(card); cl.setContentsMargins(16, 14, 16, 14)
            cl.addWidget(label(nome, "title", wrap=True))
            cl.addWidget(label(desc, "dim", wrap=True))
            cl.addStretch(1)
            cl.addWidget(button("Abrir exemplo", "small", on_click=lambda _=False, f=fab: ao_exemplo(f)))
            g.addWidget(card, i // 3, i % 3)
        lay.addLayout(g)
        lay.addStretch(1)
        lay.addWidget(hline())
        n_ref = sum(1 for r in REF.values() if r["acervo"])
        lay.addWidget(label(f"{len(ESTRUTURAS)} estruturas · {len(PROCESSOS)} processos de fabricação · {len(mat.MATERIAIS)} materiais · "
                            f"{len(flu.LIQUIDOS)} líquidos e {len(flu.GASES)} gases · {len(REF)} referências ({n_ref} conferidas no acervo)",
                            "hint"))


def _tabela(cab):
    t = QTableWidget(0, len(cab))
    t.setHorizontalHeaderLabels(cab)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    t.setShowGrid(False)
    t.setWordWrap(True)
    return t


def _fmt(e):
    if e is None:
        return "—"
    esc, un = {"Pa": (1e-6, "MPa") if abs(e.valor) < 1e8 else (1e-9, "GPa"), "1/K": (1e6, "ppm/K"), "V": (1e3, "mV")}.get(e.unidade, (1, e.unidade))
    return f"{e.valor*esc:.3g} ± {e.u*esc:.2g} {un}"


class TelaMateriais(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.addWidget(eyebrow("bibliotecas"))
        lay.addWidget(label("Materiais, fluidos, processos e referências", "title"))
        lay.addWidget(label("Valores com incerteza-padrão (1σ) e fonte. Faixas publicadas sem desvio entram como distribuição "
                            "retangular (JCGM 100, §4.3.7).", "dim", wrap=True))
        abas = QTabWidget()
        t = _tabela(["material", "E", "ν", "σ ruptura", "k térmica", "α térmica", "θ água", "ζ", "P O₂", "T máx", "processos"])
        ms = [mat.pdms(65)] + [m for k, m in mat.MATERIAIS.items() if k != "pdms"]
        t.setRowCount(len(ms))
        for i, m in enumerate(ms):
            vals = [m.nome, _fmt(m.E), _fmt(m.nu), _fmt(m.resistencia), _fmt(m.k_termica), _fmt(m.alfa_termica),
                    _fmt(m.angulo_agua), _fmt(m.zeta), _fmt(m.perm_O2), f"{m.T_max:g} °C", ", ".join(m.processos)]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if j == 0:
                    it.setToolTip("\n".join(m.notas))
                t.setItem(i, j, it)
        abas.addTab(t, "Materiais")
        t = _tabela(["líquido", "μ (20 °C)", "ρ", "γ com ar", "ε_r", "notas"])
        t.setRowCount(len(flu.LIQUIDOS))
        for i, l in enumerate(flu.LIQUIDOS.values()):
            vals = [l.nome, f"{l.viscosidade.valor*1e3:.3g} ± {l.viscosidade.u*1e3:.2g} mPa·s", f"{l.densidade.valor:g} kg/m³",
                    f"{l.tensao_ar.valor*1e3:.3g} mN/m", f"{l.permissividade_rel:g}", l.notas]
            for j, v in enumerate(vals):
                t.setItem(i, j, QTableWidgetItem(v))
        abas.addTab(t, "Líquidos")
        t = _tabela(["gás", "M (g/mol)", "μ a 20 °C", "λ a 1 atm, 20 °C", "Sutherland S"])
        t.setRowCount(len(flu.GASES))
        for i, g in enumerate(flu.GASES.values()):
            vals = [g.nome, f"{g.massa_molar*1e3:.3f}", f"{g.mu(293.15)*1e6:.3g} µPa·s", f"{g.livre_caminho(101325, 293.15)*1e9:.3g} nm", f"{g.sutherland:g} K"]
            for j, v in enumerate(vals):
                t.setItem(i, j, QTableWidgetItem(v))
        abas.addTab(t, "Gases")
        t = _tabela(["solvente", "S = D/D₀ (PDMS)", "classificação"])
        t.setRowCount(len(mat.INCHAMENTO_PDMS))
        for i, (s, S) in enumerate(mat.INCHAMENTO_PDMS.items()):
            cl, txt = mat.compatibilidade_pdms(s)
            for j, v in enumerate([s, f"{S:.2f}", txt]):
                it = QTableWidgetItem(v)
                if cl == "incompativel":
                    it.setForeground(theme.qcolor("accent-ink"))
                t.setItem(i, j, it)
        abas.addTab(t, "Solventes × PDMS")
        t = _tabela(["processo", "materiais", "perfil", "w mín", "parede mín", "aspecto máx", "colagem"])
        t.setRowCount(len(PROCESSOS))
        for i, p in enumerate(PROCESSOS.values()):
            vals = [p.nome, ", ".join(p.materiais), p.perfil, f"{p.min_largura:g} µm", f"{p.min_espaco:g} µm", f"{p.max_aspecto:g}",
                    f"{p.colagem} ({p.resistencia_colagem[0]/1e3:g}–{p.resistencia_colagem[1]/1e3:g} kPa)"]
            for j, v in enumerate(vals):
                t.setItem(i, j, QTableWidgetItem(v))
        abas.addTab(t, "Processos")
        t = _tabela(["chave", "referência", "acervo"])
        t.setRowCount(len(REF))
        for i, (k, r) in enumerate(REF.items()):
            for j, v in enumerate([k, r["txt"] + (f"  doi:{r['doi']}" if r["doi"] else ""), "sim" if r["acervo"] else "—"]):
                t.setItem(i, j, QTableWidgetItem(v))
        abas.addTab(t, "Referências")
        lay.addWidget(abas, 1)


class TelaMemorial(QWidget):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        barra = QWidget(); theme.mark(barra, surface="chrome")
        bl = QHBoxLayout(barra); bl.setContentsMargins(16, 6, 16, 6)
        bl.addWidget(eyebrow("memorial de cálculo"))
        bl.addStretch(1)
        bl.addWidget(button("Atualizar (com Monte Carlo)", "", on_click=self.atualizar))
        bl.addWidget(button("Salvar HTML…", "", on_click=self.salvar_html))
        bl.addWidget(button("Salvar PDF…", "primary", on_click=self.salvar_pdf))
        lay.addWidget(barra)
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            self.web = QWebEngineView()
        except ImportError:
            from PySide6.QtWidgets import QTextBrowser
            self.web = QTextBrowser()
        lay.addWidget(self.web, 1)
        self.html = ""

    def atualizar(self):
        from ...memorial.relatorio import gerar_html
        R = self.doc.analisar_completo(2000)
        self.html = gerar_html(R)
        if hasattr(self.web, "setHtml"):
            self.web.setHtml(self.html, QUrl("file:///"))

    def mostrar(self):
        if not self.html:
            self.atualizar()

    def salvar_html(self):
        if not self.html:
            self.atualizar()
        c, _ = QFileDialog.getSaveFileName(self, "Salvar memorial", str(Path.home() / f"{self.doc.chip.nome}.html"), "HTML (*.html)")
        if c:
            Path(c).write_text(self.html)

    def salvar_pdf(self):
        if not self.html:
            self.atualizar()
        c, _ = QFileDialog.getSaveFileName(self, "Salvar memorial em PDF", str(Path.home() / f"{self.doc.chip.nome}.pdf"), "PDF (*.pdf)")
        if c and hasattr(self.web, "page"):
            self.web.page().printToPdf(c)
