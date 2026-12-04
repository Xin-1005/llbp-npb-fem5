#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <RV64 NPB3.3.1 serial cg.S.x>\n' "$0" >&2
    exit 2
fi

GEM5_ISA=riscv PREDICTORS=TSL64k \
    NPB_VERSION=3.3.1 NPB_BENCHMARK=CG NPB_CLASS=S \
    OUT_ROOT="${OUT_ROOT:-${SCRIPT_DIR}/../results-smoke-riscv}" \
    bash "${SCRIPT_DIR}/run_npb_predictors.sh" "$1"
