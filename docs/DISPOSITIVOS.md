# Dispositivos de microfluídica — análise e implementação no FLUXO-Studio

Este documento analisa os dispositivos e as estruturas usados em microfluídica e em microrreatores: o que fazem, como
são fabricados, quais cotas os definem e qual física os governa. Para cada um, diz como o FLUXO-Studio o implementa (ou
vai implementar). Base: uma revisão de 93 textos da literatura (artigos, livros e fichas técnicas) e as referências de
`fluxo_studio/dados/referencias.py`.

Convenção das cotas: **w** largura, **h** profundidade (altura do canal), **L** comprimento, **t** espessura do material
sobre o canal, **r** raio, **θ** ângulo. Tudo em µm na geometria e em SI na física.

---

## 1. Elementos de construção (o "vocabulário" de qualquer chip)

| Elemento | Para que serve | Cotas que importam | Como sai na fabricação | No programa |
|---|---|---|---|---|
| **Canal reto** | transporte, restrição hidráulica | w, h, L | retangular (SU-8, DRIE), D (HF), gaussiano (laser), cantos arredondados (fresa) | `canal`; série exata de Bruus; seção real por processo |
| **Curva / cotovelo** | mudar direção sem zona morta | raio do eixo r ≥ w | fresa: r ≥ raio da ferramenta | filete automático nas conexões (`raio`) |
| **Chanfro / filete** | evitar canto vivo (bolha presa, concentração de tensão, canto que a fresa não faz) | cateto do chanfro; raio do filete | depende do processo | `chanfrar_retangulo`, `arredondar`, `arredondar_internos` (morfologia); DRC de raio interno |
| **Furo / porta** | entrada e saída, interface com tubo | Ø (punções 0,5/0,75/1,0/1,5 mm), chanfro de entrada | punção (PDMS), broca/jato (vidro), fresa (termoplástico) | `porta`; condição de contorno: pressão, vazão, saída, fechada |
| **Sulco** (segunda profundidade) | misturador, armadilha, degrau | profundidade, largura, ângulo, passo | segunda camada de SU-8 alinhada; fresa em dois passes | camada `sulcos` com profundidade própria |
| **Pilar** | sustentar teto largo, filtrar, DLD | Ø, passo, fresta G | SU-8: furo no molde; colapso de pilar alto (AR > ~2) | pilares de suporte na câmara; matriz DLD |
| **Câmara** | reação, cultura, observação | L, W, h, ângulo do difusor, chanfro | teto de PDMS colapsa se vão/h ≳ 10 | `camara` com difusor, pilares e regra de colapso |
| **Espiral** | separação inercial, comprimento compacto | r₀, passo, voltas, w, h | parede entre voltas = passo − w | `espiral` (Arquimedes); Dean e critério a/D_h |
| **Serpentina** | retardo, mistura por difusão, PCR de fluxo contínuo | n, L do trecho, r da curva | parede entre trechos = 2r − w | `serpentina`; comprimento analítico n·L + (n−1)πr |

**Por que o programa insiste nos raios.** Cada processo tem um raio mínimo de canto interno: a fresa não faz um canto
mais vivo que o próprio raio, e a corrosão isotrópica arredonda tudo com raio igual à profundidade. Desenhar canto vivo
num processo que não o faz leva a um chip diferente do desenho. O DRC calcula a região que a ferramenta não alcança, por
abertura morfológica do polígono com o raio da fresa, e mostra onde ela fica.

---

## 2. Geração de gotas

### 2.1 Junção T
- **Função:** a fase dispersa entra perpendicular à contínua e é cortada em gotas ou tampões.
- **Física:** no regime de espremimento (Ca < ~0,015), o tampão bloqueia o canal e a pressão a montante o quebra:
  L/w = 1 + α Q_d/Q_c (Garstecki et al. 2006). Acima disso vem o dripping, em que o tamanho passa a depender de Ca e da
  razão de viscosidades λ (De Menech et al. 2008; Nekouei & Vanapalli 2017, com VOF validado em quatro bancos de dados).
- **Cotas típicas:** w_c = 50–200 µm, w_d = w_c/2 a w_c, h = w_c/2 a w_c.
- **No programa:** `juncao_t`. Calcula Ca, regime, L, volume e frequência, e avisa quando λ > 1 ou quando o regime sai do
  espremimento. Pega **refluxo** (fase que volta para a própria entrada) e **regime intermitente** (as fases não
  convergem). Este último caso aparece quando a pressão da fase contínua é marginal; o programa descobre isso por
  iteração de ponto fixo na atribuição de fases da rede.

### 2.2 Focalização de fluxo (flow-focusing)
- **Função:** gotas menores e mais monodispersas; a fase dispersa central é espremida por duas laterais num orifício.
- **Física:** não há lei de escala 1-D confiável. O caminho prático é o substituto treinado: o DAFD erra < 10 µm no
  diâmetro e < 20 Hz na frequência (Lashkaripour et al. 2021). Harispe et al. (2026) usam um conjunto de redes neurais
  com incerteza.
- **No programa:** `flow_focusing`. Calcula Ca no orifício e Q_d/Q_c e acusa assimetria entre as laterais, que gera gotas
  descentradas. O tamanho fica para o N2 ou para um substituto (fase de projeto inverso do roteiro, no README).

---

## 3. Mistura

| Dispositivo | Mecanismo | Lei de projeto | No programa |
|---|---|---|---|
| **Junção Y / filtro-H** | difusão através da interface | L_mix ≈ U w²/D (Squires & Quake 2005) | `juncao_y`: Pe, L_mix e posição da interface pelas vazões |
| **Serpentina** | difusão; vórtices de Dean se De ≳ 1 | L_mix ≈ U w²/D | `serpentina`: verifica se L_mix cabe no comprimento |
| **Espinha de peixe (SHM)** | sulcos em V assimétricos → escoamento helicoidal → advecção caótica | L_mix ≈ λ ln Pe (Stroock et al. 2002) | `herringbone`: camada de sulcos, assimetria 2/3, ciclos necessários |
| **Gerador de gradiente** | divisão e recombinação com mistura completa em cada serpentina | concentração = média ponderada pela vazão (Jeon et al. 2000) | `gradiente`: serpentinas em U com comprimento desenhado = comprimento hidráulico |
| **Split-and-recombine 3D** | laminação sucessiva | n camadas → 2ⁿ lamelas | ainda não (exige impressão 3D ou várias camadas alinhadas) |

O SHM do exemplo é o caso que mostra o ganho: com Pe = 5·10⁴, a difusão sozinha precisaria de 10 m; os sulcos misturam
em 13 mm.

---

## 4. Separação de partículas e células

### 4.1 Espiral inercial
- **Física:** a sustentação inercial leva as partículas a posições de equilíbrio. O escoamento secundário de Dean,
  De = Re √(D_h/2R_c), desloca essas posições conforme o tamanho. Só focaliza se a/D_h ≳ 0,07 (Di Carlo 2009), com
  Re_p = Re (a/D_h)² ≳ 1. Kuntaegowdanahalli et al. (2009) mostram a migração a partir de De crítico ≈ 8,8 para
  a/h ≈ 0,11.
- **Fabricação:** em PMMA fresado ou PDMS. Re ~ 100 viola a lubrificação: o N0 avisa que subestima a perda de carga.
- **No programa:** `espiral` (o exemplo usa PMMA fresado, 300 × 100 µm, partícula de 15 µm).

### 4.2 Deslocamento lateral determinístico (DLD)
- **Física:** fileiras de pilares deslocadas de ε·λ. Partículas maiores que D_c seguem o deslocamento ("bump"); as
  menores ziguezagueiam. Regra empírica de Davis: D_c = 1,4 G ε^0,48, ajustada para ε entre 0,01 e 0,1 (McGrath et al.
  2014; Huang et al. 2004).
- **No programa:** `dld`. Gera os pilares, calcula D_c, avisa fora da faixa de ε e quando h < G. A resistência é
  estimada por frestas em paralelo dentro da fileira e fileiras em série, o que é aproximado: confirme no N1.

### 4.3 Contração–expansão
- Vórtices de expansão e focalização; também funciona como restritor. `contracao`: trechos em série.

---

## 5. Controle de fluxo

### 5.1 Válvula de membrana (Quake)
- **Função:** linha pneumática numa segunda camada de PDMS cruza o canal; a pressão deflete a membrana e fecha o canal
  (Unger et al. 2000).
- **Física:** placa engastada de Mindlin, u_max = (w⁴p/384B)[1 + 8(t/w)²/(κ(1−ν))] (Shidhore & Christov 2017).
  O fechamento ocorre quando u_max = h. Acima de u ≈ 0,3 t domina o estiramento (Föppl–von Kármán), e a pressão real
  fica maior que a estimada.
- **Regra de fabricação crítica:** canal retangular **não veda** nos cantos. É preciso perfil arredondado, feito por
  refluxo de resiste positivo.
- **No programa:** `valvula`. Calcula a pressão de fechamento, avisa sobre o regime de membrana e dá erro se o perfil for
  retangular. As linhas da camada de controle ficam fora da rede de fluido.
- **Próximo passo:** bomba peristáltica de três válvulas em sequência, com vazão por ciclo = volume deslocado × frequência.

### 5.2 Válvulas capilares e circuitos capilares
- Expansão abrupta que segura o menisco até uma pressão de ruptura; base dos "capillaric circuits" (Olanrewaju et al.
  2018). O programa já tem a pressão capilar retangular e o enchimento de Washburn em `fisica/fenomenos.py`. Falta a
  estrutura `valvula_capilar` com a pressão de ruptura pela geometria da expansão.

---

## 6. Distribuição e paralelização

- **Divisor em árvore (1 → 2ⁿ):** bifurcações simétricas. Nominalmente as saídas são iguais; na prática a variação de
  largura de canal para canal as desequilibra. O programa separa a parcela **sistemática** da tolerância (comum à
  camada, que não desequilibra) da **aleatória** (por canal, que desequilibra). A aba de rendimento dá a fração de chips
  com todas as saídas dentro de ±x %.
- **Escalonamento (numbering-up) de geradores de gotas:** o mesmo raciocínio; a resistência das entradas precisa
  dominar a dos geradores para amortecer a variação.

---

## 7. Microrreatores

| Reator | Física dominante | Situação no programa |
|---|---|---|
| **Fluxo segmentado / Taylor** (gás–líquido ou líquido–líquido) | tampões com recirculação interna; transferência de massa intensificada; filme de lubrificação | junção T + serpentina já montam o reator; a resistência dos tampões (Fuerstman et al. 2007) ainda não entra no N0 e aparece no memorial como hipótese em atenção. O caso de validação é o estudo CFD de Behdani & Alhameedi (2021, acervo) |
| **PCR de fluxo contínuo** | serpentina sobre três zonas térmicas; o tempo de residência em cada zona define o ciclo (Kopp et al. 1998) | serpentina + tempo de residência prontos; zonas térmicas e condução no substrato entram no módulo térmico (fase 5) |
| **Câmara de cultura / órgão-em-chip** | perfusão, cisalhamento na parede, oxigênio pela parede | câmara + τ na parede prontos; o O₂ através do PDMS (732,7 Barrer), do PMP (31,2) ou do PC (1), medidos por Sønstevold et al. 2023, está na biblioteca; o balanço de O₂ celular fica para a fase 5 |
| **Dissipador de calor em microcanais** | convecção forçada, Nu_T de Shah & London | correlação de Nu já implementada; acoplamento conjugado no N2 (chtMultiRegionFoam) |
| **Eletroforese / EOF** | Helmholtz–Smoluchowski, aquecimento Joule | funções prontas (u_EOF, λ_D, ΔT de Joule); estrutura de cruz de injeção a fazer |

---

## 8. Simulação da produção do chip

O que já é simulado, etapa por etapa (tela **Fabricação**):

1. **Espalhamento do SU-8:** h = h_ref (ω_ref/ω)^½ (Emslie–Bonner–Peck/Meyerhofer). Dá a rotação para a profundidade
   desejada, com a incerteza de uniformidade.
2. **Cura do PDMS:** o módulo de Young vai de 1,32 a 2,97 MPa entre 25 e 200 °C (Johnston et al. 2014, valores e desvios
   da tabela 5). O tempo de cura sai de um ajuste de Arrhenius aos quatro pontos da ficha do Sylgard 184 (Eₐ ≈ 48 kJ/mol);
   a retração é de 1–2 %. O módulo escolhido entra na deformação do teto.
3. **Seção real do canal:** perfil em D (corrosão isotrópica), gaussiano (laser) ou altura efetiva após sobrecura (SLA).
   A resistência é resolvida numericamente (∇²v = −1); o fator R_real/R_projeto entra na rede quando ligado.
   Exemplos: perfil em D +17 %, laser cerca de 3×, sobrecura de 100 µm em canal de 300 µm cerca de 2,8×.
4. **Sobrecura na impressão:** a dose acumulada das camadas do teto, E(z) = Σ E₀ e^{−(z+(i−1)Δz)/D_p}, cura o líquido
   onde passa de E_c (Jacobs; Gong et al. 2017).
5. **Laser de CO₂:** profundidade pelo balanço de energia d = ηP/(vρHw₀√(π/2)) (Snakenborg et al. 2004).
6. **Rendimento:** Monte Carlo sobre tolerâncias correlacionadas (profundidade da camada, viés lateral comum, parcela de
   cada canal) mais as incertezas de operação. Dá a fração de chips dentro da especificação.
7. **DRC:** largura e parede mínimas (a parede é detectada no material entre canais, por abertura morfológica), raio
   interno, razão de aspecto, colapso de teto, distância à borda, furo mínimo, grade de pixel, multicamada,
   material × processo, compatibilidade química, pressão × colagem, deformação, refluxo e regime de fases.

---

## 9. O que vem a seguir (por ordem de valor)

1. **N1:** Stokes 2-D com profundidade média sobre o desenho real (campo de velocidade, zonas mortas, mistura em câmaras
   e DLD) e LBM em GPU.
2. **N2:** OpenFOAM em Podman (interFoam/phaseFieldFoam para gotas, dsmcFoam para gás rarefeito, chtMultiRegionFoam
   para o térmico), com malha gmsh a partir da mesma geometria e GCI em três malhas.
3. Estruturas novas: válvula capilar, bomba peristáltica, cruz de eletroforese, zonas térmicas de PCR, filtro de pilares,
   split-and-recombine 3D.
4. Substitutos com incerteza para gotas (flow-focusing) e projeto inverso ("quero gotas de 50 µm a 100 Hz").
5. Conferir no texto original os valores ainda não conferidos (`acervo=False`): solventes de Lee 2003, permeação de Merkel 2000,
   colagem de Eddings 2008.
