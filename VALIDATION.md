# Coverage-flow validation — 2027-01-01

Base repository revision: `cc6cdd3c9db8ecd3dbd24dd6d08b88212914f326`.
The coverage extension is on the `coverage-feedback-flow` branch. These results
validate the updated flow, not the original base revision.
Source hashes and archive checksums are recorded in
[validation/manifest.json](validation/manifest.json).

## Automated checks

- **27 tests passed** with real Icarus Verilog 12.0 and Covered 0.7.10 available;
  no EDA tests were skipped in this validation.
- Tests never contacted a provider. Pipeline model responses in those tests are
  explicitly authored fixtures; compilation, simulation and coverage are real.
- All notebook code cells were executed in order with both live options disabled.
  The offline baseline completed, measured 40% line coverage, and made no API calls.
- Both recorded final suites were extracted and remeasured without a key; all
  final coverage counts and functional results matched their archives.
- Python source/notebook cells compile and `git diff --check` passes.
- Evidence exports were checked for the exact local API key before archiving.

The test suite checks genuine feedback improvement, frozen DUT/oracle, preservation
of old tests, live refinement of saved artifacts, replay without generation,
zero/exhausted budgets, duplicate/invalid patterns, signed values, worker errors,
functional failures, timeout/compile failures, missing tools, exact counts and
N/A denominators, exit codes, incomplete provider responses and credential-free
provider error records.

## Real API experiment 1: fresh generation

Provider/model: **OpenAI / gpt-4.1-mini**. The specification and DUT are the
bundled `selectable_alu`. The model generated both the initial suite and a Python
reference. The reference prompt received only the specification and interface.
The harness and output comparisons were rendered from the validated vectors.

| Round | Patterns | Functional checks | Line | Toggle 0→1 | Toggle 1→0 | Expression logic |
|---|---:|---|---:|---:|---:|---:|
| 0 | 44 | 44 passed / 0 failed | 100% | 100% | 100% | 100% |

All four requested targets were met in the initial round. There was no feedback
request. **2 real API requests**: 718 input tokens, 1,045 output tokens, 1,763 total.
The model-generated oracle still requires independent review; these measurements
are not a general correctness or reference-independence claim.

Full portable evidence:
[fresh-generation-20270101.zip](validation/fresh-generation-20270101.zip).

## Real API experiment 2: coverage-guided refinement

Provider/model: **OpenAI / gpt-4.1-mini**. This starts from the explicitly authored
two-pattern ALU baseline and authored golden model in `examples/coverage_demo`.
The model is asked only to propose additional inputs from actual missed-coverage
reports. It never regenerates the reference or edits the DUT.

| Round | Accumulated patterns | Functional checks | Line | Toggle 0→1 | Toggle 1→0 | Expression logic |
|---|---:|---|---:|---:|---:|---:|
| 0: authored baseline | 2 | 2 passed / 0 failed | 2/5 = 40% | 5/14 = 35.71% | 0/14 = 0% | 4/18 = 22.22% |
| 1: first model additions | 36 | 36 passed / 0 failed | 5/5 = 100% | 14/14 = 100% | 14/14 = 100% | 16/18 = 88.89% |
| 2: second model additions | 52 | 52 passed / 0 failed | 5/5 = 100% | 14/14 = 100% | 14/14 = 100% | 18/18 = 100% |

All four requested targets were met within the two-request refinement budget.
The DUT and golden source hashes remain unchanged. Every round retains the
original patterns and adds only validated, deduplicated inputs.

**2 real API requests**: 5,082 input tokens, 956 output tokens, 6,038 total.
No automatic retries, provider substitutions or manually added patterns were
used in either live experiment. Combined live usage: **4 generation requests,
7,801 tokens**. Provider costs are not inferred from token counts.

Full portable evidence:
[coverage-feedback-20270101.zip](validation/coverage-feedback-20270101.zip).
The archives contain raw model final text/prompts/usage, actual command records,
simulation logs, per-round inputs and expected outputs, testbench code, VCD/CDD
and structural reports. Compiled simulator executables and API credentials are
excluded.

## Reproduce measurements without another API request

Extract a recorded final suite into a fresh directory and rerun the tools:

```bash
python -m zipfile -e validation/coverage-feedback-20270101.zip /tmp/alu-feedback-evidence
python main.py --replay /tmp/alu-feedback-evidence \
  --coverage-target line=100 \
  --coverage-target toggle01=100 \
  --coverage-target toggle10=100 \
  --coverage-target logic=100 \
  --output examples/output/replayed-feedback
```

This recomputes golden outputs and measures the recorded final inputs again.
It does not replay a provider call or promise that a new model generation will
choose the same patterns. To reproduce the live flow, use the documented
`--refine-from examples/coverage_demo` command with all four targets; that makes
new API requests and may produce different suites.

The first refinement is a useful learning example: all lines and toggles reached
100% while two expression conditions remained uncovered. A high line score alone
would have stopped this experiment too early for the four selected goals.

## This checkout's local environment

An ignored `.venv` contains the Python dependencies and a private EDA installation
for this workstation (no system package installation or sudo changes). Activate
it with `source .venv/bin/activate` before running the commands. Fresh checkouts
should follow the standard installation instructions in the README; the local
virtual environment is not a published repository artifact.
