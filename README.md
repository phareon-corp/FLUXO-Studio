# FLUXO-Studio

Simulador de microfluídica da Phareon. Projeta o chip, simula enquanto ele é montado e diz como fabricá-lo. Cada número
sai com incerteza, hipótese e referência.

```
fluxo-studio                 # abre o programa
fluxo-studio chip.fluxo      # abre um chip
fluxo-studio --validar       # bateria de validação física (21 casos)
fluxo-studio --memorial "Gerador de gotas em T"   # memorial HTML sem abrir a interface
```

## O que faz

- **Montagem.** 14 estruturas paramétricas, cada uma com descrição e base teórica:
  - canal, serpentina, espiral, câmara com difusor/chanfro/pilares;
  - junções T e Y, focalização de fluxo, misturador espinha de peixe;
  - matriz DLD, contração–expansão, divisor em árvore, gerador de gradiente;
  - válvula de membrana e portas.

  A prancheta tem grade com encaixe e cotas; R gira, M espelha, Del apaga, F enquadra. O modo "Ligar portas" cria canais
  com filete nas curvas.
- **Simulação ao vivo (N0).** Rede hidráulica 1-D resolvida a cada edição, em cerca de 10 ms:
  - Hagen–Poiseuille retangular exato (Bruus);
  - teto de PDMS deformável (Shidhore & Christov 2017, placa de Mindlin);
  - fases por porta, com detecção de refluxo e de regime intermitente;
  - análise de cada estrutura: tamanho de gota (Garstecki), Dean, DLD (Davis), mistura (Stroock; Squires & Quake),
    pressão de fechamento da válvula.
- **Escoamento visual (N1).** O fluido e os corantes andando pelo desenho real do chip:
  - campo 2-D de Brinkman–Hele-Shaw promediado na profundidade, μ∇²u − (12μ/h²)u = ∇p, ∇·(hu) = q, em malha MAC;
  - bombeio em tempo real exato: um campo-base por entrada, combinados por linearidade de Stokes (u = Σ Qᵢuᵢ);
  - corantes por advecção–difusão (TVD van Leer + difusão molecular), cores compostas por Beer–Lambert (azul + amarelo
    = verde), em kernels CUDA próprios (0,2 ms por passo em 2 milhões de células na RTX 5060 Ti; NumPy sem GPU);
  - partículas traçadoras, gotas do modelo N0 levadas pelo campo, mapas de velocidade e pressão, sonda no cursor;
  - leituras: composição e índice de mistura de cada saída, Péclet de célula, Re, Δp.
- **Incerteza.** GUM com sensibilidades e orçamento (JCGM 100), verificação por Monte Carlo (JCGM 101) e tolerâncias de
  fabricação **correlacionadas** (profundidade da camada e viés lateral comuns, mais uma parcela por canal).
- **Fabricação.** 8 processos com regras e tolerâncias: litografia macia, fresagem, laser de CO₂, SLA/DLP, corrosão
  úmida de vidro, DRIE, estampagem e injeção. Junto vêm:
  - DRC com marcadores na prancheta;
  - simulações de espalhamento do SU-8, cura do PDMS, seção real do canal, sobrecura na impressão e gravação a laser;
  - rendimento por Monte Carlo.
- **Memorial de cálculo.** HTML/PDF autocontido com geometria cotada, processo, propriedades com fonte, hipóteses com o
  número que as sustenta, equações, entradas, método, resultados GUM × Monte Carlo, orçamento, análises, DRC e
  referências. As referências conferidas no acervo saem marcadas.
- **Exportação.** SVG cotado, DXF R12 em mm (com compensação de retração opcional), OpenSCAD e STL do chip e do molde
  para PDMS.

## Instalação

```
./instalar.sh        # cria .venv (herda PySide6/NumPy/SciPy/matplotlib do sistema, acrescenta shapely),
                     # lançador ~/.local/bin/fluxo-studio, entrada de menu e ícone
./desinstalar.sh
```

O lançador aponta para esta pasta; se movê-la, reinstale. Chips ficam em `~/Simulações/fluxo/`. O STL precisa do
`openscad` no PATH.

## Organização

```
fluxo_studio/
  nucleo/       incerteza (Incerto com derivadas parciais; Monte Carlo), analise (orquestra N0 + DRC + hipóteses)
  dados/        materiais, fluidos e gases (cada valor com u e fonte), referencias (66, com marcação de acervo)
  fisica/       hidraulica (Bruus, Mortensen, seção numérica), rede (Newton nodal, canal complacente), fenomenos
  geometria/    base (primitivas shapely), biblioteca (14 estruturas), montagem (Chip/JSON/rede), exportar
  fabricacao/   processos (regras e tolerâncias), simulacoes (etapas), drc
  memorial/     relatorio (HTML no visual Phareon; equações por mathtext)
  n1/           malha (rasterização), escoamento (Brinkman–Hele-Shaw MAC), transporte (corantes, partículas, gotas),
                gpu (kernels CUDA), acoplamento (vazões do N0)
  validacao/    casos (21 casos com resposta conhecida, 4 do N1)
  ui/           tema Phareon (tokens/QSS do MOS-Studio), telas e widgets
docs/DISPOSITIVOS.md   análise dos dispositivos e de como cada um é implementado
tests/                 pytest: validação, exemplos, exportação, persistência, refluxo
```

## Princípios

1. **Toda fórmula tem referência.** As chaves estão em `dados/referencias.py`; `acervo=True` significa que o valor ou a equação foi
   conferido no texto completo da referência; as demais são citadas de literatura consolidada.
2. **Todo modelo declara suas hipóteses** e o programa confere cada uma no chip atual (Re, L/w, entrada, newtoniano,
   teto, gotas). Hipótese que cai → atenção, com recomendação de nível.
3. **O desenho é a simulação.** O comprimento que entra na rede é o comprimento desenhado, e a seção pode ser a que o
   processo produz.
4. **Valores de equipamento são marcados como típicos.** Calibre no laboratório: SU-8, D_p/E_c da resina, entalpia de
   ablação do laser.

## Limites atuais

- Prontos: N0 (rede 1-D) e N1 (escoamento 2-D promediado). O N2 (CFD com OpenFOAM) é a próxima fase; veja o roteiro abaixo.
- A resistência das gotas no canal não entra (Fuerstman 2007); o memorial avisa.
- Tamanho de gota fora do espremimento e na focalização de fluxo exige N2 ou um substituto treinado.
- A resistência da DLD e do SHM é aproximada na rede.

## Roteiro

| Fase | O que entra | Pronta quando |
|---|---|---|
| **N2 — CFD com OpenFOAM** (próxima) | ponte com o OpenFOAM em contêiner Podman: escoamento monofásico, transporte de escalar e interface de gotas por VOF; malha gerada pelo gmsh a partir da mesma geometria; erro de discretização por GCI em três malhas | a gota estática e a junção T ficam dentro da tolerância |
| Física acoplada | deformação estrutural (FSI), térmico conjugado, gás rarefeito com deslizamento e DSMC, eletrocinética | os casos de Shidhore, de Arkilic e de eletro-osmose passam |
| Projeto inverso | substitutos com incerteza para gotas e misturadores, otimização inversa ("quero gotas de 50 µm"), exportação para fabricação | o projeto inverso acerta dentro de ±10 % |

## Validação do N1

| Caso | Resultado |
|---|---|
| Massa: Q_saída/Q_entrada | 1,000000 (exato) |
| Resistência × Brinkman analítico (malha, w/h = 8, 20 células) | dentro de 2 % |
| Resistência do modelo × série exata | −0,7 % (w/h = 8), −3,6 % (w/h = 2), −7,9 % (quadrado) |
| Balanço de corante em regime | dentro de 2 % |
| Gerador de gradiente: saídas | 0,97 · 0,86 · 0,49 · 0,11 · 0,00 contra 1 · 0,79 · 0,50 · 0,21 · 0 da mistura ideal — a diferença é a mistura incompleta nas serpentinas, que o índice de mistura mostra |

O N1 encontrou um defeito que o N0 não vê: conexões sobrepostas que viram um coletor comum. Daí a regra de DRC
**cruzamento de canais**.

## Licença

Apache-2.0. Os valores de literatura citam a fonte no próprio código (`fluxo_studio/dados/referencias.py`);
os artigos não são distribuídos com o programa.
