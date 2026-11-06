#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <NPB3.3.1 serial cg.S executable>\n' "$0" >&2
    exit 2
fi
[[ "${NPB_VERSION:-}" == 3.3.1 && "${NPB_BENCHMARK:-}" == CG && "${NPB_CLASS:-}" == S ]] || {
    printf 'This smoke workflow requires NPB_VERSION=3.3.1 NPB_BENCHMARK=CG NPB_CLASS=S\n' >&2
    exit 2
}
root="${OUT_ROOT:-${PROJECT_DIR}/results-smoke}"
[[ ! -e "${root}" ]] || { printf 'Choose a new OUT_ROOT; path exists: %s\n' "${root}" >&2; exit 1; }
# set -e prevents stage 2 unless stage 1 passes exit, NPB and statistics checks.
OUT_ROOT="${root}/first" PREDICTORS=TSL64k bash "${SCRIPT_DIR}/run_npb_predictors.sh" "$1"
printf 'First predictor passed. Starting the three-predictor smoke comparison.\n'
OUT_ROOT="${root}/all" PREDICTORS='TSL64k LLBP LLBPX' bash "${SCRIPT_DIR}/run_npb_predictors.sh" "$1"
