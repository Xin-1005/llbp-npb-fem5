import argparse
import json
from pathlib import Path

import m5

from m5.objects import (
    BranchPredictor,
    ConditionalPredictor,
    LLBP,
    LLBPX,
    LLBP_TAGE_64KB,
    TAGE_SC_L_64KB,
    TAGE_SC_L_TAGE_64KB,
)

from gem5.components.boards.simple_board import SimpleBoard
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (
    PrivateL1PrivateL2CacheHierarchy,
)
from gem5.components.memory import DualChannelDDR4_2400
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_processor import SimpleProcessor
from gem5.isas import ISA
from gem5.resources.resource import BinaryResource
from gem5.simulate.simulator import Simulator
from gem5.utils.requires import requires


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run one NPB executable with an LLBP-family predictor in SE mode."
    )
    parser.add_argument("--binary", required=True, help="Path to the compiled NPB executable.")
    parser.add_argument("--isa", choices=("x86", "riscv"), default="x86")
    parser.add_argument(
        "--bp",
        required=True,
        choices=("LLBP", "LLBPX", "TSL64k"),
        help="Branch predictor model.",
    )
    return parser.parse_args()


def predictor_for(name: str) -> ConditionalPredictor:
    if name == "LLBP":
        return LLBP(
            base=TAGE_SC_L_64KB(
                tage=LLBP_TAGE_64KB(),
            )
        )
    if name == "LLBPX":
        return LLBPX(
            base=TAGE_SC_L_64KB(
                tage=LLBP_TAGE_64KB(),
            )
        )
    return TAGE_SC_L_64KB(
        tage=TAGE_SC_L_TAGE_64KB(),
    )


args = parse_args()
binary = Path(args.binary).expanduser().resolve()
if not binary.is_file():
    raise FileNotFoundError(f"NPB executable does not exist: {binary}")

isa = ISA.X86 if args.isa == "x86" else ISA.RISCV
requires(isa_required=isa)


class NPBBranchPredictor(BranchPredictor):
    # RV64GC includes 16-bit compressed instructions, so preserve PC bit 1.
    instShiftAmt = 0 if isa == ISA.X86 else 1
    conditionalBranchPred = predictor_for(args.bp)


processor = SimpleProcessor(
    cpu_type=CPUTypes.O3,
    isa=isa,
    num_cores=1,
)
processor.cores[0].core.branchPred = NPBBranchPredictor()

board = SimpleBoard(
    clk_freq="3GHz",
    processor=processor,
    memory=DualChannelDDR4_2400(size="1GiB"),
    cache_hierarchy=PrivateL1PrivateL2CacheHierarchy(
        l1i_size="32KiB",
        l1d_size="32KiB",
        l2_size="1MiB",
    ),
)
outdir = Path(m5.options.outdir).resolve()
board.set_se_binary_workload(
    BinaryResource(local_path=str(binary)),
    stdout_file=outdir / "npb.stdout",
    stderr_file=outdir / "npb.stderr",
    env_list=["LC_ALL=C"],
)

isa_label = "x86-64" if isa == ISA.X86 else "RV64"
print(f"Running {binary.name} with {args.bp} ({isa_label} SE, one O3 core)")
simulator = Simulator(board=board)
simulator.run()
exit_info = {
    "cause": simulator.get_last_exit_event_cause(),
    "code": simulator.get_last_exit_event_code(),
    "tick": simulator.get_current_tick(),
}
(outdir / "exit.json").write_text(json.dumps(exit_info, indent=2) + "\n")
print(f"Simulation exit: {exit_info}")
