"""Janela principal: cabeçalho com navegação, telas e arquivo/exportação."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QHBoxLayout, QMainWindow, QMenu, QMessageBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import theme
from ..exemplos import EXEMPLOS
from ..geometria import exportar
from ..geometria.montagem import Chip
from .estado import Documento
from .telas.escoamento import TelaEscoamento
from .telas.fabricacao import TelaFabricacao
from .telas.montagem import TelaMontagem
from .telas.outras import TelaInicio, TelaMateriais, TelaMemorial
from .telas.simulacao import TelaSimulacao
from .widgets.common import button, label, stretch

PASTA = Path.home() / "Simulações" / "fluxo"


class Janela(QMainWindow):
    def __init__(self):
        super().__init__()
        self.doc = Documento(EXEMPLOS["Gerador de gotas em T"][1]())
        self.setWindowTitle("FLUXO-Studio")
        self.setMinimumSize(theme.dimension("window-min-width"), theme.dimension("window-min-height"))
        raiz = QWidget(); rl = QVBoxLayout(raiz); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(0)
        rl.addWidget(self._cabecalho())
        self.pilha = QStackedWidget()
        self.telas = {
            "inicio": TelaInicio(self.novo, self.abrir, self._exemplo, EXEMPLOS),
            "montagem": TelaMontagem(self.doc),
            "simulacao": TelaSimulacao(self.doc),
            "escoamento": TelaEscoamento(self.doc),
            "fabricacao": TelaFabricacao(self.doc),
            "materiais": TelaMateriais(),
            "memorial": TelaMemorial(self.doc),
        }
        for t in self.telas.values():
            self.pilha.addWidget(t)
        rl.addWidget(self.pilha, 1)
        self.setCentralWidget(raiz)
        self._atalhos()
        self.doc.caminho_mudou.connect(lambda _: self._titulo())
        self.doc.mudou.connect(self._titulo)
        self.ir("inicio")
        self.doc._timer.start()

    def _cabecalho(self):
        h = QWidget(); theme.mark(h, surface="chrome")
        h.setFixedHeight(theme.dimension("header-height"))
        l = QHBoxLayout(h); l.setContentsMargins(20, 0, 16, 0); l.setSpacing(4)
        marca = label("FLUXO-Studio", "brand")
        l.addWidget(marca)
        l.addSpacing(6)
        l.addWidget(label("Phareon", "hint"))
        l.addSpacing(24)
        self.nav = QButtonGroup(self); self.nav.setExclusive(True)
        self.b_nav = {}
        for k, rot in (("inicio", "Início"), ("montagem", "Montagem"), ("simulacao", "Simulação"), ("escoamento", "Escoamento"),
                       ("fabricacao", "Fabricação"), ("materiais", "Bibliotecas"), ("memorial", "Memorial")):
            b = button(rot, "nav", checkable=True, on_click=lambda _=False, k=k: self.ir(k))
            self.nav.addButton(b); self.b_nav[k] = b
            l.addWidget(b)
        l.addWidget(stretch())
        self.lbl_arquivo = label("", "hint")
        l.addWidget(self.lbl_arquivo)
        l.addSpacing(10)
        exp = button("Exportar", "")
        m = QMenu(exp)
        for rot, fn in (("Desenho cotado (SVG)…", self.exp_svg), ("Máscara / CAM (DXF, mm)…", lambda: self.exp_dxf(False)),
                        ("Máscara compensando a retração (DXF)…", lambda: self.exp_dxf(True)), (None, None),
                        ("Chip 3D (STL)…", lambda: self.exp_stl("chip")), ("Molde para PDMS (STL)…", lambda: self.exp_stl("molde")),
                        ("Modelo OpenSCAD do chip…", lambda: self.exp_scad("chip")), ("Modelo OpenSCAD do molde…", lambda: self.exp_scad("molde"))):
            if rot is None:
                m.addSeparator(); continue
            a = m.addAction(rot); a.triggered.connect(fn)
        exp.setMenu(m)
        l.addWidget(exp)
        l.addWidget(button("Salvar", "primary", on_click=self.salvar))
        self.b_tema = button("Escuro", "ghost", on_click=self._tema)
        l.addWidget(self.b_tema)
        return h

    def _atalhos(self):
        for seq, fn in ((QKeySequence.StandardKey.New, self.novo), (QKeySequence.StandardKey.Open, self.abrir),
                        (QKeySequence.StandardKey.Save, self.salvar), (QKeySequence.StandardKey.SaveAs, self.salvar_como),
                        (QKeySequence.StandardKey.Undo, self.doc.desfazer), (QKeySequence.StandardKey.Redo, self.doc.refazer)):
            a = QAction(self); a.setShortcut(seq); a.triggered.connect(fn); self.addAction(a)
        self.doc.mudou.connect(lambda: None)

    def ir(self, k):
        if k != "escoamento":
            self.telas["escoamento"].ocultar()
        self.pilha.setCurrentWidget(self.telas[k])
        if k == "escoamento":
            self.telas[k].mostrar()
        self.b_nav[k].setChecked(True)
        if k == "memorial":
            self.telas[k].mostrar()
        if k == "montagem":
            self.telas[k].prancheta.setFocus()

    def _titulo(self):
        nome = self.doc.caminho.name if self.doc.caminho else "sem arquivo"
        self.lbl_arquivo.setText(f"{self.doc.chip.nome} · {nome}{' •' if self.doc.sujo else ''}")

    def _tema(self):
        novo = "escuro" if theme.current() == "claro" else "claro"
        from PySide6.QtWidgets import QApplication
        theme.apply(QApplication.instance(), novo)
        self.b_tema.setText("Claro" if novo == "escuro" else "Escuro")
        self.telas["montagem"].prancheta.redesenhar()

    # ── arquivo ───────────────────────────────────────────────────────
    def _descartar_ok(self):
        if not self.doc.sujo:
            return True
        r = QMessageBox.question(self, "Alterações não salvas", "Descartar as alterações do chip atual?")
        return r == QMessageBox.StandardButton.Yes

    def novo(self):
        if self._descartar_ok():
            self.doc.substituir(Chip())
            self.telas["montagem"].prancheta._enquadrado = False
            self.ir("montagem")

    def _exemplo(self, fabrica):
        if self._descartar_ok():
            self.doc.substituir(fabrica())
            self.telas["montagem"].prancheta._enquadrado = False
            self.telas["montagem"].prancheta.redesenhar()
            self.ir("montagem")

    def abrir(self):
        if not self._descartar_ok():
            return
        PASTA.mkdir(parents=True, exist_ok=True)
        c, _ = QFileDialog.getOpenFileName(self, "Abrir chip", str(PASTA), "Chip FLUXO (*.fluxo)")
        if c:
            self.doc.abrir(Path(c))
            self.telas["montagem"].prancheta._enquadrado = False
            self.telas["montagem"].prancheta.redesenhar()
            self.ir("montagem")

    def salvar(self):
        if self.doc.caminho is None:
            return self.salvar_como()
        self.doc.salvar()

    def salvar_como(self):
        PASTA.mkdir(parents=True, exist_ok=True)
        c, _ = QFileDialog.getSaveFileName(self, "Salvar chip", str(PASTA / f"{self.doc.chip.nome}.fluxo"), "Chip FLUXO (*.fluxo)")
        if c:
            self.doc.salvar(Path(c if c.endswith(".fluxo") else c + ".fluxo"))

    def _destino(self, titulo, ext, filtro):
        PASTA.mkdir(parents=True, exist_ok=True)
        c, _ = QFileDialog.getSaveFileName(self, titulo, str(PASTA / f"{self.doc.chip.nome}{ext}"), filtro)
        return Path(c) if c else None

    def exp_svg(self):
        d = self._destino("Exportar SVG", ".svg", "SVG (*.svg)")
        if d:
            d.write_text(exportar.svg(self.doc.chip))

    def exp_dxf(self, comp):
        d = self._destino("Exportar DXF", "-mascara.dxf" if comp else ".dxf", "DXF (*.dxf)")
        if d:
            exportar.dxf(self.doc.chip, d, compensar_retracao=comp)

    def exp_scad(self, modo):
        d = self._destino("Exportar OpenSCAD", f"-{modo}.scad", "OpenSCAD (*.scad)")
        if d:
            d.write_text(exportar.scad(self.doc.chip, modo))

    def exp_stl(self, modo):
        d = self._destino("Exportar STL", f"-{modo}.stl", "STL (*.stl)")
        if d:
            try:
                exportar.stl(self.doc.chip, d, modo)
            except Exception as e:
                QMessageBox.warning(self, "STL", str(e))

    def closeEvent(self, ev):
        if self._descartar_ok():
            self.telas["escoamento"].encerrar()
            ev.accept()
        else:
            ev.ignore()
