"""Testes: validação física, exemplos, exportação e persistência."""
import json

import pytest

from fluxo_studio.exemplos import EXEMPLOS
from fluxo_studio.geometria import exportar
from fluxo_studio.geometria.montagem import Chip
from fluxo_studio.nucleo.analise import analisar
from fluxo_studio.validacao.casos import CASOS


@pytest.mark.parametrize("nome,ref,tol,f", CASOS, ids=[c[0][:50] for c in CASOS])
def test_caso_validacao(nome, ref, tol, f):
    obtido, esperado = f()
    assert abs(float(obtido) - float(esperado)) <= tol * (abs(float(esperado)) or 1.0)


@pytest.mark.parametrize("nome", list(EXEMPLOS))
def test_exemplo_resolve_sem_erro(nome):
    R = analisar(EXEMPLOS[nome][1](), n_mc=50)
    assert not R.problemas
    assert R.res.convergiu
    assert not [v for v in R.violacoes if v.status == "erro"], [v.texto for v in R.violacoes if v.status == "erro"]


def test_json_ida_e_volta():
    c = EXEMPLOS["Gerador de gotas em T"][1]()
    c2 = Chip.de_json(c.para_json())
    assert json.loads(c2.para_json()) == json.loads(c.para_json())


def test_exportacoes(tmp_path):
    c = EXEMPLOS["Misturador espinha de peixe"][1]()
    assert exportar.svg(c).startswith("<svg")
    p = exportar.dxf(c, tmp_path / "x.dxf")
    assert "FLUIDO" in p.read_text() and "SULCOS" in p.read_text()
    assert "linear_extrude" in exportar.scad(c, "molde")


def test_refluxo_detectado():
    c = EXEMPLOS["Gerador de gotas em T"][1]()
    c.inst("P1").params["valor"] = 1.0           # óleo a 1 kPa contra água por seringa
    R = analisar(c, n_mc=0)
    regras = {v.regra for v in R.violacoes if v.status == "erro"}
    assert regras & {"Refluxo", "Regime de fases"} or any(a.titulo == "Refluxo" for a in R.achados["T1"])


def test_incerteza_altura_domina_canal_simples():
    from fluxo_studio.fisica import hidraulica as hid
    from fluxo_studio.nucleo.incerteza import Entrada, Incerto
    w, h = Entrada("w", 100e-6, 1e-6), Entrada("h", 50e-6, 1e-6)
    R = hid.R_retangular(1e-3, Incerto.de(w), Incerto.de(h), 1e-2)
    assert R.orcamento()[0][0].nome == "h"   # R ∝ h⁻³: a altura domina
