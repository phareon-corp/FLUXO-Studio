"""Documento aberto: o chip, o histórico de edições e a análise ao vivo.

Toda edição passa por :meth:`Documento.editar`, que guarda um instantâneo para
desfazer e agenda a análise N0. A análise ao vivo roda sem Monte Carlo
(propagação linear apenas, alguns milissegundos); a tela de simulação pede a
completa.
"""
from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..geometria.montagem import Chip
from ..nucleo.analise import Relatorio, analisar


class Documento(QObject):
    mudou = Signal()                 # geometria/parâmetros mudaram
    analisado = Signal(object)       # Relatorio novo
    selecao = Signal(str)            # id selecionado ("" = chip)
    caminho_mudou = Signal(str)

    def __init__(self, chip: Chip | None = None):
        super().__init__()
        self.chip = chip or Chip()
        self.caminho: Path | None = None
        self.relatorio: Relatorio | None = None
        self.selecionado = ""
        self.sujo = False
        self._desfazer: list[str] = []
        self._refazer: list[str] = []
        self._timer = QTimer(self, singleShot=True, interval=120)
        self._timer.timeout.connect(self._rodar)
        self.n_mc_vivo = 0

    # ── edição ────────────────────────────────────────────────────────
    def editar(self, funcao, *args, **kw):
        """Aplica ``funcao(chip, ...)`` guardando o estado anterior."""
        self._desfazer.append(self.chip.para_json())
        if len(self._desfazer) > 200:
            self._desfazer.pop(0)
        self._refazer.clear()
        r = funcao(self.chip, *args, **kw)
        self._apos_mudanca()
        return r

    def desfazer(self):
        if self._desfazer:
            self._refazer.append(self.chip.para_json())
            self.chip = Chip.de_json(self._desfazer.pop())
            self._apos_mudanca()

    def refazer(self):
        if self._refazer:
            self._desfazer.append(self.chip.para_json())
            self.chip = Chip.de_json(self._refazer.pop())
            self._apos_mudanca()

    def substituir(self, chip: Chip, caminho: Path | None = None):
        self.chip = chip
        self.caminho = caminho
        self._desfazer.clear(); self._refazer.clear()
        self.sujo = False
        self.selecionar("")
        self.caminho_mudou.emit(str(caminho or ""))
        self.mudou.emit()
        self._timer.start()

    def _apos_mudanca(self):
        self.sujo = True
        ids = {i.id for i in self.chip.instancias} | {c.id for c in self.chip.conexoes}
        if self.selecionado and self.selecionado not in ids:
            self.selecionar("")
        self.mudou.emit()
        self._timer.start()

    def selecionar(self, id_: str):
        self.selecionado = id_
        self.selecao.emit(id_)

    # ── análise ───────────────────────────────────────────────────────
    def _rodar(self):
        try:
            self.relatorio = analisar(self.chip, n_mc=self.n_mc_vivo)
        except Exception as e:   # nunca derruba a interface
            r = Relatorio(self.chip)
            r.problemas = [f"Falha na análise: {e}"]
            self.relatorio = r
        self.analisado.emit(self.relatorio)

    def analisar_completo(self, n_mc=2000) -> Relatorio:
        self.relatorio = analisar(self.chip, n_mc=n_mc)
        self.analisado.emit(self.relatorio)
        return self.relatorio

    # ── arquivo ───────────────────────────────────────────────────────
    def salvar(self, caminho: Path | None = None):
        caminho = Path(caminho or self.caminho)
        caminho.write_text(self.chip.para_json())
        self.caminho = caminho
        self.sujo = False
        self.caminho_mudou.emit(str(caminho))

    def abrir(self, caminho: Path):
        self.substituir(Chip.de_json(Path(caminho).read_text()), Path(caminho))
