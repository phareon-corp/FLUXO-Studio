"""Ponto de entrada do FLUXO-Studio."""
from __future__ import annotations

import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fluxo-studio", description="Simulador de microfluídica Phareon")
    ap.add_argument("arquivo", nargs="?", help="chip .fluxo para abrir")
    ap.add_argument("--validar", action="store_true", help="roda a bateria de validação física e sai")
    ap.add_argument("--memorial", metavar="CHIP", help="gera o memorial HTML de um .fluxo (ou nome de exemplo) e sai")
    ap.add_argument("--tema", choices=("claro", "escuro"), default="claro")
    a = ap.parse_args(argv)
    if a.validar:
        from .validacao.casos import rodar
        sys.exit(0 if rodar() else 1)
    if a.memorial:
        from pathlib import Path
        from .exemplos import EXEMPLOS
        from .geometria.montagem import Chip
        from .memorial.relatorio import gerar_html
        from .nucleo.analise import analisar
        chip = EXEMPLOS[a.memorial][1]() if a.memorial in EXEMPLOS else Chip.de_json(Path(a.memorial).read_text())
        out = Path(f"{chip.nome}.html")
        out.write_text(gerar_html(analisar(chip, n_mc=2000)))
        print(out.resolve())
        return
    from PySide6.QtWidgets import QApplication
    from .ui import theme
    from .ui.janela import Janela
    app = QApplication(sys.argv[:1])
    app.setApplicationName("FLUXO-Studio")
    app.setOrganizationName("Phareon")
    app.setDesktopFileName("fluxo-studio")
    theme.apply(app, a.tema)
    j = Janela()
    if a.arquivo:
        from pathlib import Path
        j.doc.abrir(Path(a.arquivo))
        j.ir("montagem")
    j.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
