"""Inspetor: parâmetros da estrutura, da conexão ou do chip selecionado,
mais a análise ao vivo da seleção."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QLineEdit, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from .. import theme
from ...dados import fluidos as flu
from ...dados import materiais as mat
from ...dados.referencias import REF
from ...fabricacao.processos import PROCESSOS
from ...geometria.biblioteca import ESTRUTURAS
from .common import eyebrow, hline, label


def _num(valor, minimo=-1e9, maximo=1e9, passo=1.0, sufixo="", casas=None, inteiro=False):
    if inteiro:
        s = QSpinBox(); s.setRange(int(minimo), int(maximo)); s.setValue(int(valor)); s.setSingleStep(int(max(1, passo)))
    else:
        s = QDoubleSpinBox()
        s.setDecimals(casas if casas is not None else (0 if passo >= 1 else 3))
        s.setRange(minimo, maximo); s.setSingleStep(passo); s.setValue(valor)
    if sufixo:
        s.setSuffix(f" {sufixo}")
    s.setKeyboardTracking(False)
    s.setFont(theme.font("mono", "small"))
    return s


def _combo(opcoes: list[tuple[str, str]], atual: str):
    c = QComboBox()
    for chave, rot in opcoes:
        c.addItem(rot, chave)
    i = c.findData(atual)
    c.setCurrentIndex(max(0, i))
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(12)
    for k in range(c.count()):
        c.setItemData(k, c.itemText(k), Qt.ItemDataRole.ToolTipRole)
    return c


class Inspetor(QScrollArea):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.setWidgetResizable(True)
        self.setFixedWidth(380)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        theme.mark(self, surface="raised")
        self._alvo = None
        doc.selecao.connect(lambda _: self.reconstruir())
        doc.analisado.connect(self._atualizar_analise)
        self._analise_box = None
        self.reconstruir()

    # ── construção ────────────────────────────────────────────────────
    def reconstruir(self):
        host = QWidget()
        theme.mark(host, surface="raised")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(10)
        sel = self.doc.selecionado
        chip = self.doc.chip
        self._alvo = sel
        if sel and any(i.id == sel for i in chip.instancias):
            self._instancia(lay, chip.inst(sel))
        elif sel and any(c.id == sel for c in chip.conexoes):
            self._conexao(lay, next(c for c in chip.conexoes if c.id == sel))
        else:
            self._chip(lay)
        self._analise_box = QVBoxLayout()
        self._analise_box.setSpacing(6)
        lay.addWidget(hline())
        lay.addLayout(self._analise_box)
        lay.addStretch(1)
        self.setWidget(host)
        self._atualizar_analise(self.doc.relatorio)

    def _form(self, lay):
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        f.setVerticalSpacing(6)
        lay.addLayout(f)
        return f

    def _instancia(self, lay, inst):
        cls = ESTRUTURAS[inst.tipo]
        lay.addWidget(eyebrow(f"{cls.categoria} · {inst.id}"))
        lay.addWidget(label(cls.nome, "title", wrap=True))
        lay.addWidget(label(cls.descricao, "dim", wrap=True))
        if cls.refs:
            refs = "; ".join(REF[k]["txt"].split(",")[0] + (" (acervo)" if REF[k]["acervo"] else "") for k in cls.refs if k in REF)
            lay.addWidget(label("Base: " + refs, "hint", wrap=True))
        lay.addWidget(hline())
        f = self._form(lay)
        rot = QLineEdit(inst.rotulo)
        rot.editingFinished.connect(lambda: self.doc.editar(lambda c: setattr(c.inst(inst.id), "rotulo", rot.text())))
        f.addRow("Rótulo", rot)
        pv = inst.p()
        for p in cls.parametros():
            if p.opcoes:
                w = _combo([(str(i), o) for i, o in enumerate(p.opcoes)], str(int(pv[p.nome])))
                w.currentIndexChanged.connect(lambda i, n=p.nome: self._set_param(inst.id, n, i))
            else:
                w = _num(pv[p.nome], p.minimo, p.maximo, p.passo, p.unidade, inteiro=p.inteiro)
                w.valueChanged.connect(lambda v, n=p.nome: self._set_param(inst.id, n, v))
            if p.dica:
                w.setToolTip(p.dica)
            f.addRow(p.rotulo, w)
        lay.addWidget(eyebrow("posição"))
        f2 = self._form(lay)
        for campo, rot_, suf in (("x", "X", "µm"), ("y", "Y", "µm"), ("rot", "Rotação", "°")):
            w = _num(getattr(inst, campo), -1e6, 1e6, 90 if campo == "rot" else self.doc.chip.grade or 10, suf)
            w.valueChanged.connect(lambda v, c_=campo: self.doc.editar(lambda ch: setattr(ch.inst(inst.id), c_, v)))
            f2.addRow(rot_, w)

    def _set_param(self, iid, nome, v):
        def f(chip):
            chip.inst(iid).params[nome] = v
        self.doc.editar(f)

    def _conexao(self, lay, con):
        lay.addWidget(eyebrow(f"conexão · {con.id}"))
        lay.addWidget(label(f"{con.de[0]}.{con.de[1]} → {con.para[0]}.{con.para[1]}", "title", wrap=True))
        lay.addWidget(label("Canal de ligação entre portas. Curvas com filete de raio r; a rota 'auto' escolhe reta ou em Z.",
                            "dim", wrap=True))
        f = self._form(lay)

        def setc(attr, v):
            def g(chip):
                setattr(next(c for c in chip.conexoes if c.id == con.id), attr, v)
            self.doc.editar(g)
        w = _num(con.w, 1, 1e5, 5, "µm"); w.valueChanged.connect(lambda v: setc("w", v)); f.addRow("Largura", w)
        r = _num(con.raio, 0, 1e5, 50, "µm"); r.valueChanged.connect(lambda v: setc("raio", v)); f.addRow("Raio das curvas", r)
        rota = _combo([("auto", "automática"), ("reta", "reta"), ("L", "em L"), ("Z", "em Z")], con.rota)
        rota.currentIndexChanged.connect(lambda i: setc("rota", rota.itemData(i))); f.addRow("Rota", rota)

    def _chip(self, lay):
        chip = self.doc.chip
        lay.addWidget(eyebrow("chip"))
        nome = QLineEdit(chip.nome)
        nome.setFont(theme.font("display", "title", "medium", "tight"))
        nome.editingFinished.connect(lambda: self.doc.editar(lambda c: setattr(c, "nome", nome.text())))
        lay.addWidget(nome)

        def setc(attr, v):
            self.doc.editar(lambda c: setattr(c, attr, v))
        lay.addWidget(eyebrow("substrato"))
        f = self._form(lay)
        for attr, rot, passo in (("largura", "Largura", 1000), ("altura", "Altura", 1000), ("espessura", "Espessura", 500),
                                 ("raio_canto", "Raio dos cantos", 250), ("t_teto", "Material sobre os canais", 250),
                                 ("grade", "Grade de encaixe", 10)):
            w = _num(getattr(chip, attr), 0, 2e5, passo, "µm")
            w.valueChanged.connect(lambda v, a=attr: setc(a, v))
            f.addRow(rot, w)
        lay.addWidget(eyebrow("fabricação"))
        f = self._form(lay)
        pc = _combo([(k, p.nome) for k, p in PROCESSOS.items()], chip.processo)

        def troca_proc(i):
            k = pc.itemData(i)
            def g(c):
                c.processo = k
                if c.material not in PROCESSOS[k].materiais:
                    c.material = PROCESSOS[k].materiais[0]
                if c.tampa not in PROCESSOS[k].tampa:
                    c.tampa = PROCESSOS[k].tampa[0]
            self.doc.editar(g)
            self.reconstruir()
        pc.currentIndexChanged.connect(troca_proc)
        f.addRow("Processo", pc)
        mats = [(k, mat.MATERIAIS[k].nome) for k in PROCESSOS[chip.processo].materiais]
        mc = _combo(mats, chip.material)
        mc.currentIndexChanged.connect(lambda i: setc("material", mc.itemData(i)))
        f.addRow("Material", mc)
        tc = _combo([(k, mat.MATERIAIS[k].nome) for k in PROCESSOS[chip.processo].tampa], chip.tampa)
        tc.currentIndexChanged.connect(lambda i: setc("tampa", tc.itemData(i)))
        f.addRow("Tampa", tc)
        if chip.material == "pdms":
            w = _num(chip.T_cura, 25, 200, 5, "°C")
            w.setToolTip("O módulo do PDMS cresce com a temperatura de cura (Johnston et al. 2014).")
            w.valueChanged.connect(lambda v: setc("T_cura", v))
            f.addRow("Cura do PDMS", w)
        for camada in ("fluido", "sulcos", "controle"):
            w = _num(chip.h_camadas.get(camada, 0), 0.5, 5000, 5, "µm")

            def seth(v, cam=camada):
                def g(c):
                    c.h_camadas = dict(c.h_camadas) | {cam: v}
                self.doc.editar(g)
            w.valueChanged.connect(seth)
            f.addRow(f"Profundidade {camada}", w)
        inc = QCheckBox("Incluir tolerâncias do processo")
        inc.setChecked(chip.incerteza_fabricacao)
        inc.toggled.connect(lambda b: setc("incerteza_fabricacao", b))
        f.addRow("", inc)
        lay.addWidget(eyebrow("fluidos"))
        f = self._form(lay)
        liqs = [(k, l.nome) for k, l in flu.LIQUIDOS.items()]
        fc = _combo(liqs, chip.fluido)
        fc.currentIndexChanged.connect(lambda i: setc("fluido", fc.itemData(i)))
        f.addRow("Fase contínua", fc)
        fd = _combo(liqs, chip.fluido_disperso)
        fd.currentIndexChanged.connect(lambda i: setc("fluido_disperso", fd.itemData(i)))
        f.addRow("Fase dispersa", fd)
        d = _num(chip.D_especie * 1e9, 1e-6, 1e3, 0.1, "×10⁻⁹ m²/s", casas=4)
        d.setToolTip("Difusividade da espécie de interesse: íon ≈ 2, glicose ≈ 0,6, proteína ≈ 0,04 ×10⁻⁹ m²/s.")
        d.valueChanged.connect(lambda v: setc("D_especie", v * 1e-9))
        f.addRow("Difusividade", d)
        t = _num(chip.temperatura, 0, 100, 1, "°C")
        t.valueChanged.connect(lambda v: setc("temperatura", v))
        f.addRow("Temperatura", t)

    # ── análise da seleção ────────────────────────────────────────────
    def _atualizar_analise(self, R):
        if self._analise_box is None:
            return
        while self._analise_box.count():
            it = self._analise_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if R is None:
            return
        sel = self.doc.selecionado
        self._analise_box.addWidget(eyebrow("análise ao vivo · N0"))
        itens = []
        if sel:
            itens = [(a.titulo, a.texto, a.status) for a in R.achados.get(sel, [])]
            itens += [(v.regra, v.texto, v.status) for v in R.violacoes if v.alvo == sel and v.status != "ok"]
            if R.res:
                for c in (R.circ.canais if R.circ else []):
                    if c.origem == sel:
                        q = R.gum.get(f"Q[{c.nome}]") if R.gum else None
                        txt = f"{q.v*6e10:.4g} ± {2*q.u*6e10:.2g} µL/min (k=2)" if q else f"{R.res.Q[c.nome]*6e10:.4g} µL/min"
                        itens.insert(0, (f"Vazão {c.nome.split('/')[-1]}", txt, "info"))
        else:
            itens = [(p, "", "erro") for p in R.problemas]
            itens += [(v.regra, v.texto, v.status) for v in R.violacoes if v.status in ("erro", "atencao")]
            itens += [(h.nome, h.valor, h.status) for h in R.hipoteses if h.status != "ok"]
        if not itens:
            self._analise_box.addWidget(label("Nada a apontar.", "dim"))
        for tit, txt, st in itens[:30]:
            w = QWidget()
            theme.mark(w, surface="raised")
            l = QVBoxLayout(w); l.setContentsMargins(0, 2, 0, 2); l.setSpacing(1)
            t = label(("● " if st in ("erro", "atencao") else "") + tit, "", wrap=True)
            t.setFont(theme.font("sans", "small", "semibold"))
            if st == "erro":
                theme.mark(t, role="error")
            l.addWidget(t)
            if txt:
                l.addWidget(label(txt, "dim", wrap=True))
            self._analise_box.addWidget(w)
