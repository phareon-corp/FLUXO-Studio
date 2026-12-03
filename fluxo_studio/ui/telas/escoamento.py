"""Tela de escoamento (nível N1): o fluido e os corantes andando pelo chip.

O campo de velocidade é resolvido uma vez por geometria (um campo-base por
entrada); mexer nas bombas só recombina os campos (linearidade de Stokes) —
por isso a resposta é imediata. Corantes, partículas e gotas avançam no tempo
físico, na GPU quando houver.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGraphicsPixmapItem, QGraphicsScene,
                               QGraphicsView, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QSlider, QVBoxLayout, QWidget)

from .. import theme
from ...geometria.biblioteca import Porta_
from ...n1 import acoplamento as A
from ...n1 import escoamento as E
from ...n1 import malha as M
from ...n1 import transporte as T
from ..widgets.common import Segmented, button, eyebrow, hline, label, stretch, vline

CORANTES = [("", "sem corante"), ("corante-1", "azul"), ("corante-2", "amarelo"), ("corante-3", "vermelho"),
            ("corante-4", "verde"), ("corante-5", "violeta")]


def _rgb(chave):
    c = theme.qcolor(chave)
    return (c.red(), c.green(), c.blue())


class _Trabalho(QObject):
    pronto = Signal(object, object)
    erro = Signal(str)
    progresso = Signal(float)

    def __init__(self, chip, n_largura, mu):
        super().__init__()
        self.chip, self.n_largura, self.mu = chip, n_largura, mu

    def rodar(self):
        try:
            _, disp = T.backend(True)
            # sem GPU o transporte é ~1000× mais lento: malha mais grossa para manter a animação utilizável
            m = M.construir(self.chip, self.n_largura, max_celulas=400_000 if "GPU" in disp else 40_000)
            s = E.resolver(m, self.mu, progresso=self.progresso.emit)
            self.pronto.emit(m, s)
        except Exception as e:  # noqa: BLE001
            self.erro.emit(str(e))


class Vista(QGraphicsView):
    sonda = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.cena = QGraphicsScene(self)
        self.setScene(self.cena)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.scale(1, -1)
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.cena.addItem(self.item)
        self.particulas = None
        self.cores_part = []
        self.gotas = []
        self._pan = None
        self._zoom_usuario = False

    def mostrar(self, img: np.ndarray, malha):
        h, w, _ = img.shape
        qi = QImage(img.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
        self.item.setPixmap(QPixmap.fromImage(qi))
        self.item.setTransform(self.item.transform().fromScale(malha.dx, malha.dx))
        self.item.setPos(malha.x0, malha.y0)
        self.cena.setSceneRect(QRectF(malha.x0, malha.y0, w * malha.dx, h * malha.dx))
        self.viewport().update()

    def enquadrar(self):
        self.fitInView(self.cena.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if not self._zoom_usuario:
            self.enquadrar()

    def drawBackground(self, p, rect):
        p.fillRect(rect, theme.qcolor("bg-2"))

    def drawForeground(self, p: QPainter, rect):
        esc = self.transform().m11()
        if self.particulas is not None and len(self.particulas[0]):
            x, y, cor = self.particulas
            r = 1.1 / esc
            p.setPen(Qt.PenStyle.NoPen)
            for k, qc in enumerate(self.cores_part):
                sel = cor == k
                if not sel.any():
                    continue
                p.setBrush(QBrush(qc))
                for xi, yi in zip(x[sel], y[sel]):
                    p.drawEllipse(QPointF(xi, yi), r, r)
        for (x, y, ang, L, w, qc) in self.gotas:
            p.save()
            p.translate(x, y)
            p.rotate(math.degrees(ang))
            path = QPainterPath()
            path.addRoundedRect(QRectF(-L / 2, -w * 0.42, L, w * 0.84), w * 0.42, w * 0.42)
            p.setBrush(QBrush(qc))
            pen = QPen(theme.qcolor("ink")); pen.setCosmetic(True); pen.setWidthF(0.8)
            p.setPen(pen)
            p.drawPath(path)
            p.restore()

    def wheelEvent(self, ev):
        f = 1.15 if ev.angleDelta().y() > 0 else 1 / 1.15
        self._zoom_usuario = True
        self.scale(f, f)

    def mousePressEvent(self, ev):
        if ev.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._pan = ev.position()

    def mouseMoveEvent(self, ev):
        sp = self.mapToScene(ev.position().toPoint())
        self.sonda.emit(sp.x(), sp.y())
        if self._pan is not None:
            d = ev.position() - self._pan
            self._pan = ev.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))

    def mouseReleaseEvent(self, ev):
        self._pan = None


class TelaEscoamento(QWidget):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.malha = None
        self.sol = None
        self.campo = None
        self.corantes = None
        self.part = None
        self.gotas = []
        self._assinatura = None
        self._thread = None
        self._cor_porta: dict[str, str] = {}
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)

        # ── esquerda: bombas e corantes
        esq = QWidget(); theme.mark(esq, surface="raised"); esq.setFixedWidth(300)
        self.esq_l = QVBoxLayout(esq); self.esq_l.setContentsMargins(16, 16, 16, 16); self.esq_l.setSpacing(8)
        self.esq_l.addWidget(eyebrow("bombas e corantes"))
        self.bombas_box = QVBoxLayout(); self.esq_l.addLayout(self.bombas_box)
        self.esq_l.addWidget(hline())
        self.esq_l.addWidget(eyebrow("malha"))
        f = QFormLayout()
        self.n_larg = QSlider(Qt.Orientation.Horizontal); self.n_larg.setRange(3, 12); self.n_larg.setValue(5)
        self.n_larg.setToolTip("Células na largura do canal mais estreito (mais = mais fiel e mais lento).")
        f.addRow("células na largura", self.n_larg)
        self.esq_l.addLayout(f)
        self.b_calc = button("Calcular campo", "primary", on_click=self.calcular)
        self.esq_l.addWidget(self.b_calc)
        self.prog = QProgressBar(); self.prog.setRange(0, 100); self.prog.setTextVisible(False); self.prog.setFixedHeight(4)
        self.esq_l.addWidget(self.prog)
        self.info_malha = label("", "hint", wrap=True)
        self.esq_l.addWidget(self.info_malha)
        self.esq_l.addStretch(1)
        lay.addWidget(esq); lay.addWidget(vline())

        # ── centro: barra + vista
        centro = QWidget(); cl = QVBoxLayout(centro); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(0)
        barra = QWidget(); theme.mark(barra, surface="chrome")
        bv = QVBoxLayout(barra); bv.setContentsMargins(12, 6, 12, 6); bv.setSpacing(4)
        bl = QHBoxLayout(); bl.setSpacing(10); bv.addLayout(bl)
        self.modo = Segmented([("corantes", "Corantes"), ("velocidade", "Velocidade"), ("pressao", "Pressão")], "corantes")
        self.modo.changed.connect(lambda *_: self._render())
        theme.mark(self.modo, surface="chrome")   # fundo da barra sem vazar estilo para os botões
        bl.addWidget(self.modo)
        self.cb_part = QCheckBox("Partículas"); self.cb_part.setChecked(True)
        self.cb_gotas = QCheckBox("Gotas (modelo N0)"); self.cb_gotas.setChecked(True)
        self.cb_gotas.setToolTip("Tampões de comprimento e frequência de Garstecki levados pelo campo — visualização, não interface resolvida.")
        self.cb_gotas.toggled.connect(lambda _: self._aplicar_vazoes(reiniciar=False))
        bl.addWidget(self.cb_part); bl.addWidget(self.cb_gotas)
        bl.addStretch(1)
        self.lbl_t = QLabel("t = 0 s"); self.lbl_t.setFont(theme.font("mono", "small", "medium", "wide"))
        bl.addWidget(self.lbl_t)
        bl2 = QHBoxLayout(); bl2.setSpacing(8); bv.addLayout(bl2)
        self.b_play = button("Pausar", "", on_click=self._play)
        bl2.addWidget(self.b_play)
        bl2.addWidget(button("Reiniciar", "ghost", on_click=self._reiniciar))
        bl2.addWidget(button("Avançar até o regime", "ghost", on_click=self._regime,
                             tooltip="Simula 2 tempos de residência sem desenhar."))
        bl2.addSpacing(12)
        bl2.addWidget(label("ritmo da simulação", "dim"))
        self.ritmo = QSlider(Qt.Orientation.Horizontal); self.ritmo.setRange(0, 100); self.ritmo.setValue(55); self.ritmo.setFixedWidth(180)
        self.ritmo.setToolTip("Passos de tempo por quadro (escala logarítmica).")
        bl2.addWidget(self.ritmo)
        bl2.addStretch(1)
        cl.addWidget(barra)
        self.vista = Vista()
        self.vista.sonda.connect(self._sonda)
        cl.addWidget(self.vista, 1)
        self.lbl_sonda = QLabel(""); self.lbl_sonda.setFont(theme.font("mono", "tiny", spacing="wide"))
        theme.mark(self.lbl_sonda, role="dim")
        rod = QWidget(); theme.mark(rod, surface="chrome"); rl = QHBoxLayout(rod); rl.setContentsMargins(14, 4, 14, 4)
        rl.addWidget(self.lbl_sonda); rl.addStretch(1)
        cl.addWidget(rod)
        lay.addWidget(centro, 1); lay.addWidget(vline())

        # ── direita: leituras
        dir_ = QScrollArea(); dir_.setWidgetResizable(True); dir_.setFixedWidth(320); theme.mark(dir_, surface="raised")
        host = QWidget(); theme.mark(host, surface="raised")
        self.dir_l = QVBoxLayout(host); self.dir_l.setContentsMargins(16, 16, 16, 16); self.dir_l.setSpacing(6)
        dir_.setWidget(host)
        lay.addWidget(dir_)
        self.leituras = label("", "", wrap=True); self.leituras.setTextFormat(Qt.TextFormat.RichText)
        self.dir_l.addWidget(eyebrow("leituras"))
        self.dir_l.addWidget(self.leituras)
        self.dir_l.addWidget(hline())
        self.dir_l.addWidget(eyebrow("modelo e hipóteses (N1)"))
        self.dir_l.addWidget(label(
            "Brinkman–Hele-Shaw promediado na profundidade: μ∇²u − (12μ/h²)u = ∇p, ∇·(hu) = q. "
            "Validado contra a série exata: resistência −0,7 % (w/h = 8) a −8 % (w/h = 1) pelo modelo, ~2 % pela malha. "
            "Re ≪ 1: campo = Σ Qᵢ uᵢ (linearidade de Stokes). Corante: TVD van Leer + difusão molecular. "
            "Não representa o escoamento helicoidal dos sulcos (3-D), a dispersão de Taylor na profundidade nem a interface "
            "de gotas (as gotas são o modelo de Garstecki levado pelo campo). Quando o Péclet de célula ≫ 1, a largura da "
            "interface é a da malha, não √(Dt).", "hint", wrap=True))
        self.dir_l.addStretch(1)

        self.timer = QTimer(self); self.timer.setInterval(33); self.timer.timeout.connect(self._quadro)
        self.rodando = True
        doc.analisado.connect(self._analisado)
        doc.mudou.connect(self._mudou)

    # ── ciclo de vida ─────────────────────────────────────────────────
    def mostrar(self):
        self._montar_bombas()
        if self._assinatura != A.assinatura_geometria(self.doc.chip):
            self.calcular()
        elif self.rodando:
            self.timer.start()

    def ocultar(self):
        self.timer.stop()

    def _mudou(self):
        if self._assinatura is not None and self._assinatura != A.assinatura_geometria(self.doc.chip):
            # campo antigo não vale mais: para a animação e, se a tela estiver aberta, recalcula
            self.timer.stop()
            self.sol = None; self.campo = None
            if self.isVisible():
                self._montar_bombas()
                QTimer.singleShot(300, self.calcular)

    def encerrar(self):
        self.timer.stop()
        if self._thread is not None:
            self._thread.quit(); self._thread.wait(30000)

    def calcular(self):
        if self._thread is not None:
            QTimer.singleShot(500, self.calcular)   # já há um cálculo: tenta de novo quando terminar
            return
        if self._assinatura == A.assinatura_geometria(self.doc.chip) and self.sol is not None:
            return
        self.timer.stop()
        self.b_calc.setEnabled(False)
        self.prog.setValue(5)
        chip = self.doc.chip
        self._assinatura = A.assinatura_geometria(chip)
        self._thread = QThread(self)
        self._trab = _Trabalho(chip, self.n_larg.value(), chip.liquido().mu(chip.temperatura).valor)
        self._trab.moveToThread(self._thread)
        self._thread.started.connect(self._trab.rodar)
        self._trab.progresso.connect(self._progresso)   # método (não lambda): o Qt entrega na thread da interface
        self._trab.pronto.connect(self._pronto)
        self._trab.erro.connect(self._erro)
        self._thread.start()

    def _progresso(self, v):
        self.prog.setValue(int(v * 100))

    def _fim_thread(self):
        self._thread.quit(); self._thread.wait(); self._thread = None
        self.b_calc.setEnabled(True)

    def _erro(self, msg):
        self._fim_thread()
        self.info_malha.setText("Não foi possível calcular: " + msg)

    def _pronto(self, malha, sol):
        self._fim_thread()
        if self._assinatura != A.assinatura_geometria(self.doc.chip):
            QTimer.singleShot(0, self.calcular)      # a geometria mudou durante o cálculo
            return
        self.malha, self.sol = malha, sol
        n_cor = max(1, len(sol.entradas))
        self.corantes = T.Corantes(malha, n_cor, self.doc.chip.D_especie)
        self.part = T.Particulas(malha, n_max=900)
        self.vista._zoom_usuario = False
        self.info_malha.setText(f"dx = {malha.dx:.3g} µm · {malha.n_fluido:,} células de fluido · {sol.n_incognitas:,} incógnitas · "
                                f"campo em {sol.tempo_s:.1f} s · transporte em {self.corantes.dispositivo}".replace(",", ".") +
                                ("<br>" + "<br>".join(malha.avisos) if malha.avisos else ""))
        self._aplicar_vazoes()
        self._render()
        self.vista.enquadrar()
        if self.rodando:
            self.timer.start()

    # ── bombas ────────────────────────────────────────────────────────
    def _montar_bombas(self):
        while self.bombas_box.count():
            it = self.bombas_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        chip = self.doc.chip
        entradas = [i for i in chip.instancias if i.tipo == "porta" and int(i.p()["condicao"]) in (0, 1)]
        if not entradas:
            self.bombas_box.addWidget(label("Nenhuma entrada com pressão ou vazão imposta.", "dim", wrap=True))
        for n, inst in enumerate(entradas):
            p = inst.p()
            vazao = int(p["condicao"]) == 1
            box = QWidget(); theme.mark(box, surface="raised")
            bl = QVBoxLayout(box); bl.setContentsMargins(0, 4, 0, 4); bl.setSpacing(3)
            bl.addWidget(label(f"{inst.rotulo or inst.id} · {'seringa' if vazao else 'pressão'}", "", wrap=True))
            h = QHBoxLayout()
            sl = QSlider(Qt.Orientation.Horizontal); sl.setRange(0, 1000)
            vmin, vmax = (0.01, 100.0) if vazao else (0.1, 500.0)
            sp = QDoubleSpinBox(); sp.setRange(vmin, vmax); sp.setDecimals(3 if vazao else 2)
            sp.setSuffix(" µL/min" if vazao else " kPa"); sp.setValue(max(vmin, p["valor"])); sp.setKeyboardTracking(False)
            sp.setFont(theme.font("mono", "small"))
            lg = lambda v: int(1000 * (math.log10(v) - math.log10(vmin)) / (math.log10(vmax) - math.log10(vmin)))
            sl.setValue(lg(sp.value()))
            sl.valueChanged.connect(lambda t, s=sp, a=vmin, b=vmax: s.setValue(10 ** (math.log10(a) + t / 1000 * (math.log10(b) - math.log10(a)))))
            sp.valueChanged.connect(lambda v, iid=inst.id: self._bomba(iid, v))
            sp.valueChanged.connect(lambda v, s=sl, f_=lg: (s.blockSignals(True), s.setValue(f_(v)), s.blockSignals(False)))
            h.addWidget(sl, 1); h.addWidget(sp)
            bl.addLayout(h)
            cb = QComboBox()
            for chave, rot in CORANTES:
                cb.addItem(rot, chave)
            padrao = self._cor_porta.get(inst.id, CORANTES[1 + n % (len(CORANTES) - 1)][0])
            self._cor_porta[inst.id] = padrao
            cb.setCurrentIndex(max(0, cb.findData(padrao)))
            cb.currentIndexChanged.connect(lambda i, iid=inst.id, c=cb: self._cor(iid, c.itemData(i)))
            bl.addWidget(cb)
            self.bombas_box.addWidget(box)

    def _bomba(self, iid, v):
        self._bomba_pendente = (iid, v)
        if not hasattr(self, "_t_bomba"):
            self._t_bomba = QTimer(self, singleShot=True, interval=60)
            self._t_bomba.timeout.connect(self._aplicar_bomba)
        self._t_bomba.start()

    def _aplicar_bomba(self):
        iid, v = self._bomba_pendente
        self.doc.editar(lambda c: c.inst(iid).params.update(valor=float(v)))

    def _cor(self, iid, chave):
        self._cor_porta[iid] = chave
        self._aplicar_vazoes(reiniciar=False)

    def _analisado(self, R):
        if self.sol is not None and self._assinatura == A.assinatura_geometria(self.doc.chip):
            self._aplicar_vazoes(reiniciar=False)

    def _aplicar_vazoes(self, reiniciar=True):
        if self.sol is None:
            return
        R = self.doc.relatorio
        Q = A.vazoes_entrada(self.doc.chip, R)
        self.Q = {k: Q.get(k, 0.0) for k in self.sol.entradas}
        self.campo = self.sol.combinar(self.Q)
        m = self.malha
        fontes, ent_p = [], []
        self.cores = []
        for k, iid in enumerate(self.sol.entradas):
            cin = [0.0] * self.corantes.n
            cin[k] = 1.0
            fontes.append((m.portas[iid]["mascara"], self.Q[iid], cin))
            chave = self._cor_porta.get(iid, "")
            self.cores.append(_rgb(chave) if chave else None)
            ent_p.append((m.portas[iid]["mascara"], self.Q[iid], k))
        self.corantes.definir_campo(self.campo, fontes)
        self.part.definir(self.campo, ent_p)
        cor_part = theme.qcolor("ink"); cor_part.setAlphaF(0.35)
        self.vista.cores_part = [cor_part] * len(self.sol.entradas)
        # gotas: fase dispersa vira tampões a jusante da junção
        self.gotas = []
        self.corantes.sumidouros = None
        if self.cb_gotas.isChecked():
            gs = A.gotas_juncao_t(self.doc.chip, R)
            sumi = [None] * self.corantes.n
            for g in gs:
                gt = T.Gotas(m); gt.definir(self.campo, g["origem"], g["L"], g["w"], g["f"])
                disp = [k for k, iid in enumerate(self.sol.entradas) if m.portas[iid]["fase"] == 1]
                cor = self.cores[disp[0]] if disp and self.cores[disp[0]] else _rgb("corante-1")
                self.gotas.append((gt, QColor(*cor), g))
                # o corante da fase dispersa some na junção (ela vira gota, não se mistura)
                yy, xx = np.mgrid[0:m.ny, 0:m.nx]
                cx, cy = (g["origem"][0] - m.x0) / m.dx, (g["origem"][1] - m.y0) / m.dx
                disco = ((xx - cx) ** 2 + (yy - cy) ** 2) <= (g["w"] / m.dx) ** 2
                for k in disp:
                    sumi[k] = self.corantes.xp.asarray(disco & m.fluido)
            if gs:
                self.corantes.sumidouros = sumi
        if reiniciar:
            self.corantes.reiniciar()
        self._leituras()

    # ── tempo ─────────────────────────────────────────────────────────
    def _passos_quadro(self):
        return max(1, int(10 ** (self.ritmo.value() / 100 * 3.3)))

    def _quadro(self):
        if self.corantes is None or self.corantes.campo is None:
            return
        n = self._passos_quadro()
        self.corantes.passo(n)
        dt_tot = n * self.corantes.dt
        if self.cb_part.isChecked():
            for _ in range(min(n, 20)):
                self.part.passo(dt_tot / min(n, 20))
        for gt, _, _ in self.gotas:
            for _ in range(min(n, 20)):
                gt.passo(dt_tot / min(n, 20))
        self._render()
        if int(self.corantes.t / max(dt_tot, 1e-9)) % 10 == 0:
            self._leituras()

    def _play(self):
        self.rodando = not self.rodando
        self.b_play.setText("Pausar" if self.rodando else "Continuar")
        (self.timer.start if self.rodando else self.timer.stop)()

    def _reiniciar(self):
        if self.corantes:
            self.corantes.reiniciar()
            self.part.x = self.part.y = np.zeros(0); self.part.cor = np.zeros(0, int)
            for gt, _, _ in self.gotas:
                gt.x = gt.y = np.zeros(0)
            self._render(); self._leituras()

    def _regime(self):
        if self.corantes is None or not self.Q:
            return
        m = self.malha
        V = float((m.fluido * m.h).sum()) * m.dx ** 2 * 1e-18
        tres = V / max(sum(q for q in self.Q.values() if q > 0), 1e-30)
        n = int(min(2 * tres / self.corantes.dt, 400_000))
        self.corantes.passo(n)
        self._render(); self._leituras()

    # ── desenho ───────────────────────────────────────────────────────
    def _render(self):
        if self.malha is None or self.corantes is None:
            return
        m = self.malha
        modo = self.modo.value()
        sub = _rgb("bg-3")
        if modo == "corantes":
            xp = self.corantes.xp
            img = T.compor_rgb_xp(xp, self.corantes.F, self.corantes.c, self.cores, _rgb("fluido-limpo"), sub)
            img = xp.asnumpy(img) if xp is not np else img
        else:
            if self.campo is None:
                return
            if modo == "velocidade":
                uc, vc = self.campo.centro()
                val = np.hypot(uc, vc)
            else:
                val = self.campo.p - self.campo.p[m.fluido].min() if m.fluido.any() else self.campo.p
            img = T.mapa_escalar(m, val, _rgb("fluido-limpo"), _rgb("materia"), sub)
        self.vista.mostrar(np.ascontiguousarray(img), m)
        self.vista.particulas = (self.part.x, self.part.y, self.part.cor) if (self.cb_part.isChecked() and self.part) else None
        gd = []
        if self.cb_gotas.isChecked():
            for gt, cor, g in self.gotas:
                angs = gt.direcoes()
                for x, y, a in zip(gt.x, gt.y, angs):
                    gd.append((x, y, a, g["L"], g["w"], cor))
        self.vista.gotas = gd
        t = self.corantes.t
        self.lbl_t.setText(f"t = {t:.2f} s  ·  Δt = {self.corantes.dt*1e3:.3g} ms  ·  {self._passos_quadro()} passos/quadro")

    def _leituras(self):
        if self.malha is None or self.campo is None:
            return
        m = self.malha
        co = self.corantes
        uc, vc = self.campo.centro()
        U = np.hypot(uc, vc)
        rho = self.doc.chip.liquido().densidade.valor
        mu = self.doc.chip.liquido().mu(self.doc.chip.temperatura).valor
        Re = rho * U.max() * m.w_min * 1e-6 / mu
        linhas = [f"<b>tempo físico</b> {co.t:.2f} s",
                  f"<b>velocidade máx.</b> {U.max()*1e3:.3g} mm/s · Re ≈ {Re:.2g}",
                  f"<b>Péclet de célula</b> {co.peclet_celula():.3g}" + (" — interface limitada pela malha" if co.peclet_celula() > 2 else ""),
                  f"<b>Δp máx.</b> {(self.campo.p[m.fluido].max() - self.campo.p[m.fluido].min())/1e3:.3g} kPa"]
        nomes = {iid: (m.portas[iid]["rotulo"]) for iid in self.sol.entradas}
        for iid in self.sol.entradas:
            linhas.append(f"<b>entrada {nomes[iid]}</b> {self.Q[iid]*6e10:.4g} µL/min")
        linhas.append("<br><b>saídas</b>")
        for sid in self.sol.saidas:
            q = -E.vazao_por_porta(self.campo, m, sid)
            partes = []
            for k, iid in enumerate(self.sol.entradas):
                if self.cores[k] is None:
                    continue
                Mi, c = co.indice_mistura(m.portas[sid]["mascara"], k)
                if not math.isnan(c):
                    partes.append(f"{nomes[iid]} {c*100:.0f} %")
            Mi0, _ = co.indice_mistura(m.portas[sid]["mascara"], 0)
            mix = f" · mistura {Mi0:.2f}" if not math.isnan(Mi0) else ""
            linhas.append(f"{m.portas[sid]['rotulo']}: {q*6e10:.4g} µL/min · " + (", ".join(partes) or "—") + mix)
        for gt, _, g in self.gotas:
            linhas.append(f"<br><b>gotas em {g['inst']}</b> L = {g['L']:.0f} µm · f = {g['f']:.3g} Hz · Ca = {g['Ca']:.2g}" +
                          ("" if g["valido"] else " — fora do espremimento: tamanho só no N2"))
        self.leituras.setText("<br>".join(linhas))

    def _sonda(self, x, y):
        m = self.malha
        if m is None or self.campo is None:
            return
        j, i = m.indice(x, y)
        if not (0 <= j < m.ny and 0 <= i < m.nx) or not m.fluido[j, i]:
            self.lbl_sonda.setText(f"x {x/1000:.3f} mm  y {y/1000:.3f} mm")
            return
        uc, vc = self.campo.centro()
        cs = self.corantes.concentracoes()[:, j, i]
        txt = "  ".join(f"c{k+1} {c:.2f}" for k, c in enumerate(cs) if self.cores[k] is not None)
        self.lbl_sonda.setText(f"x {x/1000:.3f} mm  y {y/1000:.3f} mm  |u| {np.hypot(uc[j,i], vc[j,i])*1e3:.3g} mm/s  "
                               f"p {self.campo.p[j,i]/1e3:.3g} kPa  h {m.h[j,i]:.3g} µm  {txt}")
