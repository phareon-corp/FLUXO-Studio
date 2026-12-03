"""Kernels CUDA do transporte de corante (CuPy RawKernel, float32).

Mesmo esquema do caminho NumPy (TVD van Leer + Heun + difusão explícita),
fundido em três kernels por estágio para a GPU não ficar presa à latência
de dezenas de operações pequenas.

Bits de vizinhança por célula: 1 fluido · 2 leste · 4 oeste · 8 norte ·
16 sul · 32 leste-leste · 64 norte-norte (todos já exigem a célula do meio fluida).
"""
from __future__ import annotations

import numpy as np

FONTE = r"""
extern "C" {
__device__ __forceinline__ float vl(float r) { float a = fabsf(r); return (r + a) / (1.0f + a); }

__device__ __forceinline__ float face(float c0, float c1, float cm, float cp, float F) {
    float d = c1 - c0;
    if (fabsf(d) < 1e-12f) return F * c0;
    if (F > 0.0f) return F * (c0 + 0.5f * vl((c0 - cm) / d) * d);
    return F * (c1 - 0.5f * vl((cp - c1) / d) * d);
}

__global__ void fluxos(const float* c, const unsigned char* m, const float* FuE, const float* FvN,
                       float* fe, float* fn, int ny, int nx) {
    int i = blockDim.x * blockIdx.x + threadIdx.x, j = blockDim.y * blockIdx.y + threadIdx.y;
    if (i >= nx || j >= ny) return;
    int k = j * nx + i; unsigned char b = m[k];
    float c0 = c[k];
    if (!(b & 1)) { fe[k] = 0.0f; fn[k] = 0.0f; return; }
    float cE = (b & 2) ? c[k + 1] : c0, cW = (b & 4) ? c[k - 1] : c0;
    float cEE = (b & 32) ? c[k + 2] : cE;
    float cN = (b & 8) ? c[k + nx] : c0, cS = (b & 16) ? c[k - nx] : c0;
    float cNN = (b & 64) ? c[k + 2 * nx] : cN;
    fe[k] = (b & 2) ? face(c0, cE, cW, cEE, FuE[k]) : 0.0f;
    fn[k] = (b & 8) ? face(c0, cN, cS, cNN, FvN[k]) : 0.0f;
}

// estagio 1: k1 = rhs(c); c1 = c + dt k1 / h     estagio 2: cn = c + dt (k1 + k2) / (2h)
__global__ void atualiza(const float* c, const float* cst, const unsigned char* m, const float* fe, const float* fn,
                         const float* s, const float* src, const float* h, float* k1, float* out,
                         float dt, float inv_dx, int estagio, int ny, int nx) {
    int i = blockDim.x * blockIdx.x + threadIdx.x, j = blockDim.y * blockIdx.y + threadIdx.y;
    if (i >= nx || j >= ny) return;
    int k = j * nx + i; unsigned char b = m[k];
    if (!(b & 1)) { out[k] = 0.0f; return; }
    float fw = (b & 4) ? fe[k - 1] : 0.0f, fs = (b & 16) ? fn[k - nx] : 0.0f;
    float r = -((fe[k] - fw) + (fn[k] - fs)) * inv_dx - s[k] * cst[k] + src[k];
    if (estagio == 1) { k1[k] = r; out[k] = c[k] + dt * r / h[k]; }
    else { out[k] = c[k] + 0.5f * dt * (k1[k] + r) / h[k]; }
}

__global__ void difunde(const float* c, const unsigned char* m, const float* h, float* out,
                        float coef, int ny, int nx) {
    int i = blockDim.x * blockIdx.x + threadIdx.x, j = blockDim.y * blockIdx.y + threadIdx.y;
    if (i >= nx || j >= ny) return;
    int k = j * nx + i; unsigned char b = m[k];
    if (!(b & 1)) { out[k] = 0.0f; return; }
    float c0 = c[k], h0 = h[k], lap = 0.0f;
    if (b & 2)  lap += 0.5f * (h0 + h[k + 1])  * (c[k + 1]  - c0);
    if (b & 4)  lap += 0.5f * (h0 + h[k - 1])  * (c[k - 1]  - c0);
    if (b & 8)  lap += 0.5f * (h0 + h[k + nx]) * (c[k + nx] - c0);
    if (b & 16) lap += 0.5f * (h0 + h[k - nx]) * (c[k - nx] - c0);
    float v = c0 + coef * lap / h0;
    out[k] = fminf(fmaxf(v, 0.0f), 1.0f);
}
}
"""


def mascara_bits(F: np.ndarray) -> np.ndarray:
    Fp = np.pad(F, 2)
    ny, nx = F.shape

    def viz(dj, di):
        return Fp[2 + dj:2 + dj + ny, 2 + di:2 + di + nx]
    E, W, N, S = viz(0, 1) & F, viz(0, -1) & F, viz(1, 0) & F, viz(-1, 0) & F
    EE, NN = viz(0, 2) & E, viz(2, 0) & N
    b = (F * 1 + E * 2 + W * 4 + N * 8 + S * 16 + EE * 32 + NN * 64).astype(np.uint8)
    # bordas da grade: nunca acessar fora
    b[:, -1] &= ~np.uint8(2 | 32); b[:, -2] &= ~np.uint8(32); b[:, 0] &= ~np.uint8(4)
    b[-1, :] &= ~np.uint8(8 | 64); b[-2, :] &= ~np.uint8(64); b[0, :] &= ~np.uint8(16)
    return b


class TransporteGPU:
    def __init__(self, F: np.ndarray, h_m: np.ndarray, dx_m: float, D: float):
        import cupy as cp
        self.cp = cp
        self.mod = cp.RawModule(code=FONTE, options=("-use_fast_math",))
        self.k_flux = self.mod.get_function("fluxos")
        self.k_atu = self.mod.get_function("atualiza")
        self.k_dif = self.mod.get_function("difunde")
        self.ny, self.nx = F.shape
        self.m = cp.asarray(mascara_bits(F))
        self.h = cp.asarray(np.where(F, h_m, 1.0), dtype=cp.float32)
        self.dx, self.D = dx_m, D
        z = lambda: cp.zeros((self.ny, self.nx), dtype=cp.float32)
        self.fe, self.fn, self.k1, self.c1, self.tmp = z(), z(), z(), z(), z()
        self.bloco = (32, 8)
        self.grade = ((self.nx + 31) // 32, (self.ny + 7) // 8)

    def definir(self, FuE, FvN, s, fontes_k):
        cp = self.cp
        self.FuE = cp.asarray(FuE, dtype=cp.float32)
        self.FvN = cp.asarray(FvN, dtype=cp.float32)
        self.s = cp.asarray(s, dtype=cp.float32)
        self.src = [cp.asarray(f, dtype=cp.float32) for f in fontes_k]

    def passo(self, c, k, dt, sub_dif):
        cp, ny, nx = self.cp, np.int32(self.ny), np.int32(self.nx)
        g, b = self.grade, self.bloco
        inv = np.float32(1.0 / self.dx)
        self.k_flux(g, b, (c, self.m, self.FuE, self.FvN, self.fe, self.fn, ny, nx))
        self.k_atu(g, b, (c, c, self.m, self.fe, self.fn, self.s, self.src[k], self.h, self.k1, self.c1,
                          np.float32(dt), inv, np.int32(1), ny, nx))
        self.k_flux(g, b, (self.c1, self.m, self.FuE, self.FvN, self.fe, self.fn, ny, nx))
        self.k_atu(g, b, (c, self.c1, self.m, self.fe, self.fn, self.s, self.src[k], self.h, self.k1, self.tmp,
                          np.float32(dt), inv, np.int32(2), ny, nx))
        coef = np.float32(self.D * dt / sub_dif / self.dx ** 2)
        a, bb = self.tmp, c
        for _ in range(sub_dif):
            self.k_dif(g, b, (a, self.m, self.h, bb, coef, ny, nx))
            a, bb = bb, a
        if a is not c:
            c[...] = a
