# LLBP / LLBP-X / TAGE-SC-L: Linux NPB smoke test

For the single-run RV64 smoke test, see [RISC-V on Ubuntu](RISCV.md).

This workflow tests **one benchmark**, first with one predictor and then with
all three. It does not launch the three-benchmark × three-predictor study.
No benchmark results have been collected or reproduced by preparing these scripts.

## Fixed smoke workload

| Setting | Value |
|---|---|
| Source | NASA NPB **3.3.1**, `NPB3.3-SER` reference serial suite |
| Benchmark | **CG**, conjugate gradient |
| Class | **S**, compiled defaults; no input overrides |
| Compiler | Ubuntu GNU `gfortran`; exact installed version recorded below |
| Fortran flags | `-O2 -std=legacy -march=x86-64 -mtune=generic -fno-pie` |
| C support-code flags | `-O2 -march=x86-64 -mtune=generic -fno-pie` |
| Link flags | `-static -no-pie` |
| Random generator | `randdp` |
| Execution | Linux x86-64 ELF, serial, no MPI/OpenMP runtime |

The [NASA release page](https://www.nas.nasa.gov/software/npb.html) supplies
3.3.1 with a separate serial suite and defines class S for small tests. The
archive's `sys/setparams.c` embeds version `3.3.1`; its serial executable name
is `cg.S.x`. Newer NPB releases have different build instructions.

The gem5 setup pins `51759b538e1d1268acf3b3a09057be13b85a3c3e` and the
[LLBP-X artifact](https://github.com/dhschall/LLBP-X) pins
`68e1caec1c3d490ab4b7244b5b44dd41468d70a5`. It copies the models, applies
the artifact patch, and builds **X86/gem5.opt**. The official example supports
x86 and sets `instShiftAmt=0`, as this harness does. The pinned gem5 source
uses C++17 and lists GCC 11–14.2 as its supported GCC range. Ubuntu 22.04/24.04
provide suitable toolchains; use the versions installed on your server and
retain the build logs. These pins do not establish that NPB has run successfully.

## Ubuntu commands

Run these blocks in Bash, in order, stopping on any error. First enter the
uploaded project directory (the directory containing `experiments/`). If your
school server does not grant sudo, ask its administrator to provide the listed
packages or use the school's existing toolchain/modules.

```bash
set -euo pipefail
export PROJECT_DIR="$PWD"
test -f "$PROJECT_DIR/experiments/llbp_npb_se.py"

sudo apt update
sudo apt install -y build-essential gfortran binutils scons python3-dev git \
  pre-commit zlib1g zlib1g-dev libprotobuf-dev protobuf-compiler libprotoc-dev \
  libgoogle-perftools-dev libboost-all-dev libhdf5-serial-dev python3-pydot \
  python3-venv python3-tk mypy m4 libcapstone-dev libpng-dev libelf-dev \
  pkg-config wget cmake doxygen clang-format

# Check the transferred scripts: each file must contain zero CR characters.
python3 - <<'PY'
from pathlib import Path
for path in Path('experiments').rglob('*.sh'):
    assert b'\r' not in path.read_bytes(), f'CRLF transfer detected: {path}'
PY
for script in experiments/*.sh; do bash -n "$script"; done
python3 -B -m unittest discover -s experiments -p 'test_*.py' -v

# Use only the build parallelism allowed by your school allocation.
# Fresh vendor destinations are required; existing clones are never overwritten.
BUILD_JOBS=2 bash experiments/setup_llbpx_gem5.sh > gem5-build.log 2>&1
```

Download and build only serial CG class S in a fresh directory. Static linking
avoids dependency on the server's dynamic loader/library paths. It does not
guarantee that every instruction or syscall is supported by gem5; the smoke
run is the compatibility check. Do not substitute `-march=native` or `-fopenmp`.

```bash
cd "$PROJECT_DIR"
mkdir -p workloads
test ! -e workloads/NPB3.3.1
wget -O workloads/NPB3.3.1.tar.gz \
  https://www.nas.nasa.gov/assets/npb/NPB3.3.1.tar.gz
sha256sum workloads/NPB3.3.1.tar.gz > workloads/NPB3.3.1.tar.gz.sha256
tar -xzf workloads/NPB3.3.1.tar.gz -C workloads
cd workloads/NPB3.3.1/NPB3.3-SER

cat > config/make.def <<'EOF'
F77 = gfortran
FLINK = gfortran
F_LIB =
F_INC =
FFLAGS = -O2 -std=legacy -march=x86-64 -mtune=generic -fno-pie
FLINKFLAGS = -static -no-pie
CC = gcc
CLINK = gcc
C_LIB = -lm
C_INC =
CFLAGS = -O2 -march=x86-64 -mtune=generic -fno-pie
CLINKFLAGS = -static -no-pie
UCC = gcc
BINDIR = ../bin
RAND = randdp
WTIME = wtime.c
EOF
make cg CLASS=S > cg-build.log 2>&1
export NPB_BINARY="$PWD/bin/cg.S.x"
file "$NPB_BINARY"
readelf -h "$NPB_BINARY"
readelf -l "$NPB_BINARY"  # static executable should have no INTERP segment

export NPB_VERSION=3.3.1
export NPB_BENCHMARK=CG
export NPB_CLASS=S
export NPB_COMPILER="$(gfortran --version | head -n 1)"
export NPB_FLAGS='Fortran: -O2 -std=legacy -march=x86-64 -mtune=generic -fno-pie; C: -O2 -march=x86-64 -mtune=generic -fno-pie; link: -static -no-pie; RAND=randdp'
cd "$PROJECT_DIR"

# Four small runs: TSL64k first, then a fresh TSL64k/LLBP/LLBPX comparison.
# Stage 2 starts only after stage 1 passes completion AND statistics validation.
OUT_ROOT="$PROJECT_DIR/results-smoke" \
  bash experiments/smoke_test_npb.sh "$NPB_BINARY"
cat results-smoke/first/summary.csv
cat results-smoke/all/summary.csv
```

Choose a new `OUT_ROOT` for each attempt; the smoke wrapper refuses an existing
root. Failed run directories and logs are retained for diagnosis. Keep the NPB
archive checksum, `config/make.def`, `CG/npbparams.h`, and both build logs with
your results. The downloaded checksum records provenance; it is not an
independently authenticated NASA checksum.

To run **only the first predictor** manually with the same exported metadata:

```bash
OUT_ROOT="$PROJECT_DIR/results-first-only" PREDICTORS=TSL64k \
  bash experiments/run_npb_predictors.sh "$NPB_BINARY"
```

The runner now takes exactly one executable. `PREDICTORS` defaults to `TSL64k`;
the explicit list `TSL64k LLBP LLBPX` enables the three-predictor stage.
`GEM5_DIR`, `GEM5_BIN`, `LLBPX_DIR`, and `CONFIG` can override defaults. Keep
`GEM5_DIR` consistent with the binary because it supplies revision/diff records.

## Acceptance and saved evidence

Before launching, the runner checks the executable's ELF64 header, little-endian
encoding, x86-64 machine type, and executable/PIE type. Each run uses a fresh,
empty working directory with no input overrides; the simulated environment is
explicitly `LC_ALL=C`. Metadata variables are required and recorded, not inferred
from a filename. Benchmark, class, and version are checked against NPB output.

Each output directory contains:

- `gem5.stdout`, `gem5.stderr`: simulator console output and warnings.
- `npb.stdout`, `npb.stderr`: simulated benchmark output.
- `gem5.status`: host process return status.
- `exit.json`: simulated exit cause, code, and tick from the pinned Simulator API.
- `metadata.json`: declared workload/build details and binary SHA-256.
- `manifest.txt`, `gem5.patch`, `config.ini`, `stats.txt`: source/configuration evidence.
  The patch records tracked gem5 differences; the artifact revision identifies
  the copied model sources, which may be untracked in gem5.

Acceptance requires host status zero, simulated code zero, exit cause
`exiting with last active thread context`, matching `<benchmark> Benchmark
Completed.`, matching version/class, and `Verification = SUCCESSFUL`.
Failed verification, unexpected exits, missing files/counters, invalid values,
and an incomplete final statistics block stop the workflow. The standalone
summarizer rechecks exit and benchmark evidence before creating `summary.csv`.
An interrupted run without `exit.json` is rejected.

All runs use one X86 O3 core at 3 GHz, 32 KiB L1I/L1D, 1 MiB private L2,
and 1 GiB dual-channel DDR4-2400. Measurement covers the whole executable,
including initialization and verification; there is no warmup/ROI reset.
SE emulates syscalls and does not model kernel execution.

## Statistics schema

For thread 0 of the one simulated CPU:

| CSV field | Counter |
|---|---|
| `overall_branch_mispredictions` | `branchPred.mispredicted_0::total` (or sum of branch categories once) |
| `predictor_attributed_mispredictions` | `branchPred.mispredictDueToPredictor_0::total` |
| `direct_cond_predictor_mispredictions` | `branchPred.mispredictDueToPredictor_0::DirectCond` |
| `instructions` | `simInsts`, architectural instructions, not `simOps` |
| `ipc`, `cpi` | CPU-level `ipc`, `cpi`, excluding thread-level duplicates |

Each corresponding MPKI field uses `count * 1000 / simInsts` from the same
final complete statistics block. `overall_branch_mpki` includes BTB-related
misses. `predictor_attributed_mpki` covers all branch types assigned to the
predictor bucket. `direct_cond_predictor_mpki` uses precisely the counter selected
by the artifact's `scripts/run_all_gem5.sh`. That bucket excludes misses classified
as taken branches with a BTB miss; it is not a pure direction-error count.

The misleading `conditional_mispredictions`/`condIncorrect` field is removed:
the pinned implementation increments `condIncorrect` for all committed branch
mispredictions. CPU IPC/CPI use committed architectural instructions and CPU
cycles. Inspect actual `stats.txt`/`config.ini` before interpreting results.

This is the artifact's patched gem5 baseline. `TSL64k` maps to
`TAGE_SC_L_64KB(tage=TAGE_SC_L_TAGE_64KB())`; LLBP and LLBPX use
`TAGE_SC_L_64KB(tage=LLBP_TAGE_64KB())` as their base. A successful class-S
smoke test establishes basic workflow operation, not representative predictor
performance or reproduction of the paper.
