import functools
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from flamapy.core.models import VariabilityModel
from flamapy.core.exceptions import FlamaException


def locate_d4() -> str:
    """Return the path to the d4 compiler binary.

    Resolved from the ``FLAMAPY_D4_PATH`` environment variable, or ``d4`` on ``PATH``. d4 is a
    native C++ binary with no PyPI distribution, so it must be installed separately: either
    version 2 (https://github.com/practical-kc/d4v2, with prebuilt binaries) or the original
    (https://github.com/crillab/d4).
    """
    candidate = os.environ.get('FLAMAPY_D4_PATH') or shutil.which('d4')
    if not candidate or not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
        raise FlamaException(
            'The d4 compiler was not found (or is not executable). Download d4 '
            '(https://github.com/practical-kc/d4v2/releases) and '
            'expose it as "d4" on PATH or via the FLAMAPY_D4_PATH environment variable.'
        )
    return candidate


def _d4_environment(d4: str) -> dict[str, str]:
    """The environment to run d4 in. The prebuilt d4 v2 comes as ``bin/d4`` and its libraries in
    ``lib``, which the system only finds through a variable (on Windows they are in ``bin``)."""
    environment = dict(os.environ)
    libraries = Path(d4).resolve().parent.parent / 'lib'
    if sys.platform != 'win32' and any(libraries.glob('libmtkahypar*')):
        name = 'DYLD_LIBRARY_PATH' if sys.platform == 'darwin' else 'LD_LIBRARY_PATH'
        environment[name] = os.pathsep.join(filter(None, (str(libraries), os.environ.get(name))))
    return environment


@functools.lru_cache(maxsize=None)
def _is_d4_v2(d4: str) -> bool:
    """Whether this d4 takes the options of version 2 (``--method``), as its help says."""
    completed = subprocess.run([d4, '--help'], check=False, capture_output=True, text=True,
                               env=_d4_environment(d4))
    return '--method' in completed.stdout + completed.stderr


def run_d4(dimacs_path: str, nnf_path: Optional[str] = None) -> str:
    """Run d4 on a DIMACS file and return what it prints: it counts the models or, given
    ``nnf_path``, writes the compiled d-DNNF there."""
    d4 = locate_d4()
    version_2 = _is_d4_v2(d4)
    if version_2:
        arguments = ['--input', dimacs_path, '--method']
        arguments += ['counting'] if nnf_path is None else [
            'ddnnf-compiler', '--dump-ddnnf', nnf_path]
        if sys.platform == 'win32':
            # The Windows build of 2.3.2 stops, without an error, when it partitions the formula.
            # The answers are the same without partitioning, but some models take much longer.
            arguments += ['--partitioning-heuristic', 'none']
    else:
        arguments = [dimacs_path]
        arguments += ['-mc'] if nnf_path is None else ['-dDNNF', f'-out={nnf_path}']
    completed = subprocess.run([d4, *arguments], check=False, capture_output=True, text=True,
                               env=_d4_environment(d4))
    if completed.returncode != 0:
        raise FlamaException(f'd4 ({d4}) failed with exit code {completed.returncode}:\n'
                             f'{completed.stderr.strip() or completed.stdout.strip()}')
    if version_2 and 'Final time' not in completed.stdout:  # its last line
        raise FlamaException(f'd4 ({d4}) stopped before finishing:\n{completed.stdout.strip()}')
    return completed.stdout


class DDNNFModel(VariabilityModel):
    """A d-DNNF (deterministic Decomposable Negation Normal Form) view of a feature model.

    The model keeps the CNF (as DIMACS) produced from the feature model; exact queries are
    answered by the external d4 compiler, which compiles the CNF to d-DNNF internally. The
    compiled d-DNNF artifact can optionally be dumped to ``nnf_path``.
    """

    @staticmethod
    def get_extension() -> str:
        return 'dnnf'

    def __init__(self) -> None:
        self.dimacs_path: str = ''             # path to the CNF in DIMACS format
        self.nnf_path: Optional[str] = None    # optional compiled d-DNNF artifact
        self.var_count: int = 0
        self.variables: dict[str, int] = {}    # feature name -> DIMACS variable index
        self.features: dict[int, str] = {}     # DIMACS variable index -> feature name
        self.original_model: Optional[VariabilityModel] = None

    def feature_variables(self) -> list[int]:
        return list(self.features.keys())
