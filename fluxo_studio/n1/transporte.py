"""Transporte de corantes, partículas traçadoras e gotas sobre o campo N1.

Corante (volumes finitos, conservativo, promediado na profundidade):

    ∂(h c)/∂t + ∇·(h u c) = ∇·(h D ∇c) + q c_ent − s c

* advecção explícita de 2ª ordem TVD com limitador de van Leer (não cria
  oscilação nem borra a interface como o upwind de 1ª ordem), Heun (RK2);
* difusão molecular explícita, com subpassos quando D Δt/dx² > 0,2;
* roda em NumPy ou na GPU (CuPy) com o mesmo código;
* fontes nas entradas (concentração c_ent do corante da porta) e sumidouro
  nas saídas (o que sai leva a concentração local).

Passo de tempo pela condição CFL da advecção: Δt = CFL·dx / |u|máx.

Limitações declaradas: a dispersão de Taylor na profundidade e o escoamento
helicoidal 3-D (sulcos de espinha de peixe) não existem num modelo 2-D
promediado; a difusão numérica do esquema domina quando o Péclet de célula
U·dx/D ≫ 1 — a interface fica com ~2 células de largura, não com √(Dt).

Partículas: integração RK2 da velocidade interpolada bilinearmente.
Gotas: visualização do modelo N0 (Garstecki): tampões de comprimento L
gerados à frequência f e levados pela velocidade local — não é simulação de
interface (isso é o nível N2, VOF).
"""
from __future__ import annotations

import numpy as np

from .escoamento import Campo
from .malha import Malha


def backend(preferir_gpu=True):
    """Devolve (xp, nome): CuPy na GPU se disponível, senão NumPy."""
    if preferir_gpu:
        try:
            import cupy as cp
            cp.cuda.runtime.getDeviceCount()
            return cp, "GPU (CuPy)"
        except Exception:
            pass
    return np, "CPU (NumPy)"


class Corantes:
    """Campo de concentração de n corantes. Todo o laço de tempo roda em ``xp`` (NumPy ou CuPy)."""

    def __init__(self, malha: Malha, n_corantes: int, D: float, gpu: bool = True):
        self.m = malha
        self.n = n_corantes
        self.D = D
        self.xp, self.dispositivo = backend(gpu)
        xp = self.xp
        self.F = xp.asarray(malha.fluido)
        self.Fn = malha.fluido
        self.gpu = None
        if xp is not np:
            from .gpu import TransporteGPU
            self.gpu = TransporteGPU(malha.fluido, malha.h * 1e-6, malha.dx * 1e-6, D)
            self.c = xp.zeros((n_corantes,) + malha.fluido.shape, dtype=xp.float32)
        else:
            self.c = xp.zeros((n_corantes,) + malha.fluido.shape)
        self.t = 0.0
        self.dx = malha.dx * 1e-6
        self.h = xp.asarray(np.where(malha.fluido, malha.h * 1e-6, 1.0))
        self.fontes = []
        self.campo: Campo | None = None
        self.umax = 0.0
        self.sumidouros = None
        # vizinhança (para TVD e difusão): sólido ⇒ espelha a própria célula
        F = malha.fluido
        Fp = np.pad(F, 2)
        self._viz = {}
        for nome, (dj, di) in {"E": (0, 1), "W": (0, -1), "N": (1, 0), "S": (-1, 0),
                               "EE": (0, 2), "WW": (0, -2), "NN": (2, 0), "SS": (-2, 0)}.items():
            self._viz[nome] = xp.asarray(Fp[2 + dj:2 + dj + F.shape[0], 2 + di:2 + di + F.shape[1]] & F)

    def definir_campo(self, campo: Campo, fontes):
        xp = self.xp
        self.campo = campo
        dx = self.dx
        F = self.Fn
        h = np.where(F, self.m.h * 1e-6, 1.0)
        Fu = np.zeros_like(campo.u); Fu[:, 1:-1] = 0.5 * (h[:, :-1] + h[:, 1:]) * campo.u[:, 1:-1] * (F[:, :-1] & F[:, 1:])
        Fv = np.zeros_like(campo.v); Fv[1:-1, :] = 0.5 * (h[:-1, :] + h[1:, :]) * campo.v[1:-1, :] * (F[:-1, :] & F[1:, :])
        q = np.zeros(F.shape)
        self.fontes = []
        for mk, Q, cin in fontes:
            area = mk.sum() * dx * dx
            if area > 0 and Q > 0:
                q[mk] += Q / area
                self.fontes.append((xp.asarray(mk), Q / area, np.asarray(cin, float)))
        div = ((Fu[:, 1:] - Fu[:, :-1]) + (Fv[1:, :] - Fv[:-1, :])) / dx
        self.s = xp.asarray(np.maximum(q - div, 0.0) * F)
        self.Fu, self.Fv = xp.asarray(Fu), xp.asarray(Fv)
        # fonte por corante já somada (q·c_ent)
        self.fonte_k = xp.zeros_like(self.c)
        for mk, qq, cin in self.fontes:
            for k in range(self.n):
                self.fonte_k[k] += mk * (qq * cin[k])
        umax = float(max(np.abs(campo.u).max(), np.abs(campo.v).max(), 1e-12))
        self.umax = umax
        self.dt = 0.4 * dx / umax
        nd = self.D * self.dt / dx ** 2
        self.sub_dif = max(1, int(np.ceil(nd / 0.2)))   # difusão explícita estável: D Δt/dx² ≤ 0,25
        if self.gpu is not None:
            fk = np.zeros((self.n,) + F.shape)
            for mk, qq, cin in self.fontes:
                mkn = xp.asnumpy(mk)
                for k in range(self.n):
                    fk[k] += mkn * (qq * cin[k])
            self.gpu.definir(Fu[:, 1:], Fv[1:, :], np.maximum(q - div, 0.0) * F, fk)

    def _faces(self, c):
        """c nas faces leste (E) e norte (N) de cada célula, TVD van Leer conforme o sentido do fluxo."""
        xp = self.xp
        v = self._viz

        def sh(a, dj, di):
            return xp.roll(a, (-dj, -di), axis=(0, 1))
        cE = xp.where(v["E"], sh(c, 0, 1), c)
        cW = xp.where(v["W"], sh(c, 0, -1), c)
        cEE = xp.where(v["EE"] & v["E"], sh(c, 0, 2), cE)
        cN = xp.where(v["N"], sh(c, 1, 0), c)
        cS = xp.where(v["S"], sh(c, -1, 0), c)
        cNN = xp.where(v["NN"] & v["N"], sh(c, 2, 0), cN)

        def lim(r):
            return (r + xp.abs(r)) / (1.0 + xp.abs(r))

        def face(c0, c1, cm, cp_):
            d = c1 - c0
            seg = xp.abs(d) > 1e-14
            dd = xp.where(seg, d, 1.0)
            pos = c0 + 0.5 * lim(xp.where(seg, (c0 - cm) / dd, 0.0)) * d
            neg = c1 - 0.5 * lim(xp.where(seg, (cp_ - c1) / dd, 0.0)) * d
            return pos, neg
        eP, eN = face(c, cE, cW, cEE)
        nP, nN = face(c, cN, cS, cNN)
        return eP, eN, nP, nN

    def _rhs(self, c, k):
        xp = self.xp
        eP, eN, nP, nN = self._faces(c)
        FuE = self.Fu[:, 1:]; FvN = self.Fv[1:, :]
        fe = xp.where(FuE > 0, eP, eN) * FuE                 # fluxo pela face leste da célula
        fn = xp.where(FvN > 0, nP, nN) * FvN
        fw = xp.roll(fe, 1, axis=1); fw[:, 0] = 0.0          # face oeste = face leste da vizinha
        fs = xp.roll(fn, 1, axis=0); fs[0, :] = 0.0
        return -((fe - fw) + (fn - fs)) / self.dx - self.s * c + self.fonte_k[k]

    def _difundir(self, c, dt):
        xp = self.xp
        v = self._viz
        h = self.h
        coef = self.D * dt / self.dx ** 2
        lap = xp.zeros_like(c)
        for nome, (dj, di) in (("E", (0, 1)), ("W", (0, -1)), ("N", (1, 0)), ("S", (-1, 0))):
            cv = xp.roll(c, (-dj, -di), axis=(0, 1)); hv = xp.roll(h, (-dj, -di), axis=(0, 1))
            lap += xp.where(v[nome], 0.5 * (h + hv) * (cv - c), 0.0)
        return c + coef * lap / h

    def passo(self, n=1):
        if self.campo is None or self.umax <= 1e-12:
            return
        xp = self.xp
        dt = self.dt
        F = self.F
        if self.gpu is not None:
            for _ in range(n):
                for k in range(self.n):
                    self.gpu.passo(self.c[k], k, dt, self.sub_dif)
                    if self.sumidouros is not None and self.sumidouros[k] is not None:
                        self.c[k][self.sumidouros[k]] = 0.0
                self.t += dt
            return
        for _ in range(n):
            for k in range(self.n):
                c = self.c[k]
                hc = self.h * c
                k1 = self._rhs(c, k)
                c1 = xp.where(F, (hc + dt * k1) / self.h, 0.0)
                k2 = self._rhs(c1, k)
                cn = xp.where(F, (hc + 0.5 * dt * (k1 + k2)) / self.h, 0.0)
                for _s in range(self.sub_dif):
                    cn = self._difundir(cn, dt / self.sub_dif)
                cn = xp.clip(cn, 0.0, 1.0) * F
                if self.sumidouros is not None and self.sumidouros[k] is not None:
                    cn = xp.where(self.sumidouros[k], 0.0, cn)
                self.c[k] = cn
            self.t += dt

    def concentracoes(self) -> np.ndarray:
        return self.xp.asnumpy(self.c) if self.xp is not np else self.c

    def reiniciar(self):
        self.c[:] = 0.0
        self.t = 0.0

    def peclet_celula(self):
        return self.umax * self.dx / self.D

    def indice_mistura(self, mascara, k=0):
        """Na saída: concentração de mistura em copo c̄ = Σ s c / Σ s (ponderada pelo fluxo que sai) e
        índice de mistura M = 1 − σ_s/σ_máx, com σ_s o desvio ponderado pelo fluxo e σ_máx = √(c̄(1 − c̄))
        (intensidade de segregação de Danckwerts). M = 1: mistura completa; M = 0: correntes separadas."""
        xp = self.xp
        sk = self.s if xp is np else xp.asnumpy(self.s)
        w = np.where(mascara, sk, 0.0)
        tot = w.sum()
        if tot <= 0:
            return float("nan"), float("nan")
        c = self.concentracoes()[k]
        m = float((w * c).sum() / tot)
        var = float((w * (c - m) ** 2).sum() / tot)
        smax = np.sqrt(max(m * (1 - m), 1e-12))
        return float(1 - np.sqrt(var) / smax) if m * (1 - m) > 1e-6 else 1.0, m


def velocidade_em(campo_c, malha: Malha, x, y):
    """Interpolação bilinear da velocidade nos centros (µm/s → m/s)."""
    uc, vc = campo_c
    fx = (x - malha.x0) / malha.dx - 0.5
    fy = (y - malha.y0) / malha.dx - 0.5
    i0 = np.clip(np.floor(fx).astype(int), 0, malha.nx - 2)
    j0 = np.clip(np.floor(fy).astype(int), 0, malha.ny - 2)
    tx, ty = np.clip(fx - i0, 0, 1), np.clip(fy - j0, 0, 1)

    def interp(a):
        return ((1 - tx) * (1 - ty) * a[j0, i0] + tx * (1 - ty) * a[j0, i0 + 1] +
                (1 - tx) * ty * a[j0 + 1, i0] + tx * ty * a[j0 + 1, i0 + 1])
    return interp(uc), interp(vc)


class Particulas:
    """Traçadores passivos soltos nas entradas, em número proporcional à vazão."""

    def __init__(self, malha: Malha, n_max=3000, semente=3):
        self.m = malha
        self.n_max = n_max
        self.rng = np.random.default_rng(semente)
        self.x = np.zeros(0); self.y = np.zeros(0); self.cor = np.zeros(0, int)
        self.campo_c = None
        self.entradas = []   # [(xs, ys candidatos em µm, Q, índice de cor)]

    def definir(self, campo: Campo, entradas):
        self.campo_c = campo.centro()
        self.entradas = []
        m = self.m
        for mk, Q, cor in entradas:
            jj, ii = np.nonzero(mk)
            if len(jj) and Q > 0:
                self.entradas.append(((m.x0 + (ii + 0.5) * m.dx), (m.y0 + (jj + 0.5) * m.dx), Q, cor))

    def passo(self, dt):
        if self.campo_c is None:
            return
        m = self.m
        Qt = sum(e[2] for e in self.entradas) or 1.0
        livre = self.n_max - len(self.x)
        novos = min(livre, 12)
        for xs, ys, Q, cor in self.entradas:
            k = int(round(novos * Q / Qt))
            if k <= 0:
                continue
            sel = self.rng.integers(0, len(xs), k)
            self.x = np.concatenate([self.x, xs[sel] + self.rng.uniform(-0.4, 0.4, k) * m.dx])
            self.y = np.concatenate([self.y, ys[sel] + self.rng.uniform(-0.4, 0.4, k) * m.dx])
            self.cor = np.concatenate([self.cor, np.full(k, cor)])
        if not len(self.x):
            return
        u, v = velocidade_em(self.campo_c, m, self.x, self.y)
        xm, ym = self.x + 0.5 * dt * u * 1e6, self.y + 0.5 * dt * v * 1e6
        u, v = velocidade_em(self.campo_c, m, xm, ym)
        self.x += dt * u * 1e6; self.y += dt * v * 1e6
        j, i = ((self.y - m.y0) // m.dx).astype(int), ((self.x - m.x0) // m.dx).astype(int)
        dentro = (j >= 0) & (j < m.ny) & (i >= 0) & (i < m.nx)
        dentro[dentro] = m.fluido[j[dentro], i[dentro]]
        saida = np.zeros_like(dentro)
        for p in m.portas.values():
            if p["papel"] == "saida":
                saida[dentro] |= p["mascara"][j[dentro], i[dentro]]
        vivo = dentro & ~saida & ((np.abs(u) + np.abs(v)) > 0)
        self.x, self.y, self.cor = self.x[vivo], self.y[vivo], self.cor[vivo]


class Gotas:
    """Tampões do modelo N0 levados pelo campo N1 (visualização, não interface resolvida)."""

    def __init__(self, malha: Malha):
        self.m = malha
        self.x = np.zeros(0); self.y = np.zeros(0)
        self.L = 0.0; self.w = 0.0; self.f = 0.0
        self.origem = None
        self._acum = 0.0
        self.campo_c = None

    def definir(self, campo: Campo, origem, L_um, w_um, f_hz):
        self.campo_c = campo.centro()
        self.origem, self.L, self.w, self.f = origem, L_um, w_um, f_hz

    def passo(self, dt):
        if self.campo_c is None or self.origem is None or self.f <= 0:
            return
        self._acum += dt * self.f
        while self._acum >= 1.0 and len(self.x) < 400:
            self._acum -= 1.0
            self.x = np.append(self.x, self.origem[0]); self.y = np.append(self.y, self.origem[1])
        if not len(self.x):
            return
        u, v = velocidade_em(self.campo_c, self.m, self.x, self.y)
        self.x += dt * u * 1e6; self.y += dt * v * 1e6
        m = self.m
        j, i = ((self.y - m.y0) // m.dx).astype(int), ((self.x - m.x0) // m.dx).astype(int)
        ok = (j >= 0) & (j < m.ny) & (i >= 0) & (i < m.nx)
        ok[ok] = m.fluido[j[ok], i[ok]]
        for p in m.portas.values():
            if p["papel"] == "saida":
                ok[ok] &= ~p["mascara"][j[ok], i[ok]]
        self.x, self.y = self.x[ok], self.y[ok]

    def direcoes(self):
        if not len(self.x):
            return np.zeros(0)
        u, v = velocidade_em(self.campo_c, self.m, self.x, self.y)
        return np.arctan2(v, u)


def compor_rgb_xp(xp, F, conc, cores_corante, cor_fluido, cor_substrato):
    """Beer–Lambert no dispositivo (NumPy ou CuPy); devolve uint8 (ny, nx, 3) no mesmo dispositivo."""
    base = xp.asarray(np.asarray(cor_fluido, float) / 255.0, dtype=xp.float32)
    T = xp.ones(F.shape + (3,), dtype=xp.float32) * base
    for k, cor in enumerate(cores_corante):
        if cor is None:
            continue
        a = -np.log(np.clip(np.asarray(cor, float) / 255.0 / np.maximum(np.asarray(cor_fluido, float) / 255.0, 1e-3), 0.02, 1.0))
        T = T * xp.exp(-conc[k][..., None] * xp.asarray(a, dtype=xp.float32))
    sub = xp.asarray(np.asarray(cor_substrato, float) / 255.0, dtype=xp.float32)
    img = xp.where(F[..., None], T, sub)
    return (xp.clip(img, 0, 1) * 255).astype(xp.uint8)


def compor_rgb(malha: Malha, conc: np.ndarray, cores_corante, cor_fluido, cor_substrato) -> np.ndarray:
    """Imagem RGB (ny, nx, 3) pela lei de Beer–Lambert: T = T_fluido · Π_k exp(−a_k c_k),
    com a_k = −ln(cor do corante a c = 1). Corantes subtrativos: azul + amarelo → verde."""
    base = np.asarray(cor_fluido, float) / 255.0
    T = np.ones(malha.fluido.shape + (3,)) * base
    for k, cor in enumerate(cores_corante):
        if cor is None:
            continue
        a = -np.log(np.clip(np.asarray(cor, float) / 255.0 / np.maximum(base, 1e-3), 0.02, 1.0))
        T = T * np.exp(-conc[k][..., None] * a)
    sub = np.asarray(cor_substrato, float) / 255.0
    img = np.where(malha.fluido[..., None], T, sub)
    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


def mapa_escalar(malha: Malha, campo_escalar, cor0, cor1, cor_substrato, vmax=None) -> np.ndarray:
    v = np.asarray(campo_escalar, float)
    vm = vmax or (np.percentile(v[malha.fluido], 99) if malha.fluido.any() else 1.0) or 1.0
    t = np.clip(v / vm, 0, 1)[..., None]
    a, b = np.asarray(cor0, float), np.asarray(cor1, float)
    img = a + (b - a) * t
    img = np.where(malha.fluido[..., None], img, np.asarray(cor_substrato, float))
    return np.clip(img, 0, 255).astype(np.uint8)
