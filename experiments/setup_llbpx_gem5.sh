#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
VENDOR_DIR="${VENDOR_DIR:-${PROJECT_DIR}/vendor}"
LLBPX_DIR="${LLBPX_DIR:-${VENDOR_DIR}/LLBP-X}"
GEM5_DIR="${GEM5_DIR:-${VENDOR_DIR}/gem5}"
GEM5_ISA="${GEM5_ISA:-x86}"
case "${GEM5_ISA}" in
    x86|riscv) ;;
    *) printf 'Expected GEM5_ISA=x86 or GEM5_ISA=riscv\n' >&2; exit 2 ;;
esac
BUILD_TARGET="build/${GEM5_ISA^^}/gem5.opt"

LLBPX_COMMIT="68e1caec1c3d490ab4b7244b5b44dd41468d70a5"
GEM5_COMMIT="51759b538e1d1268acf3b3a09057be13b85a3c3e"

for command in git scons; do
    if ! command -v "${command}" >/dev/null 2>&1; then
        printf 'Required command not found: %s\n' "${command}" >&2
        exit 1
    fi
done

clone_pinned() {
    local url="$1"
    local destination="$2"
    local revision="$3"

    if [[ -e "${destination}" ]]; then
        printf 'Refusing to overwrite existing path: %s\n' "${destination}" >&2
        exit 1
    fi

    git clone "${url}" "${destination}"
    git -C "${destination}" checkout --detach "${revision}"
}

mkdir -p "${VENDOR_DIR}" "$(dirname -- "${LLBPX_DIR}")" "$(dirname -- "${GEM5_DIR}")"
clone_pinned "https://github.com/dhschall/LLBP-X.git" "${LLBPX_DIR}" "${LLBPX_COMMIT}"
clone_pinned "https://github.com/gem5/gem5.git" "${GEM5_DIR}" "${GEM5_COMMIT}"

cp -a "${LLBPX_DIR}/gem5models/." "${GEM5_DIR}/src/cpu/pred/"
git -C "${GEM5_DIR}" apply "${LLBPX_DIR}/scripts/llbpx.patch"

BUILD_JOBS="${BUILD_JOBS:-$(nproc)}"
(
    cd "${GEM5_DIR}"
    scons "${BUILD_TARGET}" --ignore-style -j "${BUILD_JOBS}"
)

printf '\nBuilt %s/%s\n' "${GEM5_DIR}" "${BUILD_TARGET}"
