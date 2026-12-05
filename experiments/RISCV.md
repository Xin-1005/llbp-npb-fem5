# RISC-V NPB smoke test on Ubuntu

Run one NPB executable with TSL64k on one RV64 O3 core in syscall emulation
(SE) mode. The build example uses NPB 3.3.1 serial CG Class S. The runner
uses the existing board, memory, caches, predictor definitions, and result validation.
It defaults to x86-64 when no ISA is specified. For RV64GC, the predictor
shifts PCs by one bit to preserve bit 1, which can vary with 16-bit
compressed instructions.

## 1. Build the pinned simulator

Start a fresh Bash session in the directory containing `experiments/`.
These commands target Ubuntu 22.04 on an x86-64 server. Use the build
parallelism allowed by your allocation.

```bash
set -euo pipefail
export PROJECT_DIR="$PWD"
test -f experiments/llbp_npb_se.py
sudo apt update
sudo apt install -y build-essential scons python3-dev git file wget m4 \
  pkg-config zlib1g-dev libprotobuf-dev protobuf-compiler libprotoc-dev \
  libgoogle-perftools-dev libboost-dev libhdf5-dev \
  gcc-riscv64-linux-gnu gfortran-riscv64-linux-gnu \
  binutils-riscv64-linux-gnu libc6-dev-riscv64-cross
```

If you have the patched checkout from the x86 workflow, build the additional
target in that checkout. Set `GEM5_DIR` and `LLBPX_DIR` to the same directories
you used for the x86 build if they differ from the defaults.

```bash
export GEM5_DIR="${GEM5_DIR:-$PROJECT_DIR/vendor/gem5}"
export LLBPX_DIR="${LLBPX_DIR:-$PROJECT_DIR/vendor/LLBP-X}"
test "$(git -C "$GEM5_DIR" rev-parse HEAD)" = 51759b538e1d1268acf3b3a09057be13b85a3c3e
test "$(git -C "$LLBPX_DIR" rev-parse HEAD)" = 68e1caec1c3d490ab4b7244b5b44dd41468d70a5
git -C "$GEM5_DIR" apply --reverse --check "$LLBPX_DIR/scripts/llbpx.patch"
for source in "$LLBPX_DIR"/gem5models/*; do
  cmp "$source" "$GEM5_DIR/src/cpu/pred/${source##*/}"
done
(cd "$GEM5_DIR" && scons build/RISCV/gem5.opt --ignore-style -j 2) \
  > "$PROJECT_DIR/gem5-riscv-build.log" 2>&1
```

For a fresh installation, use the setup script instead of the preceding build
block. Its destination directories must be absent.

```bash
cd "$PROJECT_DIR"
export VENDOR_DIR="$PROJECT_DIR/vendor-riscv"
export GEM5_DIR="$VENDOR_DIR/gem5"
export LLBPX_DIR="$VENDOR_DIR/LLBP-X"
GEM5_ISA=riscv BUILD_JOBS=2 bash experiments/setup_llbpx_gem5.sh \
  > gem5-riscv-build.log 2>&1
```

The pinned patch adds `llbp.cc` and the LLBP SimObjects to the common
`src/cpu/pred/SConscript`. LLBPX inherits LLBP's C++ implementation and
changes its Python parameters. TAGE-SC-L is registered in the same common
build. A successful build and the following checks establish availability
in the RV64 gem5 binary. These checks run no simulation.
[LLBP-X patch](https://github.com/dhschall/LLBP-X/blob/68e1caec1c3d490ab4b7244b5b44dd41468d70a5/scripts/llbpx.patch) · [Pinned predictor build rules](https://github.com/gem5/gem5/blob/51759b538e1d1268acf3b3a09057be13b85a3c3e/src/cpu/pred/SConscript)

```bash
cd "$PROJECT_DIR"
export GEM5_BIN="$GEM5_DIR/build/RISCV/gem5.opt"
TERM=dumb "$GEM5_BIN" --list-sim-objects > gem5-riscv-simobjects.txt
for model in RiscvO3CPU LLBP LLBPX TAGE_SC_L_64KB; do
  grep -E "^[[:space:]]*${model}[[:space:]]*$" gem5-riscv-simobjects.txt
done
```

## 2. Cross-build serial CG Class S

Use GNU Fortran and GNU C targeting RV64 Linux. `F77` and `FLINK` use
`riscv64-linux-gnu-gfortran`, and `CC` and `CLINK` use
`riscv64-linux-gnu-gcc`. Keep `UCC=gcc` because NPB runs its
`sys/setparams` utility on the build host. RV64GC with the LP64D ABI uses
scalar floating point. Static linking removes the dependency on a guest
dynamic loader while retaining Linux libc's startup syscalls.
[Ubuntu GNU Fortran cross package](https://packages.ubuntu.com/jammy/gfortran-riscv64-linux-gnu) · [NASA NPB](https://www.nas.nasa.gov/software/npb.html)

```bash
cd "$PROJECT_DIR"
mkdir -p workloads-riscv
test ! -e workloads-riscv/NPB3.3.1
wget -O workloads-riscv/NPB3.3.1.tar.gz \
  https://www.nas.nasa.gov/assets/nas/npb/NPB3.3.1.tar.gz
sha256sum workloads-riscv/NPB3.3.1.tar.gz > workloads-riscv/NPB3.3.1.tar.gz.sha256
tar -xzf workloads-riscv/NPB3.3.1.tar.gz -C workloads-riscv
cd workloads-riscv/NPB3.3.1/NPB3.3-SER

cat > config/make.def <<'EOF'
F77 = riscv64-linux-gnu-gfortran
FLINK = riscv64-linux-gnu-gfortran
F_LIB =
F_INC =
FFLAGS = -O2 -std=legacy -march=rv64gc -mabi=lp64d -fno-pie
FLINKFLAGS = -march=rv64gc -mabi=lp64d -static -no-pie
CC = riscv64-linux-gnu-gcc
CLINK = riscv64-linux-gnu-gcc
C_LIB = -lm
C_INC =
CFLAGS = -O2 -march=rv64gc -mabi=lp64d -fno-pie
CLINKFLAGS = -march=rv64gc -mabi=lp64d -static -no-pie
UCC = gcc
BINDIR = ../bin
RAND = randdp
WTIME = wtime.c
EOF

make cg CLASS=S > cg-build.log 2>&1
export NPB_BINARY="$PWD/bin/cg.S.x"
dpkg-query -W gcc-riscv64-linux-gnu gfortran-riscv64-linux-gnu libc6-riscv64-cross
file "$NPB_BINARY"
riscv64-linux-gnu-readelf -h "$NPB_BINARY"
riscv64-linux-gnu-readelf -A "$NPB_BINARY"
riscv64-linux-gnu-readelf -l "$NPB_BINARY" > cg-program-headers.txt
if grep -qw INTERP cg-program-headers.txt; then
  printf 'Expected a static executable\n' >&2
  exit 1
fi
export NPB_BENCHMARK=CG NPB_CLASS=S NPB_VERSION=3.3.1
export NPB_COMPILER="$(riscv64-linux-gnu-gfortran -dumpfullversion -dumpversion) (riscv64-linux-gnu-gfortran)"
export NPB_FLAGS='Fortran -O2 -std=legacy -march=rv64gc -mabi=lp64d -fno-pie; C -O2 -march=rv64gc -mabi=lp64d -fno-pie; link -march=rv64gc -mabi=lp64d -static -no-pie; RAND=randdp'
```

## 3. Run the single-predictor smoke test

```bash
cd "$PROJECT_DIR"
export OUT_ROOT="$PROJECT_DIR/results-smoke-riscv"
GEM5_DEBUG_FLAGS=SyscallAll \
  bash experiments/smoke_test_npb_riscv.sh "$NPB_BINARY"
run="$OUT_ROOT/$(basename -- "$NPB_BINARY")/TSL64k"
cat "$run/gem5.status" "$run/exit.json"
cat "$run/npb.stdout"
cat "$OUT_ROOT/summary.csv"
```

The wrapper fixes the target to RV64 and invokes only TSL64k. Export
`NPB_BENCHMARK`, `NPB_CLASS`, `NPB_VERSION`, `NPB_COMPILER`, and `NPB_FLAGS`
for the executable you pass. For example, set `NPB_BENCHMARK=IS` and
`NPB_CLASS=S` for `is.S.x`, with the version, compiler, and flags from its build.
An accepted run has zero host and simulated exit codes, the expected simulated
exit cause, matching NPB benchmark, class, and version, successful verification,
and the required final statistics.
Use a new `OUT_ROOT` on retry so failed runs retain their logs. Keep the build
log, executable hash, and run directory as evidence before attempting a matrix.

## RV64 SE compatibility

The pinned RV64 table handles the core syscalls needed for file I/O, timing,
memory allocation, and exit, including `read`, `write`, `fstat`,
`gettimeofday`, `clock_gettime`, `brk`, `mmap`, and `exit_group`.
The pin also handles `riscv_hwprobe` and returns `-ENOSYS` for `rseq`.
It ignores `set_robust_list` with a warning and treats `mprotect` as a no-op.
A libc that calls `statx` (number 291, absent from the RV64 table) or
`faccessat2` (number 439, listed without a handler) can hit a fatal error.
[Pinned RV64 syscall table](https://github.com/gem5/gem5/blob/51759b538e1d1268acf3b3a09057be13b85a3c3e/src/arch/riscv/linux/se_workload.cc) · [Default syscall handler](https://github.com/gem5/gem5/blob/51759b538e1d1268acf3b3a09057be13b85a3c3e/src/sim/syscall_emul.cc)

For a failed run, inspect the last syscall trace and any fatal or panic
message in `gem5.stdout` and `gem5.stderr`. An `rseq` warning can be
compatible with a successful run. Let the exit, NPB verification, and
stats checks decide whether the smoke test passed.
