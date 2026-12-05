"""Synthetic fixtures only: these tests do not run NPB or gem5."""

import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from summarize_llbp_stats import collect_run
from validate_npb_run import validate_elf, validate_run


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name) / "cg.S.x" / "TSL64k"
        self.run.mkdir(parents=True)
        (self.run / "metadata.json").write_text(json.dumps({
            "benchmark": "CG", "class": "S", "npb_version": "3.3.1",
        }))
        (self.run / "gem5.status").write_text("0\n")
        self.write_exit()
        self.output = (
            " CG Benchmark Completed.\n Class = S\n"
            " Verification = SUCCESSFUL\n Version = 3.3.1\n"
        )
        (self.run / "npb.stdout").write_text(self.output)
        (self.run / "config.ini").write_text("[synthetic fixture]\n")
        prefix = "board.processor.cores.core"
        self.stats = "\n".join([
            "---------- Begin Simulation Statistics ----------",
            "simInsts 2000",
            f"{prefix}.branchPred.mispredicted_0::DirectCond 10",
            f"{prefix}.branchPred.mispredicted_0::Return 2",
            f"{prefix}.branchPred.mispredicted_0::total 12",
            f"{prefix}.branchPred.mispredictDueToPredictor_0::DirectCond 6",
            f"{prefix}.branchPred.mispredictDueToPredictor_0::Return 2",
            f"{prefix}.branchPred.mispredictDueToPredictor_0::total 8",
            f"{prefix}.ipc 2",
            f"{prefix}.cpi 0.5",
            f"{prefix}.commitStats.thread_0.ipc 2",
            f"{prefix}.commitStats.thread_0.cpi 0.5",
            "---------- End Simulation Statistics   ----------",
        ]) + "\n"
        self.stats_path = self.run / "stats.txt"
        self.stats_path.write_text(self.stats)

    def write_exit(self, cause="exiting with last active thread context", code=0):
        (self.run / "exit.json").write_text(json.dumps({"cause": cause, "code": code}))

    def test_separate_metrics_without_double_counting(self):
        row = collect_run(self.stats_path)
        self.assertEqual(row["overall_branch_mpki"], 6)
        self.assertEqual(row["predictor_attributed_mpki"], 4)
        self.assertEqual(row["direct_cond_predictor_mpki"], 3)
        self.assertEqual(row["ipc"], 2)
        self.assertEqual(row["cpi"], 0.5)
        self.assertNotIn("conditional_mispredictions", row)

    def test_zero_misses_are_valid(self):
        self.stats_path.write_text(self.stats.replace(" 10\n", " 0\n")
                                   .replace(" 12\n", " 0\n").replace(" 8\n", " 0\n")
                                   .replace(" 6\n", " 0\n").replace(" 2\n", " 0\n")
                                   .replace(".ipc 0\n", ".ipc 2\n"))
        self.assertEqual(collect_run(self.stats_path)["overall_branch_mpki"], 0)

    def test_core_metrics_with_duplicate_commit_stats0_counters(self):
        prefix = "board.processor.cores.core"
        stats = self.stats.replace(f"{prefix}.ipc 2\n", f"{prefix}.ipc 2.907418\n")
        stats = stats.replace(f"{prefix}.cpi 0.5\n", f"{prefix}.cpi 0.343948\n")
        for ipc, cpi in ((2.907418, 0.343948), (1, 1)):
            with self.subTest(commit_ipc=ipc, commit_cpi=cpi):
                self.stats_path.write_text(stats.replace(
                    "---------- End Simulation Statistics",
                    f"{prefix}.commitStats0.ipc {ipc}\n"
                    f"{prefix}.commitStats0.cpi {cpi}\n"
                    "---------- End Simulation Statistics",
                ))
                row = collect_run(self.stats_path)
                self.assertEqual(row["ipc"], 2.907418)
                self.assertEqual(row["cpi"], 0.343948)

    def test_reject_missing_core_metric_with_commit_counters_present(self):
        prefix = "board.processor.cores.core"
        for metric in ("ipc", "cpi"):
            with self.subTest(metric=metric):
                # Keep both thread naming formats; neither may replace the core.
                stats = self.stats.replace(f"{prefix}.{metric} ",
                                           f"{prefix}.commitStats0.{metric} ")
                self.stats_path.write_text(stats)
                with self.assertRaisesRegex(ValueError, f"one core\\.{metric}.*found 0"):
                    collect_run(self.stats_path)

    def test_reject_multiple_core_metrics(self):
        for metric in ("ipc", "cpi"):
            with self.subTest(metric=metric):
                self.stats_path.write_text(self.stats.replace(
                    "---------- End Simulation Statistics",
                    f"other.processor.cores.core.{metric} 1\n"
                    "---------- End Simulation Statistics",
                ))
                with self.assertRaisesRegex(ValueError, f"one core\\.{metric}.*found 2"):
                    collect_run(self.stats_path)

    def test_reject_failed_verification(self):
        (self.run / "npb.stdout").write_text(self.output.replace("SUCCESSFUL", "UNSUCCESSFUL"))
        with self.assertRaises(ValueError):
            collect_run(self.stats_path)

    def test_serial_c_completion_without_period(self):
        (self.run / "metadata.json").write_text(json.dumps({
            "benchmark": "IS", "class": "S", "npb_version": "3.3.1",
        }))
        for completion in (" IS Benchmark Completed", "\tIS  Benchmark\tCompleted  "):
            with self.subTest(completion=completion):
                (self.run / "npb.stdout").write_text(
                    f"\n\n{completion}\n Class           =                        S\n"
                    " Verification    =               SUCCESSFUL\n"
                    " Version         =                    3.3.1\n"
                )
                self.assertEqual(collect_run(self.stats_path)["instructions"], 2000)

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash on POSIX")
    def test_riscv_smoke_passes_through_metadata_and_selects_tsl64k(self):
        directory = Path(self.temp.name)
        wrapper = directory / "smoke_test_npb_riscv.sh"
        shutil.copyfile(Path(__file__).with_name(wrapper.name), wrapper)
        (directory / "run_npb_predictors.sh").write_text(
            'set -eu\n'
            'printf "%s\\n" "$GEM5_ISA" "$PREDICTORS" "$NPB_BENCHMARK" '
            '"$NPB_CLASS" "$NPB_VERSION" "$NPB_COMPILER" "$NPB_FLAGS" "$@"\n'
        )
        for binary, benchmark, npb_class, version in (
            ("is.S.x", "IS", "S", "3.3.1"),
            ("bt.W.x", "BT", "W", "3.4.3"),
        ):
            with self.subTest(binary=binary):
                env = {
                    **os.environ, "PREDICTORS": "LLBP LLBPX",
                    "NPB_BENCHMARK": benchmark, "NPB_CLASS": npb_class,
                    "NPB_VERSION": version, "NPB_COMPILER": "fixture compiler",
                    "NPB_FLAGS": "-O2 -static",
                }
                result = subprocess.run(
                    ["bash", str(wrapper), binary], env=env, check=True,
                    capture_output=True, text=True,
                )
                self.assertEqual(result.stdout.splitlines(), [
                    "riscv", "TSL64k", benchmark, npb_class, version,
                    "fixture compiler", "-O2 -static", binary,
                ])

    def test_reject_wrong_identity_or_partial_output(self):
        for text in (self.output.replace("CG Benchmark", "EP Benchmark"),
                     self.output.replace("Benchmark Completed.", "Benchmark\nCompleted."),
                     self.output.replace("Benchmark Completed.", "Benchmark Completed. early"),
                     self.output.replace("Class = S", "Class = A"),
                     self.output.replace("3.3.1", "3.4.4"),
                     "Verification = SUCCESSFUL\n"):
            with self.subTest(text=text):
                (self.run / "npb.stdout").write_text(text)
                with self.assertRaises(ValueError):
                    validate_run(self.run)

    def test_reject_abnormal_exit(self):
        for cause, code in (("simulate() limit reached", 0),
                            ("exiting with last active thread context", 1)):
            self.write_exit(cause, code)
            with self.assertRaises(ValueError):
                validate_run(self.run)

    def test_reject_host_failure(self):
        (self.run / "gem5.status").write_text("1\n")
        with self.assertRaises(ValueError):
            validate_run(self.run)

    def test_reject_missing_exit_record(self):
        (self.run / "exit.json").unlink()
        with self.assertRaises(FileNotFoundError):
            collect_run(self.stats_path)

    def test_reject_incomplete_final_block(self):
        self.stats_path.write_text(self.stats + "---------- Begin Simulation Statistics ----------\nsimInsts 100\n")
        with self.assertRaises(ValueError):
            collect_run(self.stats_path)

    def test_reject_missing_direct_cond_counter(self):
        self.stats_path.write_text("\n".join(
            line for line in self.stats.splitlines()
            if "mispredictDueToPredictor_0::DirectCond" not in line))
        with self.assertRaises(ValueError):
            collect_run(self.stats_path)

    def test_elf_architecture(self):
        binary = self.run / "fixture.elf"
        header = bytearray(64)
        header[:7] = b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HH", header, 16, 2, 62)
        binary.write_bytes(header)
        validate_elf(binary)
        with self.assertRaisesRegex(ValueError, "RISC-V"):
            validate_elf(binary, "riscv")
        struct.pack_into("<HH", header, 16, 2, 243)
        binary.write_bytes(header)
        validate_elf(binary, "riscv")
        with self.assertRaisesRegex(ValueError, "x86-64"):
            validate_elf(binary)
        struct.pack_into("<H", header, 18, 183)  # AArch64
        binary.write_bytes(header)
        with self.assertRaises(ValueError):
            validate_elf(binary)
        binary.write_bytes(b"#!/bin/sh\n")
        with self.assertRaises(ValueError):
            validate_elf(binary)


if __name__ == "__main__":
    unittest.main()
