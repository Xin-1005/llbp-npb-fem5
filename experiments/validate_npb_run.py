"""Fail closed on incompatible ELF files or unsuccessful NPB runs."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct


ELF_MACHINES = {"x86": (62, "x86-64"), "riscv": (243, "RISC-V")}


def validate_elf(path: Path, isa: str = "x86") -> None:
    with path.open("rb") as source:
        header = source.read(64)
    if len(header) < 64 or header[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError(f"Expected a little-endian ELF64 binary: {path}")
    elf_type, machine = struct.unpack_from("<HH", header, 16)
    expected, label = ELF_MACHINES[isa]
    if machine != expected or elf_type not in (2, 3):
        raise ValueError(f"Expected {label} executable or PIE: {path}")
    # Architecture validation does not establish syscall/ISA compatibility.


def validate_run(directory: Path) -> dict:
    metadata = json.loads((directory / "metadata.json").read_text())
    exit_info = json.loads((directory / "exit.json").read_text())
    if (directory / "gem5.status").read_text().strip() != "0":
        raise ValueError(f"gem5 host process failed: {directory}")
    if exit_info["cause"] != "exiting with last active thread context" or exit_info["code"] != 0:
        raise ValueError(f"Unexpected simulated exit in {directory}: {exit_info}")
    output = (directory / "npb.stdout").read_text(errors="replace")
    benchmark = metadata["benchmark"].upper()
    # The C reporter omits the period that the Fortran reporter prints.
    completion = rf"^[ \t]*{re.escape(benchmark)}[ \t]+Benchmark[ \t]+Completed\.?[ \t]*$"
    flags = re.MULTILINE | re.IGNORECASE
    if not re.search(completion, output, flags=flags):
        raise ValueError(
            f"Missing/mismatched NPB completion in {directory}: "
            f"expected '{benchmark} Benchmark Completed' for the benchmark in metadata.json"
        )
    checks = {
        "verification": r"^\s*Verification\s*=\s*SUCCESSFUL\s*$",
        "class": rf"^\s*Class\s*=\s*{re.escape(metadata['class'])}\s*$",
        "version": rf"^\s*Version\s*=\s*{re.escape(metadata['npb_version'])}\s*$",
    }
    for label, pattern in checks.items():
        if not re.search(pattern, output, flags=flags):
            raise ValueError(f"Missing/mismatched NPB {label} in {directory}")
    if re.search(r"UNSUCCESSFUL|VERIFICATION\s+FAILED", output, re.IGNORECASE):
        raise ValueError(f"NPB reported failed verification in {directory}")
    if not (directory / "config.ini").is_file():
        raise ValueError(f"Missing config.ini in {directory}")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("elf", "metadata", "run"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--predictor")
    parser.add_argument("--isa", choices=ELF_MACHINES, default="x86")
    args = parser.parse_args()
    if args.mode == "elf":
        validate_elf(args.path, args.isa)
    elif args.mode == "run":
        validate_run(args.path)
    else:
        import os
        metadata = {
            "npb_version": os.environ["NPB_VERSION"],
            "benchmark": os.environ["NPB_BENCHMARK"],
            "class": os.environ["NPB_CLASS"],
            "compiler": os.environ["NPB_COMPILER"],
            "flags": os.environ["NPB_FLAGS"],
            "binary": str(args.binary),
            "binary_sha256": hashlib.sha256(args.binary.read_bytes()).hexdigest(),
            "predictor": args.predictor,
        }
        args.path.write_text(json.dumps(metadata, indent=2) + "\n")


if __name__ == "__main__":
    main()
