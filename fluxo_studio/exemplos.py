"""Chips de exemplo — cada um exercita um conjunto de estruturas e de física."""
from __future__ import annotations

from .geometria.montagem import Chip, Conexao, Instancia


def gerador_gotas() -> Chip:
    c = Chip(nome="Gerador de gotas em T", largura=25000, altura=15000, fluido="oleo_mineral", fluido_disperso="agua")
    c.instancias = [
        Instancia("P1", "porta", {"condicao": 0, "valor": 30.0, "u_valor": 0.5}, 2500, 7500, rotulo="óleo"),
        Instancia("P2", "porta", {"condicao": 1, "valor": 0.5, "u_valor": 1.0, "fase": 1}, 7000, 2500, rotulo="água"),
        Instancia("T1", "juncao_t", {"wc": 100, "wd": 50, "La": 2000, "Ld": 2000, "Lb": 2000}, 7000, 7500),
        Instancia("S1", "serpentina", {"n": 7, "Lr": 8000, "r": 300, "w": 100}, 10000, 7500),
        Instancia("P3", "porta", {"condicao": 2}, 22000, 7500 + 6 * 600, rotulo="saída"),
    ]
    c.conexoes = [Conexao("c1", ("P1", "p"), ("T1", "continua"), w=100), Conexao("c2", ("P2", "p"), ("T1", "dispersa"), w=50),
                  Conexao("c3", ("T1", "saida"), ("S1", "a"), w=100), Conexao("c4", ("S1", "b"), ("P3", "p"), w=100)]
    return c


def misturador() -> Chip:
    c = Chip(nome="Misturador espinha de peixe", largura=30000, altura=12000, D_especie=4e-11, h_camadas={"fluido": 80, "sulcos": 20, "controle": 50})
    c.instancias = [
        Instancia("P1", "porta", {"condicao": 1, "valor": 5.0}, 2500, 8000, rotulo="A"),
        Instancia("P2", "porta", {"condicao": 1, "valor": 5.0}, 2500, 4000, rotulo="B"),
        Instancia("Y1", "juncao_y", {"w": 100, "ws": 200, "h": 80, "ang": 60, "Le": 2000, "Ls": 2000}, 6500, 6000),
        Instancia("H1", "herringbone", {"w": 200, "h": 80, "ciclos": 12}, 9000, 6000),
        Instancia("P3", "porta", {"condicao": 2}, 27500, 6000, rotulo="saída"),
    ]
    c.conexoes = [Conexao("c1", ("P1", "p"), ("Y1", "a"), w=100), Conexao("c2", ("P2", "p"), ("Y1", "b"), w=100),
                  Conexao("c3", ("Y1", "saida"), ("H1", "a"), w=200), Conexao("c4", ("H1", "b"), ("P3", "p"), w=200)]
    return c


def separador_espiral() -> Chip:
    c = Chip(nome="Separador inercial em espiral", largura=30000, altura=30000, processo="fresagem", material="pmma", tampa="pmma",
             h_camadas={"fluido": 100, "sulcos": 20, "controle": 50}, t_teto=2000)
    c.instancias = [
        Instancia("E1", "espiral", {"r0": 2000, "passo": 700, "voltas": 5, "w": 300, "h": 100, "a_part": 15}, 15000, 15000),
        Instancia("P1", "porta", {"condicao": 1, "valor": 1500.0, "u_valor": 1.0, "D": 1500}, 17000, 15000, rotulo="amostra"),
        Instancia("P2", "porta", {"condicao": 2, "D": 1500}, 26000, 26000, rotulo="saída"),
    ]
    c.conexoes = [Conexao("c1", ("P1", "p"), ("E1", "a"), w=300), Conexao("c2", ("E1", "b"), ("P2", "p"), w=300, raio=500)]
    return c


def dld() -> Chip:
    c = Chip(nome="Separação por DLD", largura=20000, altura=10000, h_camadas={"fluido": 30, "sulcos": 20, "controle": 50})
    c.instancias = [
        Instancia("P1", "porta", {"condicao": 0, "valor": 20.0}, 2500, 5000, rotulo="entrada"),
        Instancia("D1", "dld", {"Dp": 20, "G": 15, "N": 20, "colunas": 20, "fileiras": 120, "h": 30}, 6000, 4650),
        Instancia("P2", "porta", {"condicao": 2}, 17500, 5000, rotulo="saída"),
    ]
    c.conexoes = [Conexao("c1", ("P1", "p"), ("D1", "a"), w=300), Conexao("c2", ("D1", "b"), ("P2", "p"), w=300)]
    return c


def gradiente() -> Chip:
    c = Chip(nome="Gerador de gradiente", largura=30000, altura=25000)
    G = Instancia("G1", "gradiente", {"niveis": 3, "w": 50, "esp": 800, "Ls": 15000, "alt": 2500}, 15000, 16000)
    g = G.geometria()
    c.instancias = [G, Instancia("PA", "porta", {"condicao": 1, "valor": 0.2}, g.portas["A"].x - 2000, 21500, rotulo="A"),
                    Instancia("PB", "porta", {"condicao": 1, "valor": 0.2}, g.portas["B"].x + 2000, 21500, rotulo="B")]
    c.conexoes = [Conexao("ca", ("PA", "p"), ("G1", "A"), w=50, rota="L"), Conexao("cb", ("PB", "p"), ("G1", "B"), w=50, rota="L")]
    saidas = sorted((n for n in g.portas if n.startswith("s")), key=lambda n: g.portas[n].x)
    meio = (len(saidas) - 1) / 2
    for i, n in enumerate(saidas):
        pid = f"S{i+1}"
        x = 15000 + (i - meio) * 2500
        pt = g.portas[n]
        c.instancias.append(Instancia(pid, "porta", {"condicao": 2, "D": 750}, x, 3500))
        # as saídas externas viram primeiro (mais alto): nenhum trecho horizontal cruza um vertical
        y_vira = pt.y - 600 - 500 * (meio - abs(i - meio))
        via = [] if abs(i - meio) < 1e-9 else [(pt.x, y_vira), (x, y_vira)]
        c.conexoes.append(Conexao(f"c{pid}", ("G1", n), (pid, "p"), w=50, raio=150, via=via))
    return c


def valvula() -> Chip:
    c = Chip(nome="Canal com válvula de membrana", largura=20000, altura=12000, h_camadas={"fluido": 12, "sulcos": 20, "controle": 50})
    c.instancias = [
        Instancia("P1", "porta", {"condicao": 0, "valor": 10.0}, 3000, 6000, rotulo="entrada"),
        Instancia("V1", "valvula", {"wf": 100, "hf": 12, "wc": 200, "tm": 25}, 10000, 6000),
        Instancia("P2", "porta", {"condicao": 2}, 17000, 6000, rotulo="saída"),
        Instancia("PC", "porta", {"condicao": 3}, 10000, 9500, rotulo="controle"),
    ]
    c.conexoes = [Conexao("c1", ("P1", "p"), ("V1", "a"), w=100), Conexao("c2", ("V1", "b"), ("P2", "p"), w=100),
                  Conexao("cc", ("V1", "ctrl"), ("PC", "p"), w=200)]
    return c


EXEMPLOS = {
    "Gerador de gotas em T": ("Óleo por pressão, água por seringa; junção T no espremimento e serpentina de retardo.", gerador_gotas),
    "Misturador espinha de peixe": ("Junção Y e sulcos assimétricos (Stroock 2002): mistura caótica de proteína.", misturador),
    "Separador inercial em espiral": ("PMMA fresado; vórtices de Dean e focalização inercial de partículas de 15 µm.", separador_espiral),
    "Separação por DLD": ("Matriz de pilares com período 20: diâmetro crítico pela regra de Davis.", dld),
    "Gerador de gradiente": ("Árvore de Jeon (2000) com três níveis de mistura e cinco saídas.", gradiente),
    "Válvula de membrana": ("Membrana de PDMS de 25 µm sobre canal raso; pressão de fechamento por placa de Mindlin.", valvula),
}
