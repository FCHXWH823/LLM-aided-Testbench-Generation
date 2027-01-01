# Usage guide

See [README](README.md) for installation, artifact names, supported Verilog,
coverage interpretation and all command-line controls.

## 1. Inspect the inputs

Use a natural-language specification and the RTL under test. The specification
must say what each operation and each output means, including widths, signedness,
overflow and boundary cases. The RTL can contain a bug: it is never modified by
the coverage loop.

The bundled `examples/coverage_demo` is a stateless ALU with addition, subtraction,
AND and XOR. Its reference and initial patterns are authored teaching material.
The original MUX and adder inputs remain in `examples/input`.

## 2. Run a no-key baseline

```bash
python main.py --replay examples/coverage_demo --output examples/output/baseline
```

This performs real Icarus simulation and Covered scoring. The initial two
addition inputs pass functional checks, but line coverage is 40%. Exit 2 means
the default 100% line target was not reached. Read `run_summary.json`, then
`round-00/coverage_detail.rpt`. No provider is contacted by replay.

## 3. Improve the saved suite using model feedback

```bash
python main.py --refine-from examples/output/baseline \
  --api-key-file /path/to/api-key.txt \
  --max-refinements 2 \
  --output examples/output/refined
```

The tool first measures the existing suite again. If coverage is unmet, it sends
those actual reports to the model and asks only for additional input objects.
Old tests, the DUT, the specification and golden model are retained. Every added
input must receive golden outputs and checks for every declared output before
its simulation and coverage measurement can count.

A golden mismatch stops this loop. Inspect both the DUT and the independent
specification/reference; increasing structural coverage cannot resolve a wrong
expected value or prove that the original specification was complete.

## 4. Generate a fresh suite and oracle

```bash
python main.py --description examples/coverage_demo/specification.txt \
  --verilog examples/coverage_demo/dut.v \
  --api-key-file /path/to/api-key.txt \
  --model gpt-4.1-mini \
  --coverage-target line=100 \
  --coverage-target toggle01=100 \
  --coverage-target toggle10=100 \
  --coverage-target logic=100 \
  --max-refinements 2 \
  --output examples/output/fresh
```

This makes two initial model calls and at most two feedback calls. The golden
prompt sees the specification and interface, not the DUT implementation. Review
that generated model independently before treating it as a trusted reference.
No key means a clear error; API failures and truncated responses also stop the
flow instead of becoming mock artifacts.

## 5. Read and replay the evidence

Each `round-NN` contains the unchanged DUT, exact input patterns, expected outputs,
self-checking harness, VCD, CDD, actual commands and missed coverage. Root-level
files describe the latest measured suite. Provider usage appears in
`llm_calls.json`; credentials are never saved there.

```bash
python main.py --replay examples/output/refined \
  --output examples/output/recheck
```

A new output directory prevents old reports being mistaken for current results.
Use `--no-coverage` only when deliberately requesting simulation alone; that mode
makes no coverage claim. See `python main.py --help` and the README status table.
