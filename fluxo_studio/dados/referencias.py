"""Banco bibliográfico: toda fórmula e todo valor do programa aponta para cá.

``acervo=True`` significa que o texto completo está em
``~/Documentos/Phareon/Pesquisa-Microfluidica/artigos`` e que o valor ou a
equação foi conferido nele. ``acervo=False`` marca referências clássicas
citadas de conhecimento consolidado, ainda não conferidas no original —
o memorial de cálculo mostra essa distinção.
"""
from __future__ import annotations

REF: dict[str, dict] = {
 # ── fundamentos ───────────────────────────────────────────────────────
 "bruus2008": dict(txt="H. Bruus, Theoretical Microfluidics, Oxford University Press, 2008.", doi="", acervo=False),
 "squires2005": dict(txt="T. M. Squires, S. R. Quake, Microfluidics: Fluid physics at the nanoliter scale, Rev. Mod. Phys. 77, 977 (2005).", doi="10.1103/revmodphys.77.977", acervo=True),
 "mortensen2005": dict(txt="N. A. Mortensen, F. Okkels, H. Bruus, Reexamination of Hagen–Poiseuille flow: shape dependence of the hydraulic resistance in microchannels, Phys. Rev. E 71, 057301 (2005).", doi="10.1103/physreve.71.057301", acervo=True),
 "oh2012": dict(txt="K. W. Oh et al., Design of pressure-driven microfluidic networks using electric circuit analogy, Lab Chip 12, 515 (2012).", doi="10.1039/c2lc20799k", acervo=False),
 "takken2022": dict(txt="M. Takken, R. Wille, Simulation of pressure-driven and channel-based microfluidics on different abstract levels: a case study, Sensors 22, 5392 (2022).", doi="10.3390/s22145392", acervo=True),
 "durst2005": dict(txt="F. Durst, S. Ray, B. Ünsal, O. A. Bayoumi, The development lengths of laminar pipe and channel flows, J. Fluids Eng. 127, 1154 (2005).", doi="10.1115/1.2063088", acervo=False),
 "lashkaripour2021": dict(txt="A. Lashkaripour et al., Machine learning enables design automation of microfluidic flow-focusing droplet generation, Nat. Commun. 12, 25 (2021).", doi="10.1038/s41467-020-20284-z", acervo=True),
 "cho1991": dict(txt="Y. I. Cho, K. R. Kensey, Effects of the non-Newtonian viscosity of blood on flows in a diseased arterial vessel, Biorheology 28, 241 (1991).", doi="10.3233/BIR-1991-283-415", acervo=False),
 "sylgard184": dict(txt="Dow, SYLGARD™ 184 Silicone Elastomer — Technical Data Sheet (tempos de cura: 48 h a 25 °C, 35 min a 100 °C, 20 min a 125 °C, 10 min a 150 °C).", doi="", acervo=False),
 "lee2008": dict(txt="S. W. Lee, S. S. Lee, Shrinkage ratio of PDMS and its alignment method for the wafer level process, Microsyst. Technol. 14, 205 (2008).", doi="10.1007/s00542-007-0417-y", acervo=False),
 "white2006": dict(txt="F. M. White, Viscous Fluid Flow, 3rd ed., McGraw-Hill, 2006 (comprimento de entrada laminar).", doi="", acervo=False),
 # ── deformação / estrutura ───────────────────────────────────────────
 "christov2018": dict(txt="I. C. Christov, V. Cognet, T. C. Shidhore, H. A. Stone, Flow rate–pressure drop relation for deformable shallow microfluidic channels, J. Fluid Mech. 841, 267 (2018).", doi="10.1017/jfm.2018.30", acervo=True),
 "shidhore2017": dict(txt="T. C. Shidhore, I. C. Christov, Static response of deformable microchannels: a comparative modelling study, J. Phys.: Condens. Matter 30, 054002 (2018).", doi="10.1088/1361-648X/aaa226", acervo=True),
 "timoshenko1959": dict(txt="S. Timoshenko, S. Woinowsky-Krieger, Theory of Plates and Shells, 2nd ed., McGraw-Hill, 1959.", doi="", acervo=False),
 "johnston2014": dict(txt="I. D. Johnston et al., Mechanical characterization of bulk Sylgard 184 for microfluidics and microengineering, J. Micromech. Microeng. 24, 035017 (2014).", doi="10.1088/0960-1317/24/3/035017", acervo=True),
 "hui2002": dict(txt="C. Y. Hui, A. Jagota, Y. Y. Lin, E. J. Kramer, Constraints on microcontact printing imposed by stamp deformation, Langmuir 18, 1394 (2002).", doi="10.1021/la0113567", acervo=False),
 "delamarche1997": dict(txt="E. Delamarche et al., Stability of molded polydimethylsiloxane microstructures, Adv. Mater. 9, 741 (1997).", doi="10.1002/adma.19970090914", acervo=False),
 # ── materiais / colagem ──────────────────────────────────────────────
 "giri2022": dict(txt="K. Giri, C.-W. Tsao, Recent advances in thermoplastic microfluidic bonding, Micromachines 13, 486 (2022).", doi="10.3390/mi13030486", acervo=True),
 "juang2022": dict(txt="Y.-J. Juang, Y.-J. Chiu, Fabrication of polymer microfluidics: an overview, Polymers 14, 2028 (2022).", doi="10.3390/polym14102028", acervo=True),
 "su2020": dict(txt="R. Su et al., 3D printed self-supporting elastomeric structures for multifunctional microfluidics, Sci. Adv. 6, eabc9846 (2020).", doi="10.1126/sciadv.abc9846", acervo=True),
 "ahmed2022": dict(txt="I. Ahmed et al., Multi-resin masked stereolithography (MSLA) 3D printing for rapid and inexpensive prototyping of microfluidic chips, Biosensors 12, 652 (2022).", doi="10.3390/bios12080652", acervo=True),
 "ferraz2020": dict(txt="M. A. M. M. Ferraz et al., 3D printed mold leachates in PDMS microfluidic devices, Sci. Rep. 10, 994 (2020).", doi="10.1038/s41598-020-57816-y", acervo=True),
 "sonstevold2023": dict(txt="L. Sønstevold et al., Application of polymethylpentene, an oxygen permeable thermoplastic, for long-term on-a-chip cell culture, Micromachines 14, 532 (2023).", doi="10.3390/mi14030532", acervo=True),
 "lee2003": dict(txt="J. N. Lee, C. Park, G. M. Whitesides, Solvent compatibility of poly(dimethylsiloxane)-based microfluidic devices, Anal. Chem. 75, 6544 (2003).", doi="10.1021/ac0346712", acervo=False),
 "merkel2000": dict(txt="T. C. Merkel et al., Gas sorption, diffusion, and permeation in poly(dimethylsiloxane), J. Polym. Sci. B 38, 415 (2000).", doi="10.1002/(SICI)1099-0488(20000201)38:3<415::AID-POLB8>3.0.CO;2-Z", acervo=False),
 "kirby2004": dict(txt="B. J. Kirby, E. F. Hasselbrink, Zeta potential of microfluidic substrates: 2. Data for polymers, Electrophoresis 25, 203 (2004).", doi="10.1002/elps.200305755", acervo=False),
 "tsao2008": dict(txt="C.-W. Tsao, D. L. DeVoe, Bonding of thermoplastic polymer microfluidics, Microfluid. Nanofluid. 6, 1 (2009).", doi="10.1007/s10404-008-0361-x", acervo=False),
 "eddings2008": dict(txt="M. A. Eddings, M. A. Johnson, B. K. Gale, Determining the optimal PDMS–PDMS bonding technique for microfluidic devices, J. Micromech. Microeng. 18, 067001 (2008).", doi="10.1088/0960-1317/18/6/067001", acervo=False),
 "crc": dict(txt="W. M. Haynes (ed.), CRC Handbook of Chemistry and Physics, 97th ed., CRC Press, 2016 (propriedades de fluidos e gases).", doi="", acervo=False),
 "fabricante": dict(txt="Ficha técnica do fabricante (valor nominal; conferir no lote).", doi="", acervo=False),
 # ── multifásico ──────────────────────────────────────────────────────
 "garstecki2006": dict(txt="P. Garstecki, M. J. Fuerstman, H. A. Stone, G. M. Whitesides, Formation of droplets and bubbles in a microfluidic T-junction — scaling and mechanism of break-up, Lab Chip 6, 437 (2006).", doi="10.1039/b510841a", acervo=False),
 "demenech2008": dict(txt="M. De Menech, P. Garstecki, F. Jousse, H. A. Stone, Transition from squeezing to dripping in a microfluidic T-shaped junction, J. Fluid Mech. 595, 141 (2008).", doi="10.1017/s002211200700910x", acervo=False),
 "nekouei2017": dict(txt="M. Nekouei, S. A. Vanapalli, Volume-of-fluid simulations in microfluidic T-junction devices: influence of viscosity ratio on droplet size, Phys. Fluids 29, 032007 (2017).", doi="10.1063/1.4978801", acervo=True),
 "schindler2008": dict(txt="M. Schindler, A. Ajdari, Droplet traffic in microfluidic networks: a simple model for understanding and designing, Phys. Rev. Lett. 100, 044501 (2008).", doi="10.1103/PhysRevLett.100.044501", acervo=True),
 "deshpande2012": dict(txt="S. S. Deshpande, L. Anumolu, M. F. Trujillo, Evaluating the performance of the two-phase flow solver interFoam, Comput. Sci. Discov. 5, 014016 (2012).", doi="10.1088/1749-4699/5/1/014016", acervo=True),
 "fuerstman2007": dict(txt="M. J. Fuerstman et al., The pressure drop along rectangular microchannels containing bubbles, Lab Chip 7, 1479 (2007).", doi="10.1039/b706549c", acervo=False),
 "washburn1921": dict(txt="E. W. Washburn, The dynamics of capillary flow, Phys. Rev. 17, 273 (1921).", doi="10.1103/PhysRev.17.273", acervo=False),
 "olanrewaju2018": dict(txt="A. Olanrewaju et al., Capillary microfluidics in microchannels: from microfluidic networks to capillaric circuits, Lab Chip 18, 2323 (2018).", doi="10.1039/c8lc00458g", acervo=False),
 # ── transporte ───────────────────────────────────────────────────────
 "taylor1953": dict(txt="G. I. Taylor, Dispersion of soluble matter in solvent flowing slowly through a tube, Proc. R. Soc. A 219, 186 (1953); R. Aris, Proc. R. Soc. A 235, 67 (1956).", doi="10.1098/rspa.1953.0139", acervo=False),
 "samuel2025": dict(txt="C. J. Samuel et al., Taylor dispersion for coupled electroosmotic and pressure-driven flows in all time regimes, J. Fluid Mech. (2025).", doi="10.1017/jfm.2025.335", acervo=True),
 "stroock2002": dict(txt="A. D. Stroock et al., Chaotic mixer for microchannels, Science 295, 647 (2002).", doi="10.1126/science.1066238", acervo=False),
 "lobasov2017": dict(txt="A. S. Lobasov et al., Analyzing mixing quality in a T-shaped micromixer for different fluids properties through numerical simulation, Chem. Eng. Process. (2017).", doi="", acervo=True),
 # ── gases ────────────────────────────────────────────────────────────
 "arkilic1997": dict(txt="E. B. Arkilic, M. A. Schmidt, K. S. Breuer, Gaseous slip flow in long microchannels, J. Microelectromech. Syst. 6, 167 (1997).", doi="10.1109/84.585795", acervo=False),
 "karniadakis2005": dict(txt="G. Karniadakis, A. Beskok, N. Aluru, Microflows and Nanoflows, Springer, 2005 (regimes de Knudsen).", doi="", acervo=False),
 # ── eletrocinética / térmico ─────────────────────────────────────────
 "kirby2010": dict(txt="B. J. Kirby, Micro- and Nanoscale Fluid Mechanics: Transport in Microfluidic Devices, Cambridge University Press, 2010.", doi="", acervo=False),
 "erickson2003": dict(txt="D. Erickson, D. Sinton, D. Li, Joule heating and heat transfer in poly(dimethylsiloxane) microfluidic systems, Lab Chip 3, 141 (2003).", doi="10.1039/b306158b", acervo=False),
 "shah1978": dict(txt="R. K. Shah, A. L. London, Laminar Flow Forced Convection in Ducts, Academic Press, 1978.", doi="", acervo=False),
 # ── partículas ───────────────────────────────────────────────────────
 "dicarlo2009": dict(txt="D. Di Carlo, Inertial microfluidics, Lab Chip 9, 3038 (2009).", doi="10.1039/b912547g", acervo=False),
 "kuntaegowdanahalli2009": dict(txt="S. S. Kuntaegowdanahalli et al., Inertial microfluidics for continuous particle separation in spiral microchannels, Lab Chip 9, 2973 (2009).", doi="10.1039/b908271a", acervo=True),
 "mcgrath2014": dict(txt="J. McGrath, M. Jimenez, H. Bridle, Deterministic lateral displacement for particle separation: a review, Lab Chip 14, 4139 (2014) (regra de Davis, D_c = 1,4 G ε^0,48).", doi="10.1039/c4lc00939h", acervo=True),
 "huang2004": dict(txt="L. R. Huang, E. C. Cox, R. H. Austin, J. C. Sturm, Continuous particle separation through deterministic lateral displacement, Science 304, 987 (2004).", doi="10.1126/science.1094567", acervo=False),
 # ── fabricação ───────────────────────────────────────────────────────
 "jacobs1992": dict(txt="P. F. Jacobs, Rapid Prototyping & Manufacturing: Fundamentals of Stereolithography, SME, 1992 (curva de trabalho C_d = D_p ln(E/E_c)).", doi="", acervo=False),
 "gong2017": dict(txt="H. Gong, B. P. Bickham, A. T. Woolley, G. P. Nordin, Custom 3D printer and resin for 18 µm × 20 µm microfluidic flow channels, Lab Chip 17, 2899 (2017).", doi="10.1039/c7lc00644f", acervo=False),
 "emslie1958": dict(txt="A. G. Emslie, F. T. Bonner, L. G. Peck, Flow of a viscous liquid on a rotating disk, J. Appl. Phys. 29, 858 (1958); D. Meyerhofer, J. Appl. Phys. 49, 3993 (1978).", doi="10.1063/1.1723300", acervo=False),
 "madou2011": dict(txt="M. J. Madou, Fundamentals of Microfabrication and Nanotechnology, 3rd ed., CRC Press, 2011 (corrosão isotrópica, DRIE, litografia).", doi="", acervo=False),
 "snakenborg2004": dict(txt="D. Snakenborg, H. Klank, J. P. Kutter, Microstructure fabrication with a CO2 laser system, J. Micromech. Microeng. 14, 182 (2004).", doi="10.1088/0960-1317/14/2/003", acervo=False),
 "guckenberger2015": dict(txt="D. J. Guckenberger et al., Micromilling: a method for ultra-rapid prototyping of plastic microfluidic devices, Lab Chip 15, 2364 (2015).", doi="10.1039/c5lc00234f", acervo=False),
 "unger2000": dict(txt="M. A. Unger et al., Monolithic microfabricated valves and pumps by multilayer soft lithography, Science 288, 113 (2000).", doi="10.1126/science.288.5463.113", acervo=False),
 "sanka2019": dict(txt="R. Sanka et al., 3DμF — interactive design environment for continuous flow microfluidic devices, Sci. Rep. 9, 9166 (2019).", doi="10.1038/s41598-019-45623-z", acervo=True),
 "jeon2000": dict(txt="N. L. Jeon et al., Generation of solution and surface gradients using microfluidic systems, Langmuir 16, 8311 (2000).", doi="10.1021/la000600b", acervo=False),
 "kopp1998": dict(txt="M. U. Kopp, A. J. de Mello, A. Manz, Chemical amplification: continuous-flow PCR on a chip, Science 280, 1046 (1998).", doi="10.1126/science.280.5366.1046", acervo=False),
 # ── incerteza / numérico ─────────────────────────────────────────────
 "gum": dict(txt="JCGM 100:2008, Evaluation of measurement data — Guide to the expression of uncertainty in measurement (GUM).", doi="", acervo=True),
 "gum-mc": dict(txt="JCGM 101:2008, Supplement 1 to the GUM — Propagation of distributions using a Monte Carlo method.", doi="", acervo=True),
 "celik2008": dict(txt="I. B. Celik et al., Procedure for estimation and reporting of uncertainty due to discretization in CFD applications, J. Fluids Eng. 130, 078001 (2008).", doi="10.1115/1.2960953", acervo=False),
 "saltelli2010": dict(txt="A. Saltelli et al., Variance based sensitivity analysis of model output, Comput. Phys. Commun. 181, 259 (2010).", doi="10.1016/j.cpc.2009.09.018", acervo=False),
}


def citar(chave: str) -> str:
    r = REF[chave]
    return r["txt"] + (f" doi:{r['doi']}" if r["doi"] else "")
