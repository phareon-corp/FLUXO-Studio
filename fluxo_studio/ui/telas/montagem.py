"""Tela de montagem: paleta de estruturas · prancheta · inspetor · faixa de resultados ao vivo."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QSplitter, QVBoxLayout, QWidget)

from .. import theme
from ...geometria.biblioteca import ESTRUTURAS
from ...geometria.montagem import Conexao, Instancia
from ..widgets.common import button, eyebrow, label, stretch, vline
from ..widgets.inspetor import Inspetor
from ..widgets.prancheta import Prancheta


class Paleta(QWidget):
    def __init__(self, ao_escolher):
        super().__init__()
        theme.mark(self, surface="raised")
        self.setFixedWidth(272)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 16, 8, 12)
        lay.addWidget(eyebrow("estruturas"))
        self.lista = QListWidget()
        self.lista.setFrameShape(QListWidget.Shape.NoFrame)
        cats = {}
        for cls in ESTRUTURAS.values():
            cats.setdefault(cls.categoria, []).append(cls)
        for cat in ("Interfaces", "Canais", "Câmaras", "Mistura", "Gotas", "Separação", "Distribuição", "Controle"):
            if cat not in cats:
                continue
            cab = QListWidgetItem(cat.upper())
            cab.setFlags(Qt.ItemFlag.NoItemFlags)
            cab.setFont(theme.font("mono", "micro", "medium", "widest"))
            cab.setForeground(theme.qcolor("ink-faint"))
            self.lista.addItem(cab)
            for cls in cats[cat]:
                it = QListWidgetItem("   " + cls.nome)
                it.setData(Qt.ItemDataRole.UserRole, cls.tipo)
                it.setToolTip(cls.descricao)
                self.lista.addItem(it)
        self.lista.itemClicked.connect(lambda it: it.data(Qt.ItemDataRole.UserRole) and ao_escolher(it.data(Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.lista, 1)
        lay.addWidget(label("Clique numa estrutura e depois na prancheta. R gira, M espelha, Del apaga, F enquadra, "
                            "botão do meio desloca.", "hint", wrap=True))


class FaixaResultados(QWidget):
    """Resumo ao vivo do nível N0 no rodapé da prancheta."""

    def __init__(self, doc):
        super().__init__()
        theme.mark(self, surface="chrome")
        self.setFixedHeight(theme.dimension("strip-height") + 8)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(16, 4, 16, 4)
        self.lay.setSpacing(18)
        self.campos = {}
        for k, rot in (("situacao", "situação"), ("erros", "erros DRC"), ("re", "Re máx"), ("pmax", "p máx"),
                       ("saida", "vazão de saída"), ("t", "cálculo")):
            col = QVBoxLayout(); col.setSpacing(0)
            col.addWidget(eyebrow(rot))
            v = QLabel("—"); v.setFont(theme.font("mono", "small", "medium", "wide"))
            col.addWidget(v)
            self.lay.addLayout(col)
            self.campos[k] = v
        self.lay.addWidget(stretch())
        self.cursor = QLabel("")
        self.cursor.setFont(theme.font("mono", "tiny", spacing="wide"))
        theme.mark(self.cursor, role="dim")
        self.lay.addWidget(self.cursor)
        doc.analisado.connect(self.atualizar)

    def atualizar(self, R):
        if R is None:
            return
        st = R.status_geral()
        self.campos["situacao"].setText({"ok": "pronto", "atencao": "atenção", "erro": "erro"}[st])
        theme.mark(self.campos["situacao"], role="error" if st == "erro" else "")
        theme.restyle(self.campos["situacao"])
        self.campos["erros"].setText(str(sum(1 for v in R.violacoes if v.status == "erro")))
        h = next((h for h in R.hipoteses if h.nome.startswith("Escoamento")), None)
        self.campos["re"].setText(h.valor.split("(")[0].replace("Re máx = ", "") if h else "—")
        if R.res:
            self.campos["pmax"].setText(f"{max(abs(v) for v in R.res.p.values())/1e3:.3g} kPa")
            saidas = []
            for inst in R.chip.instancias:
                if inst.tipo == "porta" and int(inst.p()["condicao"]) == 2:
                    q = 0.0
                    for c in R.circ.canais:
                        if c.b == inst.id: q += R.res.Q[c.nome]
                        if c.a == inst.id: q -= R.res.Q[c.nome]
                    saidas.append(f"{q*6e10:.3g}")
            self.campos["saida"].setText(" · ".join(saidas) + " µL/min" if saidas else "—")
        else:
            self.campos["pmax"].setText("—"); self.campos["saida"].setText("—")
        self.campos["t"].setText(f"{R.tempo_s*1000:.0f} ms")


class TelaMontagem(QWidget):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.paleta = Paleta(self._escolher)
        lay.addWidget(self.paleta)
        lay.addWidget(vline())
        centro = QWidget()
        cl = QVBoxLayout(centro); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(0)
        barra = QWidget(); theme.mark(barra, surface="chrome")
        bl = QHBoxLayout(barra); bl.setContentsMargins(12, 6, 12, 6); bl.setSpacing(6)
        self.b_sel = button("Selecionar", "segment", checkable=True, on_click=lambda: self._modo("selecionar"))
        self.b_lig = button("Ligar portas", "segment", checkable=True, on_click=lambda: self._modo("ligar"),
                            tooltip="Clique numa porta e depois em outra para criar um canal.")
        self.b_sel.setChecked(True)
        self.b_cot = button("Cotas", "segment", checkable=True, on_click=self._cotas)
        self.b_cot.setChecked(True)
        bl.addWidget(self.b_sel); bl.addWidget(self.b_lig); bl.addWidget(vline()); bl.addWidget(self.b_cot)
        bl.addWidget(button("Enquadrar", "ghost", on_click=lambda: self.prancheta.enquadrar()))
        bl.addWidget(button("Girar 90°", "ghost", on_click=lambda: self._tecla("girar")))
        bl.addWidget(button("Espelhar", "ghost", on_click=lambda: self._tecla("espelhar")))
        bl.addWidget(button("Apagar", "ghost", on_click=lambda: self._tecla("apagar")))
        bl.addWidget(stretch())
        self.dica = label("", "hint")
        bl.addWidget(self.dica)
        cl.addWidget(barra)
        self.prancheta = Prancheta(doc)
        cl.addWidget(self.prancheta, 1)
        self.faixa = FaixaResultados(doc)
        cl.addWidget(self.faixa)
        lay.addWidget(centro, 1)
        lay.addWidget(vline())
        self.inspetor = Inspetor(doc)
        lay.addWidget(self.inspetor)

        p = self.prancheta
        p.selecionou.connect(doc.selecionar)
        p.moveu.connect(self._mover)
        p.ligar.connect(self._ligar)
        p.colocar.connect(self._colocar)
        p.tecla.connect(self._tecla)
        p.cursor_um.connect(lambda x, y: self.faixa.cursor.setText(f"x {x/1000:8.3f} mm   y {y/1000:8.3f} mm"))
        doc.mudou.connect(p.redesenhar)
        doc.analisado.connect(lambda _: p.redesenhar())
        doc.selecao.connect(lambda _: p.redesenhar())
        p.redesenhar()

    # ── ações ─────────────────────────────────────────────────────────
    def _modo(self, m, tipo=""):
        self.prancheta.definir_modo(m, tipo)
        self.b_sel.setChecked(m == "selecionar")
        self.b_lig.setChecked(m == "ligar")
        self.dica.setText({"ligar": "clique em duas portas", "colocar": f"clique para posicionar: {ESTRUTURAS[tipo].nome}" if tipo else "",
                           "selecionar": ""}[m])
        self.prancheta.setFocus()

    def _escolher(self, tipo):
        self._modo("colocar", tipo)

    def _colocar(self, tipo, x, y):
        def f(chip):
            prefixo = {"porta": "P", "canal": "C", "serpentina": "S", "espiral": "E", "juncao_t": "T",
                       "flow_focusing": "FF", "juncao_y": "Y", "camara": "K", "herringbone": "H", "dld": "D",
                       "valvula": "V", "contracao": "CE", "divisor": "DV", "gradiente": "G"}.get(tipo, "X")
            iid = chip.novo_id(prefixo)
            chip.instancias.append(Instancia(iid, tipo, {}, x, y))
            return iid
        iid = self.doc.editar(f)
        self._modo("selecionar")
        self.doc.selecionar(iid)

    def _mover(self, iid, x, y):
        def f(chip):
            i = chip.inst(iid); i.x, i.y = x, y
        self.doc.editar(f)
        self.inspetor.reconstruir()

    def _ligar(self, ia, pa, ib, pb):
        def f(chip):
            ga, gb = chip.inst(ia).geometria(), chip.inst(ib).geometria()
            w = min(ga.portas[pa].w if chip.inst(ia).tipo != "porta" else 1e9,
                    gb.portas[pb].w if chip.inst(ib).tipo != "porta" else 1e9)
            if w > 1e8:
                w = 100.0
            cid = chip.novo_id("c")
            chip.conexoes.append(Conexao(cid, (ia, pa), (ib, pb), w=w))
            return cid
        cid = self.doc.editar(f)
        self.doc.selecionar(cid)
        self._modo("ligar")

    def _tecla(self, t):
        sel = self.doc.selecionado
        if t == "cancelar":
            self._modo("selecionar"); return
        if not sel:
            return
        chip = self.doc.chip
        eh_inst = any(i.id == sel for i in chip.instancias)
        if t == "apagar":
            def f(c):
                c.instancias = [i for i in c.instancias if i.id != sel]
                c.conexoes = [k for k in c.conexoes if k.id != sel and k.de[0] != sel and k.para[0] != sel]
            self.doc.editar(f)
            self.doc.selecionar("")
        elif eh_inst and t == "girar":
            self.doc.editar(lambda c: setattr(c.inst(sel), "rot", (c.inst(sel).rot + 90) % 360))
            self.inspetor.reconstruir()
        elif eh_inst and t == "espelhar":
            self.doc.editar(lambda c: setattr(c.inst(sel), "espelho", not c.inst(sel).espelho))

    def _cotas(self):
        self.prancheta.mostrar_cotas = self.b_cot.isChecked()
        self.prancheta.redesenhar()
