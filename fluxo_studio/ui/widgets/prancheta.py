"""Prancheta do chip: desenho em µm (y para cima), grade com encaixe, cotas,
portas, conexões e marcadores do DRC.

Interação:
* clique seleciona; arrastar move (encaixa na grade); R gira 90°, M espelha,
  Delete apaga; Esc cancela;
* modo de ligação: clique numa porta e depois em outra — cria um canal;
* roda do mouse dá zoom sob o cursor; botão do meio (ou espaço + arrastar) desloca.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsScene,
                               QGraphicsSimpleTextItem, QGraphicsView)

from .. import theme
from ...geometria.base import poligonos

Z_SUB, Z_CTRL, Z_FLUIDO, Z_SULCO, Z_FURO, Z_SEL, Z_PORTA, Z_COTA, Z_DRC = range(9)


def caminho(geom) -> QPainterPath:
    p = QPainterPath()
    p.setFillRule(Qt.FillRule.OddEvenFill)
    for poly in poligonos(geom):
        for anel in [poly.exterior, *poly.interiors]:
            p.addPolygon(QPolygonF([QPointF(x, y) for x, y in anel.coords]))
            p.closeSubpath()
    return p


class Prancheta(QGraphicsView):
    selecionou = Signal(str)
    moveu = Signal(str, float, float)           # id, x, y (µm)
    ligar = Signal(str, str, str, str)           # inst_a, porta_a, inst_b, porta_b
    colocar = Signal(str, float, float)          # tipo, x, y
    tecla = Signal(str)                          # girar | espelhar | apagar
    cursor_um = Signal(float, float)

    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.cena = QGraphicsScene(self)
        self.setScene(self.cena)
        self.setRenderHints(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.mostrar_cotas = True
        self.modo = "selecionar"         # selecionar | ligar | colocar
        self.tipo_colocar = ""
        self._itens: dict[str, QGraphicsPathItem] = {}
        self._portas: list[tuple[QGraphicsEllipseItem, str, str]] = []
        self._arraste = None
        self._pan = None
        self._origem_lig = None
        self._enquadrado = False
        self.scale(1, -1)

    # ── desenho ───────────────────────────────────────────────────────
    def redesenhar(self):
        chip = self.doc.chip
        self.cena.clear()
        self._itens.clear(); self._portas.clear()
        c = theme.qcolor
        lw = 0  # cosmético
        sub = QGraphicsPathItem(caminho(chip.contorno()))
        sub.setBrush(QBrush(c("substrato")))
        pen = QPen(c("ink-dim")); pen.setCosmetic(True); pen.setWidthF(1.2)
        sub.setPen(pen); sub.setZValue(Z_SUB)
        self.cena.addItem(sub)
        margem = max(chip.largura, chip.altura) * 0.15
        self.cena.setSceneRect(QRectF(-margem, -margem, chip.largura + 2 * margem, chip.altura + 2 * margem))
        geos = chip.geometrias()
        sem = QPen(Qt.PenStyle.NoPen)
        for inst in chip.instancias:
            g = geos[inst.id]
            grupo = QGraphicsPathItem()
            grupo.setData(0, inst.id)
            grupo.setZValue(Z_FLUIDO)
            for camada, cor, z in (("controle", "materia-3", Z_CTRL), ("fluido", "materia", Z_FLUIDO),
                                   ("sulcos", "materia-2", Z_SULCO), ("furos", "bg", Z_FURO)):
                gs = g.uniao(camada)
                if gs.is_empty:
                    continue
                it = QGraphicsPathItem(caminho(gs), grupo)
                col = c(cor)
                if camada == "controle":
                    col.setAlphaF(0.35)
                it.setBrush(QBrush(col)); it.setPen(sem); it.setZValue(z)
                if camada == "furos":
                    pf = QPen(c("accent")); pf.setCosmetic(True); pf.setWidthF(1.5)
                    it.setPen(pf)
            # contorno de seleção
            tudo = g.uniao("fluido").union(g.uniao("controle")).union(g.uniao("furos"))
            sel = QGraphicsPathItem(caminho(tudo.buffer(max(chip.largura, chip.altura) / 800)), grupo)
            ps = QPen(c("accent") if inst.id == self.doc.selecionado else Qt.GlobalColor.transparent)
            ps.setCosmetic(True); ps.setWidthF(1.6); ps.setStyle(Qt.PenStyle.DashLine)
            sel.setPen(ps); sel.setBrush(Qt.BrushStyle.NoBrush); sel.setZValue(Z_SEL)
            self.cena.addItem(grupo)
            self._itens[inst.id] = grupo
            for n, pt in g.portas.items():
                r = max(pt.w * 0.35, max(chip.largura, chip.altura) / 400)
                e = QGraphicsEllipseItem(pt.x - r, pt.y - r, 2 * r, 2 * r)
                pe = QPen(c("accent")); pe.setCosmetic(True); pe.setWidthF(1.2)
                e.setPen(pe); e.setBrush(QBrush(c("bg"))); e.setZValue(Z_PORTA)
                e.setToolTip(f"{inst.id}.{n}")
                e.setVisible(self.modo == "ligar" or inst.id == self.doc.selecionado)
                self.cena.addItem(e)
                self._portas.append((e, inst.id, n))
            if inst.rotulo:
                t = QGraphicsSimpleTextItem(inst.rotulo)
                t.setFont(theme.font("mono", "tiny", spacing="wide"))
                t.setBrush(QBrush(c("ink-dim")))
                t.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                b = tudo.bounds if not tudo.is_empty else (inst.x, inst.y, inst.x, inst.y)
                t.setPos(b[0], b[1]); t.setZValue(Z_COTA)
                self.cena.addItem(t)
        for con in chip.conexoes:
            try:
                poly, _ = chip.geometria_conexao(con, geos)
            except (KeyError, StopIteration):
                continue
            it = QGraphicsPathItem(caminho(poly))
            it.setBrush(QBrush(c("materia"))); it.setPen(sem); it.setZValue(Z_FLUIDO)
            it.setData(0, con.id)
            if con.id == self.doc.selecionado:
                ps = QPen(c("accent")); ps.setCosmetic(True); ps.setWidthF(1.6); ps.setStyle(Qt.PenStyle.DashLine)
                it.setPen(ps)
            self.cena.addItem(it)
            self._itens[con.id] = it
        if self.mostrar_cotas:
            self._cotas(chip)
        self._marcadores()
        if not self._enquadrado:
            self.enquadrar()
            self._enquadrado = True

    def _cotas(self, chip):
        c = theme.qcolor("ink-faint")
        pen = QPen(c); pen.setCosmetic(True); pen.setWidthF(0.8)
        fonte = theme.font("mono", "micro", spacing="wide")
        for inst in chip.instancias:
            g = inst.geometria()
            for ct in g.cotas:
                (x1, y1), (x2, y2) = ct.p1, ct.p2
                if ct.tipo == "linear":
                    dx, dy = x2 - x1, y2 - y1
                    L = math.hypot(dx, dy) or 1
                    nx, ny = -dy / L * ct.deslocamento, dx / L * ct.deslocamento
                    a, b = QPointF(x1 + nx, y1 + ny), QPointF(x2 + nx, y2 + ny)
                    p = QPainterPath(a); p.lineTo(b)
                    p.moveTo(x1, y1); p.lineTo(a); p.moveTo(x2, y2); p.lineTo(b)
                    pos = (a + b) / 2
                    txt = f"{ct.rotulo} {ct.valor:g}".strip()
                else:
                    p = QPainterPath(QPointF(x1, y1)); p.lineTo(x2, y2)
                    pos = QPointF(x2, y2)
                    sim = {"raio": "R", "diametro": "Ø", "angulo": "∠", "nota": ""}[ct.tipo]
                    txt = f"{sim}{ct.valor:g}{'°' if ct.tipo == 'angulo' else ''} {ct.rotulo}".strip()
                it = QGraphicsPathItem(p); it.setPen(pen); it.setZValue(Z_COTA)
                self.cena.addItem(it)
                t = QGraphicsSimpleTextItem(txt)
                t.setFont(fonte); t.setBrush(QBrush(c))
                t.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                t.setPos(pos); t.setZValue(Z_COTA)
                self.cena.addItem(t)

    def _marcadores(self):
        R = self.doc.relatorio
        if not R:
            return
        chip = self.doc.chip
        r = max(chip.largura, chip.altura) / 60
        for v in R.violacoes:
            if v.onde is None or v.status not in ("erro", "atencao"):
                continue
            x, y = v.onde
            e = QGraphicsEllipseItem(x - r, y - r, 2 * r, 2 * r)
            cor = theme.qcolor("accent" if v.status == "erro" else "amber")
            pen = QPen(cor); pen.setCosmetic(True); pen.setWidthF(2)
            e.setPen(pen); e.setBrush(Qt.BrushStyle.NoBrush); e.setZValue(Z_DRC)
            e.setToolTip(f"{v.regra}: {v.texto}")
            self.cena.addItem(e)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if not getattr(self, "_zoom_usuario", False):
            self.enquadrar()

    def enquadrar(self):
        chip = self.doc.chip
        m = max(chip.largura, chip.altura) * 0.06
        self.fitInView(QRectF(-m, -m, chip.largura + 2 * m, chip.altura + 2 * m), Qt.AspectRatioMode.KeepAspectRatio)

    def drawBackground(self, p: QPainter, rect: QRectF):
        p.fillRect(rect, theme.qcolor("bg-2"))
        g = self.doc.chip.grade
        escala = self.transform().m11()
        if g <= 0 or g * escala < 6:
            g = g * max(1, math.ceil(6 / max(g * escala, 1e-9))) if g > 0 else 0
        if g <= 0:
            return
        cor = theme.qcolor("line-strong")
        pen = QPen(cor); pen.setCosmetic(True); pen.setWidthF(1.0)
        p.setPen(pen)
        x0 = math.floor(rect.left() / g) * g
        y0 = math.floor(rect.top() / g) * g
        pts = []
        x = x0
        while x < rect.right():
            y = y0
            while y < rect.bottom():
                pts.append(QPointF(x, y))
                y += g
            x += g
            if len(pts) > 40000:
                break
        p.drawPoints(pts)

    # ── interação ─────────────────────────────────────────────────────
    def _snap(self, x, y):
        g = self.doc.chip.grade
        if g > 0:
            return round(x / g) * g, round(y / g) * g
        return x, y

    def _porta_em(self, pos):
        for it in self.items(pos):
            for e, iid, n in self._portas:
                if it is e:
                    return iid, n
        # tolerância: porta mais próxima em 12 px
        sp = self.mapToScene(pos)
        tol = 12 / self.transform().m11()
        melhor = None
        for e, iid, n in self._portas:
            c = e.rect().center()
            d = math.hypot(c.x() - sp.x(), c.y() - sp.y())
            if d < tol and (melhor is None or d < melhor[0]):
                melhor = (d, iid, n)
        return (melhor[1], melhor[2]) if melhor else None

    def _id_em(self, pos):
        for it in self.items(pos):
            while it is not None:
                v = it.data(0)
                if v:
                    return v
                it = it.parentItem()
        return ""

    def definir_modo(self, modo, tipo=""):
        self.modo, self.tipo_colocar = modo, tipo
        self._origem_lig = None
        self.setCursor(Qt.CursorShape.CrossCursor if modo in ("ligar", "colocar") else Qt.CursorShape.ArrowCursor)
        for e, _, _ in self._portas:
            e.setVisible(modo == "ligar")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.MiddleButton:
            self._pan = ev.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if ev.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(ev)
        pos = ev.position().toPoint()
        sp = self.mapToScene(pos)
        if self.modo == "colocar":
            x, y = self._snap(sp.x(), sp.y())
            self.colocar.emit(self.tipo_colocar, x, y)
            return
        if self.modo == "ligar":
            alvo = self._porta_em(pos)
            if alvo is None:
                return
            if self._origem_lig is None:
                self._origem_lig = alvo
                for e, iid, n in self._portas:
                    if (iid, n) == alvo:
                        e.setBrush(QBrush(theme.qcolor("accent")))
            else:
                if alvo != self._origem_lig:
                    self.ligar.emit(*self._origem_lig, *alvo)
                self._origem_lig = None
            return
        iid = self._id_em(pos)
        self.selecionou.emit(iid)
        if iid and iid in self._itens and any(i.id == iid for i in self.doc.chip.instancias):
            inst = self.doc.chip.inst(iid)
            self._arraste = (iid, sp, inst.x, inst.y, self._itens[iid])

    def mouseMoveEvent(self, ev):
        sp = self.mapToScene(ev.position().toPoint())
        self.cursor_um.emit(sp.x(), sp.y())
        if self._pan is not None:
            d = ev.position() - self._pan
            self._pan = ev.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        if self._arraste:
            iid, p0, x0, y0, item = self._arraste
            x, y = self._snap(x0 + sp.x() - p0.x(), y0 + sp.y() - p0.y())
            item.setPos(x - x0, y - y0)

    def mouseReleaseEvent(self, ev):
        if self._pan is not None:
            self._pan = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        if self._arraste:
            iid, p0, x0, y0, item = self._arraste
            self._arraste = None
            d = item.pos()
            if abs(d.x()) > 1e-6 or abs(d.y()) > 1e-6:
                self.moveu.emit(iid, x0 + d.x(), y0 + d.y())

    def wheelEvent(self, ev):
        f = 1.15 if ev.angleDelta().y() > 0 else 1 / 1.15
        self._zoom_usuario = True
        self.scale(f, f)
        self.viewport().update()

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key.Key_Escape:
            self.definir_modo("selecionar")
            self.tecla.emit("cancelar")
        elif k == Qt.Key.Key_R:
            self.tecla.emit("girar")
        elif k == Qt.Key.Key_M:
            self.tecla.emit("espelhar")
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.tecla.emit("apagar")
        elif k == Qt.Key.Key_F:
            self.enquadrar()
        else:
            super().keyPressEvent(ev)
