#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
GEM5_DIR="${GEM5_DIR:-${PROJECT_DIR}/vendor/gem5}"
LLBPX_DIR="${LLBPX_DIR:-${PROJECT_DIR}/vendor/LLBP-X}"
GEM5_ISA="${GEM5_ISA:-x86}"
config_isa=()
case "${GEM5_ISA}" in
    x86) cpu_isa=x86 ;;
    riscv) cpu_isa=RV64; config_isa=(--isa riscv) ;;
    *) printf 'Expected GEM5_ISA=x86 or GEM5_ISA=riscv\n' >&2; exit 2 ;;
esac
GEM5_BIN="${GEM5_BIN:-${GEM5_DIR}/build/${GEM5_ISA^^}/gem5.opt}"
debug_args=()
if [[ -n "${GEM5_DEBUG_FLAGS:-}" ]]; then
    debug_args=(--debug-flags="${GEM5_DEBUG_FLAGS}")
fi
CONFIG="${CONFIG:-${SCRIPT_DIR}/llbp_npb_se.py}"
OUT_ROOT="${OUT_ROOT:-${PROJECT_DIR}/results-npb}"

if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <one NPB executable>\n' "$0" >&2
    exit 2
fi
for command in python3 realpath sha256sum git; do
    command -v "${command}" >/dev/null || { printf 'Missing command: %s\n' "${command}" >&2; exit 1; }
done
for variable in NPB_VERSION NPB_BENCHMARK NPB_CLASS NPB_COMPILER NPB_FLAGS; do
    if [[ -z "${!variable:-}" ]]; then
        printf 'Set and export %s; see experiments/README.md\n' "${variable}" >&2
        exit 2
    fi
done
if [[ ! "${NPB_BENCHMARK}" =~ ^[A-Za-z][A-Za-z0-9_-]*$ || ! "${NPB_CLASS}" =~ ^[SWABCDEF]$ ]]; then
    printf 'Invalid NPB benchmark or class metadata\n' >&2
    exit 2
fi
binary="$(realpath -- "$1")"
GEM5_BIN="$(realpath -- "${GEM5_BIN}")"
CONFIG="$(realpath -- "${CONFIG}")"
[[ -f "${binary}" && -x "${binary}" && -x "${GEM5_BIN}" && -f "${CONFIG}" ]] || {
    printf 'Missing/non-executable workload, gem5, or configuration\n' >&2; exit 1;
}
python3 "${SCRIPT_DIR}/validate_npb_run.py" elf "${binary}" --isa "${GEM5_ISA}"
read -r -a predictors <<< "${PREDICTORS:-TSL64k}"
declare -A seen=()
for predictor in "${predictors[@]}"; do
    case "${predictor}" in LLBP|LLBPX|TSL64k) ;; *) printf 'Invalid predictor: %s\n' "${predictor}" >&2; exit 2 ;; esac
    [[ -z "${seen[${predictor}]:-}" ]] || { printf 'Duplicate predictor\n' >&2; exit 2; }
    seen["${predictor}"]=1
done
[[ "${#predictors[@]}" -gt 0 ]] || exit 2
benchmark="$(basename -- "${binary}")"
mkdir -p -- "${OUT_ROOT}"
OUT_ROOT="$(realpath -- "${OUT_ROOT}")"
# Preflight the entire requested set before starting any simulation.
for predictor in "${predictors[@]}"; do
    [[ ! -e "${OUT_ROOT}/${benchmark}/${predictor}" ]] || {
        printf 'Run directory already exists: %s/%s/%s\n' "${OUT_ROOT}" "${benchmark}" "${predictor}" >&2; exit 1;
    }
done

for predictor in "${predictors[@]}"; do
    run_dir="${OUT_ROOT}/${benchmark}/${predictor}"
    mkdir -p -- "${run_dir}/work"
    python3 "${SCRIPT_DIR}/validate_npb_run.py" metadata "${run_dir}/metadata.json" \
        --binary "${binary}" --predictor "${predictor}"
    {
        printf 'gem5_revision=%s\n' "$(git -C "${GEM5_DIR}" rev-parse HEAD 2>/dev/null || printf unknown)"
        printf 'llbpx_revision=%s\n' "$(git -C "${LLBPX_DIR}" rev-parse HEAD 2>/dev/null || printf unknown)"
        printf 'config_sha256=%s\n' "$(sha256sum -- "${CONFIG}" | awk '{print $1}')"
        printf 'cpu=one %s O3 core at 3GHz\nmemory=DualChannelDDR4_2400, 1GiB\n' "${cpu_isa}"
        printf 'caches=L1I 32KiB; L1D 32KiB; private L2 1MiB\n'
        printf 'measurement=whole executable; default inputs; fresh empty working directory\n'
    } > "${run_dir}/manifest.txt"
    git -C "${GEM5_DIR}" diff --binary HEAD > "${run_dir}/gem5.patch"
    printf 'Running %s with %s; logs: %s\n' "${benchmark}" "${predictor}" "${run_dir}"
    status=0
    (
        cd -- "${run_dir}/work"
        "${GEM5_BIN}" --outdir="${run_dir}" "${debug_args[@]}" "${CONFIG}" \
            --binary "${binary}" --bp "${predictor}" "${config_isa[@]}"
    ) > "${run_dir}/gem5.stdout" 2> "${run_dir}/gem5.stderr" || status=$?
    printf '%s\n' "${status}" > "${run_dir}/gem5.status"
    python3 "${SCRIPT_DIR}/validate_npb_run.py" run "${run_dir}"
    python3 "${SCRIPT_DIR}/summarize_llbp_stats.py" --check-run "${run_dir}"
done

python3 "${SCRIPT_DIR}/summarize_llbp_stats.py" "${OUT_ROOT}"
printf 'Validated runs and summary: %s\n' "${OUT_ROOT}"
