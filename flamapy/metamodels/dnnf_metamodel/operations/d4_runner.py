import os
import re
import tempfile
from decimal import Decimal
from typing import Iterable

from flamapy.core.exceptions import FlamaException
from flamapy.metamodels.dnnf_metamodel.models import run_d4

# d4 prints the exact model count on a solution line, e.g. "s 1904"; the count is unbounded so
# it is parsed as an arbitrary-precision Python int.
_COUNT_LINE = re.compile(r'^s\s+(\d+)\s*$', re.MULTILINE)


def d4_model_count_with(dimacs_path: str, literals: Iterable[int]) -> int:
    """The count of the models of a DIMACS file in which ``literals`` are true."""
    with open(dimacs_path, encoding='utf-8') as dimacs:
        _, _, var_count, clause_count = dimacs.readline().split()
        clauses = dimacs.read()
    given = {f'{literal} 0' for literal in literals}
    lines = set(clauses.splitlines())
    if any(f'{-int(unit.split()[0])} 0' in lines for unit in given):
        return 0  # the file already says the opposite
    units = sorted(given - lines)
    handle, path = tempfile.mkstemp(suffix='.cnf', prefix='flamapy_dnnf_')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as dimacs:
            dimacs.write(f'p cnf {var_count} {int(clause_count) + len(units)}\n{clauses}')
            dimacs.writelines(f'{unit}\n' for unit in units)
        return d4_model_count(path)
    finally:
        os.remove(path)


def d4_model_count(dimacs_path: str) -> int:
    """Run d4 in exact model-counting mode over a DIMACS file and return the count."""
    output = run_d4(dimacs_path)
    match = _COUNT_LINE.search(output)
    if match is None:
        raise FlamaException(f'Could not parse a model count from d4 output:\n{output}')
    # int() refuses texts of more than 4,300 digits; Decimal reads any length, exactly.
    return int(Decimal(match.group(1)))
