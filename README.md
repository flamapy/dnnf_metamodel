# flamapy-dnnf

`flamapy-dnnf` is a [flamapy](https://flamapy.github.io) plugin for **exact** analysis of feature
models via **d-DNNF knowledge compilation**, using the [d4](https://github.com/practical-kc/d4v2) compiler.

d-DNNF (deterministic Decomposable Negation Normal Form) is a highly succinct compilation target
that supports exact, polytime model counting. It complements the ecosystem:

- `flamapy-bdd` — OBDD; exact, but can blow up on large models.
- `flamapy-sdd` — SDD; exact, more succinct than OBDD, pure-Python (PySDD).
- `flamapy-sharpsat` — ApproxMC; **approximate** count for very large models.
- `flamapy-dnnf` — d4/d-DNNF; **exact** count that scales to large industrial models.

## Requirements

d4 is a native C++ program with **no PyPI package**, so it is installed separately:

1. Download the zip for your system from the
   [releases of d4 v2](https://github.com/practical-kc/d4v2/releases) (Linux, macOS and Windows)
   and extract it. Keep its folders together: `bin/d4` needs the libraries in `lib`, and the
   plugin tells the system where they are.
2. Point `FLAMAPY_D4_PATH` at the program, or have `d4` on your `PATH`.

```
pip install flamapy-dnnf
export FLAMAPY_D4_PATH=/path/to/bin/d4   # Windows: set it to ...\bin\d4.exe
```

macOS may block programs downloaded with a browser. `xattr -dr com.apple.quarantine <folder>`,
with the extracted folder, allows it.

On Windows the plugin turns off the partitioning step of d4, which makes its 2.3.2 build stop
halfway. The answers are the same, but some models take much longer.

The [original d4](https://github.com/crillab/d4) works too, and the plugin recognises which one is
installed. It has to be compiled, and it includes PaToH, a library that is free only for
non-commercial research use.

## Operations

| Operation | Class |
|---|---|
| Exact number of configurations | `DDNNFConfigurationsNumber` |
| Satisfiable (non-void) | `DDNNFSatisfiable` |

## Usage

```python
from flamapy.metamodels.fm_metamodel.transformations import UVLReader
from flamapy.metamodels.dnnf_metamodel.transformations import FmToDDNNF
from flamapy.metamodels.dnnf_metamodel.operations import DDNNFConfigurationsNumber

fm = UVLReader('model.uvl').transform()
dnnf_model = FmToDDNNF(fm).transform()          # add compile=True to also dump the d-DNNF file
count = DDNNFConfigurationsNumber().execute(dnnf_model).get_result()
```

## License

LGPL-3.0-or-later.
