# Project summary

The flow now closes the loop from generated test patterns to real EDA coverage
feedback. The CLI and notebook import the same implementation.

## Responsibilities

| Component | Responsibility |
|---|---|
| `src/testbench_generator.py` | Initial model stimulus, strict JSON parsing, additional input requests from measured missed coverage |
| `src/patterns.py` | Supported interface extraction, range checks, stable deduplication, deterministic stimulus/check rendering |
| `src/golden_model_generator.py` | Generate a reference from specification and interface; evaluate every input |
| `src/golden_worker.py` | Pure-function validation and bounded child execution without API credentials |
| `src/testbench_updater.py` | Insert all output comparisons from computed expected values |
| `src/coverage_checker.py` | Icarus compile/simulate, VCD preparation, DUT-only Covered scoring, exact metric counts and command logs |
| `src/testbench_pipeline.py` | Freeze DUT/oracle, accumulate patterns, enforce iteration limits, stop truthfully and save evidence |
| `src/llm_client.py` | Responses API, bounded requests, final text/usage records, no credential output or silent provider retries |
| `main.py` | Fresh generation, no-key replay and live refinement of saved artifacts; meaningful exit status |

The original MUX and adder inputs are retained. `examples/coverage_demo` adds an
explicitly authored ALU baseline for offline use. The notebook replaces embedded
legacy classes with these shared modules and provides educational stage notes.

No-key runs require explicit saved artifacts. Generation without credentials
fails rather than fabricating an empty mock testbench. Functional failures stop
refinement; errors computing golden outputs cannot silently drop tests.

Coverage is structural evidence from actual tool execution. It does not prove
correctness, completeness of a specification, or independence/accuracy of a
model-generated reference. The automated harness supports the stateless
combinational subset documented in [README](README.md).

Read [USAGE_GUIDE](USAGE_GUIDE.md) for the executable learning sequence and
[VALIDATION](VALIDATION.md) for real-model measurements and reproducible evidence.
The existing presentation is retained; it predates the coverage extension.
