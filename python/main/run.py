from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import linker, translator
from .cpu import CPU, CPUError


def _parse_input_event(value: str) -> tuple[int, bytes]:
    cycle_text, separator, payload = value.partition(":")
    if not separator:
        raise argparse.ArgumentTypeError(
            "input event must have the form CYCLE:TEXT"
        )
    try:
        cycle = int(cycle_text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid input cycle: {cycle_text!r}"
        ) from None
    if cycle < 1:
        raise argparse.ArgumentTypeError("input cycle must be >= 1")
    return cycle, payload.encode("utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="Assemble and execute a program on the CSA4 processor.",
    )
    parser.add_argument(
        "sources",
        nargs="+",
        type=Path,
        metavar="SOURCE",
        help="one or more assembly source files (.s)",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=100_000,
        help="maximum number of processor cycles (default: 100000)",
    )
    parser.add_argument(
        "--input",
        action="append",
        type=_parse_input_event,
        default=[],
        metavar="CYCLE:TEXT",
        help="deliver UTF-8 input at the beginning of CYCLE; may be repeated",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="also print the execution trace in the terminal",
    )
    parser.add_argument(
        "--trace-file",
        type=Path,
        default=Path("trace.log"),
        metavar="PATH",
        help="write execution trace to this file (default: trace.log)",
    )
    parser.add_argument(
        "--registers",
        action="store_true",
        help="print final register state",
    )
    return parser


def _render_trace(cpu: CPU) -> str:
    lines = [
        f"{'CYCLE':>7}  {'PC':>10}  {'STAGE':<10}  "
        f"{'INSTRUCTION':<24}  REGISTER CHANGES"
    ]
    previous: tuple[int, ...] | None = None

    for entry in cpu.trace:
        current = entry.registers
        changes = [] if previous is None else [
            f"R{i}=0x{value:08X}"
            for i, (old, value) in enumerate(
                zip(previous, current, strict=True)
            )
            if old != value
        ]
        lines.append(
            f"{entry.cycle:>7}  0x{entry.instruction_pc:08X}  "
            f"{entry.stage:<10}  {entry.instruction or '-':<24}  "
            f"{', '.join(changes) if changes else '-'}"
        )
        previous = current

    return "\n".join(lines)


def _assemble_sources(sources: list[Path]) -> bytes:
    modules = []

    for source in sources:
        source_text = source.read_text(encoding="utf-8")
        if not source_text.strip():
            raise ValueError(f"assembly source is empty: {source}")
        modules.append(
            translator.translate(source_text, name=source.name)
        )

    program = linker.link(modules)
    return linker.to_binary(program)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_cycles < 1:
        parser.error("--max-cycles must be positive")

    try:
        binary = _assemble_sources(args.sources)
        cpu = CPU()
        cpu.load_binary(binary)

        for cycle, payload in sorted(args.input):
            cpu.schedule_input(cycle, payload)

        cpu.run(max_cycles=args.max_cycles)

        trace_text = _render_trace(cpu)
        args.trace_file.parent.mkdir(parents=True, exist_ok=True)
        args.trace_file.write_text(trace_text + "\n", encoding="utf-8")
    except (
        OSError,
        UnicodeError,
        translator.AsmError,
        linker.LinkError,
        CPUError,
        ValueError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if cpu.output_text:
        print(
            cpu.output_text,
            end="" if cpu.output_text.endswith("\n") else "\n",
        )

    status = "halted" if cpu.halted else "reached the cycle limit"
    print(f"Program {status} after {cpu.cycle} cycles.")
    print(f"Execution trace saved to: {args.trace_file}")

    if args.registers:
        print(cpu.dump_registers(), end="")

    if args.trace:
        print("\nExecution trace:")
        print(trace_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
