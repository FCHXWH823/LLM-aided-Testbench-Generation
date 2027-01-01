#!/usr/bin/env python3
"""Run generation, self-checking simulation and bounded coverage refinement."""
import argparse
import os
from pathlib import Path
import sys
from src.coverage_checker import validate_targets
from src.llm_client import redact
from src.testbench_pipeline import TestbenchPipeline

HERE = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--description', '-d', type=Path)
    parser.add_argument('--verilog', '-v', type=Path)
    parser.add_argument('--output', '-o', default='examples/output', type=Path)
    parser.add_argument('--model', '-m', default='gpt-4.1-mini')
    parser.add_argument('--provider', choices=['openai'], default='openai')
    credentials = parser.add_mutually_exclusive_group()
    credentials.add_argument('--api-key', help='Prefer OPENAI_API_KEY or --api-key-file to avoid shell history')
    credentials.add_argument('--api-key-file', type=Path, help='Read a plain key without printing it')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--example', '-e', action='store_true', help='Generate tests for the built-in MUX')
    source.add_argument('--replay', type=Path, help='Recheck saved DUT/specification/patterns/golden model; no API calls')
    source.add_argument('--refine-from', type=Path, help='Recheck a saved run, then ask a model to add patterns using its coverage gaps')
    parser.add_argument('--no-coverage', action='store_true', help='Run golden checks without Covered')
    parser.add_argument('--coverage-target', action='append', metavar='METRIC=PERCENT',
                        help='Repeat for line, toggle01, toggle10, logic. Default: line=100')
    parser.add_argument('--max-refinements', type=int, default=None,
                        help='Additional model pattern requests after initial generation (default 2, replay 0)')
    parser.add_argument('--tool-timeout', type=float, default=30)
    args = parser.parse_args(argv)
    key = None
    try:
        if args.replay and (args.api_key or args.api_key_file):
            parser.error('Replay does not accept API credentials')
        key = args.api_key or (args.api_key_file.read_text().strip() if args.api_key_file else None)
        if args.api_key_file and (not key or any(c.isspace() for c in key)):
            raise ValueError('API key file must contain one plain key')
        saved = args.replay or args.refine_from
        if args.refine_from and (args.verilog or args.description):
            parser.error('--refine-from preserves the saved DUT/specification; do not override them')
        if saved:
            verilog = args.verilog or saved/'dut.v'
            specification = args.description or saved/'specification.txt'
        elif args.example:
            if args.verilog or args.description:
                parser.error('--example cannot be combined with custom input files')
            verilog = HERE/'examples/input/mux2to1.v'
            specification = HERE/'examples/input/mux_description.txt'
        else:
            if not args.verilog or not args.description:
                parser.error('Provide --description and --verilog, or use --example / --replay')
            verilog, specification = args.verilog, args.description
        targets = {}
        for target in args.coverage_target or ['line=100']:
            name, value = target.split('=', 1)
            if name in targets:
                raise ValueError('Duplicate coverage target: ' + name)
            targets[name] = float(value)
        validate_targets(targets)
        refinements = args.max_refinements if args.max_refinements is not None else (0 if args.replay else 2)
        # Replay explicitly overrides environment credentials and never generates.
        pipeline = TestbenchPipeline(api_key=key, model=args.model, provider=args.provider)
        result = pipeline.run(specification.read_text(), verilog.read_text(), str(args.output),
            coverage=not args.no_coverage, targets=targets, max_refinements=refinements,
            tool_timeout=args.tool_timeout, saved_artifacts=saved,
            refine_saved_artifacts=bool(args.refine_from))
        status = result['summary']['status']
        if status in {'targets_met', 'simulation_passed'}:
            return 0
        if status in {'budget_exhausted', 'no_new_patterns', 'target_not_applicable'}:
            return 2
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        print('Flow failed: ' + redact(str(error), key or os.getenv('OPENAI_API_KEY', '')), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
