"""Tests for the d-DNNF (d4) metamodel.

d4 is a native binary with no PyPI distribution, so these tests are skipped unless d4 is
available (on PATH or via FLAMAPY_D4_PATH). With FLAMAPY_REQUIRE_D4 set, as in the CI, they
run anyway, and fail if d4 is missing. When present, exact counts are checked against an
oracle brute-forced from fm_metamodel's solver-agnostic ClauseSet (no SAT plugin needed).
"""
import os
import shutil
import sys
import tempfile
from itertools import product

import pytest

from flamapy.core.exceptions import FlamaException
from flamapy.metamodels.configuration_metamodel.models.configuration import Configuration
from flamapy.metamodels.fm_metamodel.transformations import UVLReader
from flamapy.metamodels.fm_metamodel.models import FeatureModel, ClauseSet
from flamapy.metamodels.dnnf_metamodel.transformations import FmToDDNNF
from flamapy.metamodels.dnnf_metamodel.operations import (
    DDNNFConfigurationsNumber,
    DDNNFSatisfiable,
)


def _valid_configs(fm: FeatureModel) -> set:
    """The configurations, by brute-forcing the ClauseSet CNF (no SAT backend)."""
    clause_set = ClauseSet.from_feature_model(fm)
    name_of = {vid: name for name, vid in clause_set.variables.items()}
    var_ids = sorted({abs(lit) for clause in clause_set.clauses for lit in clause}
                     | set(clause_set.variables.values()))
    configs = set()
    for bits in product((False, True), repeat=len(var_ids)):
        assignment = dict(zip(var_ids, bits))
        if all(any((lit > 0) == assignment[abs(lit)] for lit in clause)
               for clause in clause_set.clauses):
            configs.add(frozenset(name_of[v] for v in var_ids if assignment[v] and v in name_of))
    return configs


def _exact_count(fm: FeatureModel) -> int:
    return len(_valid_configs(fm))

_USE_D4 = any((os.environ.get('FLAMAPY_REQUIRE_D4'), os.environ.get('FLAMAPY_D4_PATH'),
               shutil.which('d4')))
requires_d4 = pytest.mark.skipif(not _USE_D4, reason='the d4 compiler is not installed')

_UVL = """features
    Root {abstract}
        mandatory
            Base
        optional
            A
            B
            C
constraints
    A => B
    A | B
"""


def _fm(uvl):
    handle, path = tempfile.mkstemp(suffix='.uvl')
    try:
        with os.fdopen(handle, 'w') as file:
            file.write(uvl)
        return UVLReader(path).transform()
    finally:
        os.remove(path)


@requires_d4
def test_count_matches_sat():
    fm = _fm(_UVL)
    exact = _exact_count(fm)
    dnnf = DDNNFConfigurationsNumber().execute(FmToDDNNF(fm).transform()).get_result()
    assert dnnf == exact


@requires_d4
def test_satisfiable():
    assert DDNNFSatisfiable().execute(FmToDDNNF(_fm(_UVL)).transform()).get_result() is True


def test_transformation_writes_dimacs():
    """The DIMACS export does not need d4 and can always be checked."""
    model = FmToDDNNF(_fm(_UVL)).transform()
    assert os.path.exists(model.dimacs_path)
    with open(model.dimacs_path) as dimacs:
        header = dimacs.readline()
    assert header.startswith('p cnf ')
    assert model.var_count >= 5  # Root, Base, A, B, C


_TSEYTIN_UVL = """features
    Root {abstract}
        optional
            A
            B
            C
            D
            E
            F
constraints
    (A & B & C) | (D & E & F) | (B & E & F)
"""

# [1..2] over A, B, C (3 + 3 selections) times D optional: 12 configurations.
_GROUP_UVL = """features
    Root {abstract}
        [1..2]
            A
            B
            C
        optional
            D
"""


def test_tseytin_adds_variables_to_the_dimacs():
    """Without d4: the 'auto'/'tseytin' CNF written for d4 holds the auxiliary variables."""
    fm = _fm(_TSEYTIN_UVL)
    plain = FmToDDNNF(fm, cnf_method='distributive').transform()
    gated = FmToDDNNF(fm, cnf_method='tseytin').transform()
    assert gated.var_count > plain.var_count == 7  # Root and A-F


@requires_d4
def test_cnf_methods_agree():
    fm = _fm(_TSEYTIN_UVL)
    exact = _exact_count(fm)
    for method in ('distributive', 'tseytin', 'auto'):
        model = FmToDDNNF(fm, cnf_method=method).transform()
        assert DDNNFConfigurationsNumber().execute(model).get_result() == exact, method


@requires_d4
def test_group_cardinality():
    model = FmToDDNNF(_fm(_GROUP_UVL)).transform()
    assert DDNNFConfigurationsNumber().execute(model).get_result() == 12


def test_availability_follows_locate_d4(monkeypatch, tmp_path):
    import importlib  # noqa: PLC0415
    import flamapy.metamodels.dnnf_metamodel as plugin  # noqa: PLC0415
    monkeypatch.setenv('FLAMAPY_D4_PATH', str(tmp_path / 'missing-d4'))
    monkeypatch.setattr(shutil, 'which', lambda _name: None)
    assert importlib.reload(plugin).MANIFEST.available is False
    fake = tmp_path / 'd4'
    fake.write_text('#!/bin/sh\n')
    fake.chmod(0o755)
    monkeypatch.setenv('FLAMAPY_D4_PATH', str(fake))
    assert importlib.reload(plugin).MANIFEST.available is True
    monkeypatch.undo()
    importlib.reload(plugin)


# The encoder writes `A => A | B` as the tautology (-A, A, B) and `A => B | B` with a repeated
# literal; d4 aborts on both (flamapy/dnnf_metamodel#1).
_REDUNDANT_UVL = """features
    Root {abstract}
        optional
            A
            B
            C
constraints
    A => A | B
    A => B | B
"""


def _read_dimacs(path):
    with open(path) as dimacs:
        header = dimacs.readline().split()
        clauses = [[int(lit) for lit in line.split()[:-1]] for line in dimacs if line.strip()]
    return int(header[2]), int(header[3]), clauses


def _count_models(var_count, clauses):
    return sum(
        all(any((lit > 0) == bits[abs(lit) - 1] for lit in clause) for clause in clauses)
        for bits in product((False, True), repeat=var_count)
    )


@pytest.mark.parametrize('method', ['distributive', 'tseytin'])
def test_dimacs_has_no_repeated_literals_or_tautologies(method):
    """Without d4: the DIMACS handed to d4 is clean and has the same models as the encoding."""
    fm = _fm(_REDUNDANT_UVL)
    raw = [list(c) for c in ClauseSet.from_feature_model(fm, cnf_method=method).clauses]
    assert any(len(c) != len(set(c)) or any(-lit in c for lit in c) for c in raw)

    model = FmToDDNNF(fm, cnf_method=method).transform()
    var_count, clause_count, clauses = _read_dimacs(model.dimacs_path)
    assert clause_count == len(clauses)
    assert var_count == max(abs(lit) for c in raw for lit in c)
    for clause in clauses:
        assert len(clause) == len(set(clause))
        assert not any(-lit in clause for lit in clause)
    assert _count_models(var_count, clauses) == _count_models(var_count, raw)


@requires_d4
def test_count_with_redundant_clauses():
    fm = _fm(_REDUNDANT_UVL)
    model = FmToDDNNF(fm).transform()
    assert DDNNFConfigurationsNumber().execute(model).get_result() == _exact_count(fm)


# Counts by brute force and prints as d4 does. It refuses what d4 aborts on, and the options of
# the other version.
_FAKE_D4 = """#!{python}
import sys
from itertools import product
options = sys.argv[1:]
if options == ['--help']:
    sys.exit(print({help!r}))
path = options.pop({position})
assert options == {options}, options
with open(path) as dimacs:
    _, _, variables, count = dimacs.readline().split()
    clauses = [[int(x) for x in line.split()[:-1]] for line in dimacs if line.strip()]
assert int(count) == len(clauses) and all(len({{abs(x) for x in c}}) == len(c) for c in clauses)
print('s', sum(all(any((x > 0) == bits[abs(x) - 1] for x in c) for c in clauses)
               for bits in product((False, True), repeat=int(variables))))
print('c Final time: 0')
"""
_FAKE_VERSIONS = {
    'stand-in': {'help': 'USAGE: d4 <input-file> [options]', 'position': 0, 'options': ['-mc']},
    'stand-in v2': {'help': '-m [ --method ] arg', 'position': 1,
                    'options': ['--input', '--method', 'counting']},
}
no_scripts = pytest.mark.skipif(sys.platform == 'win32', reason='the stand-in for d4 is a script')


@pytest.fixture(params=[*(pytest.param(name, marks=no_scripts) for name in _FAKE_VERSIONS),
                        pytest.param('d4', marks=requires_d4)])
def d4(request, monkeypatch, tmp_path):
    if request.param in _FAKE_VERSIONS:
        fake = tmp_path / 'd4'
        fake.write_text(_FAKE_D4.format(python=sys.executable, **_FAKE_VERSIONS[request.param]),
                        encoding='utf-8')
        fake.chmod(0o755)
        monkeypatch.setenv('FLAMAPY_D4_PATH', str(fake))


@requires_d4
def test_compile_writes_the_ddnnf():
    model = FmToDDNNF(_fm(_UVL), compile=True).transform()
    with open(model.nnf_path, encoding='utf-8') as nnf:
        assert any(line.startswith('t ') for line in nnf)  # the node "true"


@no_scripts
def test_a_d4_that_stops_halfway_is_an_error(monkeypatch, tmp_path):
    """The Windows build of d4 2.3.2 can end with exit code 0 before writing its answer."""
    fake = tmp_path / 'd4'
    fake.write_text('#!/bin/sh\necho "c --method"\n')
    fake.chmod(0o755)
    monkeypatch.setenv('FLAMAPY_D4_PATH', str(fake))
    with pytest.raises(FlamaException, match='stopped before finishing'):
        FmToDDNNF(_fm(_UVL), compile=True).transform()


@no_scripts
def test_the_error_of_d4_is_shown(monkeypatch, tmp_path):
    fake = tmp_path / 'd4'
    fake.write_text('#!/bin/sh\necho "Library not loaded" >&2\nexit 3\n')
    fake.chmod(0o755)
    monkeypatch.setenv('FLAMAPY_D4_PATH', str(fake))
    with pytest.raises(FlamaException, match='exit code 3:\nLibrary not loaded'):
        DDNNFSatisfiable().execute(FmToDDNNF(_fm(_UVL)).transform())


@pytest.mark.parametrize('full', [False, True])
def test_count_from_a_partial_configuration(d4, full):
    fm = _fm(_GROUP_UVL)
    configs = _valid_configs(fm)
    model = FmToDDNNF(fm).transform()
    with open(model.dimacs_path, encoding='utf-8') as dimacs:
        before = dimacs.read()
    for elements in ({}, {'A': True}, {'A': False, 'D': True}, {'A': False, 'B': False},
                     {'A': True, 'B': True}, {'A': True, 'B': True, 'C': True}, {'Root': True},
                     {'Root': False}, {'Root': True, 'A': True}, {'Root': True, 'D': True},
                     {'Root': False, 'A': True}, {'A': False, 'B': False, 'C': False}):
        partial = Configuration(elements)
        partial.set_full(full)
        selected = {name for name, value in elements.items() if value}
        expected = sum(
            selected == config if full else
            all((name in config) == value for name, value in elements.items())
            for config in configs)
        operation = DDNNFConfigurationsNumber()
        operation.set_partial_configuration(partial)
        assert operation.execute(model).get_result() == expected, elements
    with open(model.dimacs_path, encoding='utf-8') as dimacs:
        assert dimacs.read() == before


def test_an_unknown_feature_in_the_partial_configuration():
    operation = DDNNFConfigurationsNumber()
    operation.set_partial_configuration(Configuration({'Z': True}))
    with pytest.raises(FlamaException, match='not in the model: Z'):
        operation.execute(FmToDDNNF(_fm(_UVL)).transform())


def test_a_count_of_more_digits_than_int_reads(monkeypatch):
    # Python's int() refuses texts of more than 4,300 digits
    from flamapy.metamodels.dnnf_metamodel.operations import d4_runner
    monkeypatch.setattr(d4_runner, 'run_d4', lambda path: f"c done\ns {'1' + '0' * 10_000}7\n")
    assert d4_runner.d4_model_count('model.cnf') == 10 ** 10_001 + 7
