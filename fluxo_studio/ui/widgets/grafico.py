"""Gráfico matplotlib embutido, vestido com os tokens do tema."""
from __future__ import annotations

import matplotlib

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib import font_manager as _fm
from pathlib import Path as _P

# fontes da marca instaladas localmente (~/.local/share/fonts/phareon); o matplotlib não lê o fontconfig
for _f in list((_P.home() / ".local/share/fonts").rglob("*.[ot]tf")):
    if any(n in _f.name for n in ("Geist", "Bricolage", "Instrument")):
        try:
            _fm.fontManager.addfont(str(_f))
        except Exception:
            pass
matplotlib.rcParams["font.family"] = ["Geist Mono", "DejaVu Sans Mono"]

from .. import theme


def _rgba(chave):
    c = theme.qcolor(chave)
    return (c.redF(), c.greenF(), c.blueF(), c.alphaF())


class Grafico(FigureCanvasQTAgg):
    def __init__(self, largura=5, altura=3.2):
        self.fig = Figure(figsize=(largura, altura), dpi=100, layout="constrained")
        super().__init__(self.fig)
        self.ax = self.fig.add_subplot(111)
        self.estilizar()

    def estilizar(self, ax=None):
        ax = ax or self.ax
        bg, ink, dim, linha = _rgba("bg"), _rgba("ink"), _rgba("ink-dim"), _rgba("line-strong")
        self.fig.set_facecolor(bg)
        ax.set_facecolor(bg)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(linha[:3]); ax.spines[s].set_alpha(linha[3])
        ax.tick_params(colors=dim, labelsize=9)
        ax.xaxis.label.set_color(dim); ax.yaxis.label.set_color(dim)
        ax.title.set_color(ink)
        fam = theme.resolve_family("mono")
        for t in ax.get_xticklabels() + ax.get_yticklabels():
            t.set_fontfamily(fam)
        r, g, b, a = _rgba("line-strong")
        ax.grid(True, color=(r, g, b), alpha=a, linewidth=0.6)
        ax.set_axisbelow(True)

    def limpar(self):
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)
        self.estilizar()

    @staticmethod
    def cor(chave):
        return _rgba(chave)
