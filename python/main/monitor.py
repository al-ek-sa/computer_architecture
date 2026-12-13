from __future__ import annotations

import shlex
import sys
from pathlib import Path

from . import linker, translator
from .cpu import CPU, CPUError


def assemble(source: Path) -> bytes:
    text = source.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"assembly source is empty: {source}")
    module = translator.translate(text, name=source.name)
    return linker.to_binary(linker.link([module]))


def parse_number(value: str) -> int:
    try:
        return int(value, 0)
    except ValueError:
        raise ValueError(f"invalid number: {value!r}; use decimal or 0x-prefixed hex") from None


def show_trace(cpu: CPU, count: int = 20) -> None:
    entries = cpu.trace[-count:]
    if not entries:
        print("No trace entries yet.")
        return
    print(f"{'CYCLE':>7}  {'PC':>10}  {'STAGE':<10}  INSTRUCTION")
    for entry in entries:
        print(
            f"{entry.cycle:>7}  0x{entry.instruction_pc:08X}  "
            f"{entry.stage:<10}  {entry.instruction or '-'}"
        )


def help_text() -> None:
    print(
        "Commands:\n"
        "  load <file.s>       assemble, link and load an assembly program\n"
        "  run [cycles]        run until halt or for at most N more cycles\n"
        "  step [count]        execute N clock cycles (default: 1)\n"
        "  regs                show registers, PC and EPC\n"
        "  mem <addr> [size]   read 1, 2 or 4 bytes from data memory\n"
        "  output              show text emitted by the program\n"
        "  trace [count]       show the last N trace entries (default: 20)\n"
        "  reset               reset the loaded processor\n"
        "  help                show this help\n"
        "  quit                exit the monitor"
    )


def monitor(cpu: CPU | None = None) -> int:
    print("CSA4 processor monitor. Type 'help' for commands.")
    while True:
        try:
            tokens = shlex.split(input("csa4> "))
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not tokens:
            continue
        command, *args = tokens
        try:
            if command in {"quit", "exit"}:
                return 0
            if command == "help":
                help_text()
            elif command == "load":
                if len(args) != 1:
                    raise ValueError("usage: load <file.s>")
                binary = assemble(Path(args[0]))
                cpu = CPU()
                cpu.load_binary(binary)
                print(f"Loaded {args[0]}; PC=0x{cpu.pc:08X}.")
            elif command == "run":
                if cpu is None:
                    raise ValueError("no program loaded; use 'load <file.s>'")
                cycles = parse_number(args[0]) if args else 100_000
                if len(args) > 1 or cycles < 1:
                    raise ValueError("usage: run [positive-cycle-count]")
                if cpu.halted:
                    print("Processor is halted; use 'reset' or load another program.")
                    continue
                target = cpu.cycle + cycles
                while not cpu.halted and cpu.cycle < target:
                    cpu.tick()
                print(
                    f"Halted after {cpu.cycle} cycles."
                    if cpu.halted
                    else f"Stopped after {cycles} additional cycles; processor is not halted."
                )
                if cpu.output_text:
                    print("Program output:")
                    print(cpu.output_text, end="" if cpu.output_text.endswith("\n") else "\n")
            elif command == "step":
                if cpu is None:
                    raise ValueError("no program loaded; use 'load <file.s>'")
                count = parse_number(args[0]) if args else 1
                if len(args) > 1 or count < 1:
                    raise ValueError("usage: step [positive-count]")
                for _ in range(count):
                    if cpu.halted:
                        print("Processor is halted.")
                        break
                    cpu.tick()
                print(
                    f"cycle={cpu.cycle}, PC=0x{cpu.pc:08X}, "
                    f"stage={cpu.stage.name}, halted={cpu.halted}"
                )
            elif command == "regs":
                if args or cpu is None:
                    raise ValueError("usage: regs (requires a loaded program)")
                print(cpu.dump_registers(), end="")
            elif command == "mem":
                if cpu is None or not 1 <= len(args) <= 2:
                    raise ValueError("usage: mem <address> [size]")
                address = parse_number(args[0])
                size = parse_number(args[1]) if len(args) == 2 else 4
                if size not in (1, 2, 4):
                    raise ValueError("size must be 1, 2 or 4")
                value = cpu.read(address, size)
                print(f"[0x{address:08X}] = 0x{value:0{size * 2}X} ({value})")
            elif command == "output":
                if args or cpu is None:
                    raise ValueError("usage: output (requires a loaded program)")
                print(cpu.output_text, end="" if cpu.output_text.endswith("\n") else "\n")
            elif command == "trace":
                if cpu is None or len(args) > 1:
                    raise ValueError("usage: trace [count] (requires a loaded program)")
                count = parse_number(args[0]) if args else 20
                if count < 1:
                    raise ValueError("count must be positive")
                show_trace(cpu, count)
            elif command == "reset":
                if args or cpu is None:
                    raise ValueError("reset requires a loaded program")
                cpu.reset()
                print("Processor reset.")
            else:
                print(f"Unknown command: {command!r}. Type 'help'.")
        except (OSError, UnicodeError, translator.AsmError, linker.LinkError,
                CPUError, ValueError) as error:
            print(f"error: {error}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Interactive CSA4 processor monitor")
    parser.add_argument("source", nargs="?", type=Path, help="optional assembly file to load")
    args = parser.parse_args(argv)
    cpu = None
    if args.source is not None:
        try:
            cpu = CPU()
            cpu.load_binary(assemble(args.source))
            print(f"Loaded {args.source}; PC=0x{cpu.pc:08X}.")
        except (OSError, UnicodeError, translator.AsmError, linker.LinkError,
                CPUError, ValueError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
    return monitor(cpu)


if __name__ == "__main__":
    raise SystemExit(main())
