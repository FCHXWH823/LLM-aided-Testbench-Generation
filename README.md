# LLM-aided Testbench Generation

Generate input patterns and a Python reference from a natural-language
specification, run a self-checking Verilog simulation, and improve DUT coverage
using measured feedback from Icarus Verilog and Covered.

## Flow

```mermaid
%%{init: {"htmlLabels": false}}%%
flowchart TD
    A["Specification<br/>+ fixed DUT"] --> B["LLM: generate<br/>input patterns"]
    A --> C["LLM: generate<br/>golden model"]
    B --> D["Validate and<br/>save patterns"]
    C --> E["Compute<br/>golden outputs"]
    D --> E
    E --> F["Render tests<br/>and checks"]
    F --> G["Icarus: run<br/>and save VCD"]
    G --> H["Covered: score<br/>DUT coverage"]
    H --> I{"Functional<br/>checks pass?"}
    I -->|No| K["Save evidence<br/>and stop"]
    I -->|Yes| M{"Coverage<br/>targets met?"}
    M -->|Yes| J["Save results<br/>and stop"]
    M -->|No| N{"Budget<br/>remaining?"}
    N -->|No| K
    N -->|Yes| L["LLM: add tests<br/>from feedback"]
    L --> D
```

Golden-model generation uses the specification and interface. Icarus compiles
and simulates the self-checking tests; Covered measures DUT line, toggle and
expression coverage. Tool errors stop the run and preserve diagnostic evidence.

The DUT and golden model stay fixed during refinement. All old input patterns
are preserved; additional patterns are validated and deduplicated. Every round
recomputes golden outputs, renders all checks, simulates the accumulated suite,
and measures the resulting DUT waveform. Golden mismatches stop the loop;
the system does not rewrite the reference to match buggy RTL.

The model returns only a structured `{"patterns":[...]}` JSON object. Its schema
comes from the declared input ports; values are decimal JSON integers. The
initial stimulus and final checks are rendered from that validated JSON so that coverage,
reference outputs, and functional checking use the same inputs. No extra model
call is needed to insert comparisons.

## Installation

Python 3.10+ on Linux/WSL or macOS; Icarus Verilog and Covered in `PATH`.

```bash
git clone https://github.com/FCHXWH823/LLM-aided-Testbench-Generation.git
cd LLM-aided-Testbench-Generation
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Debian/Ubuntu/Colab
sudo apt-get update
sudo apt-get install -y iverilog covered
```

Check tool availability with `iverilog -V`, `vvp -V`, and `covered -v`.
Covered 0.7.10 and Icarus 12.0 are used in the validation examples. A compatible
installation is required on macOS; this repository does not install EDA tools
into the system automatically.

## No-key coverage demonstration

The bundled 4-bit ALU fixture has an authored specification, RTL, reference model
and two initial patterns. It is explicitly not attributed to an LLM run.

```bash
python main.py --replay examples/coverage_demo \
  --output examples/output/coverage-baseline
```

The baseline tests pass but exercise only addition: measured line coverage is
2/5 = **40%**. The default target is `line=100`; this command therefore exits
with code **2**, indicating an unmet target, while retaining the real reports.
Replay does not contact any provider, even when an API key is in the environment.

## Live generation and feedback

Set `OPENAI_API_KEY` outside source code, or read one plain key from a local file:

```bash
python main.py --example \
  --api-key-file /path/to/api-key.txt \
  --output examples/output/mux-live

python main.py \
  --description examples/coverage_demo/specification.txt \
  --verilog examples/coverage_demo/dut.v \
  --api-key-file /path/to/api-key.txt \
  --coverage-target line=100 \
  --coverage-target toggle01=100 \
  --coverage-target toggle10=100 \
  --coverage-target logic=100 \
  --max-refinements 2 \
  --output examples/output/alu-live
```

The current provider is OpenAI, with `gpt-4.1-mini` as the default; select another
compatible text model using `--model`. Each new run makes two initial requests
(patterns and golden model) plus at most `--max-refinements` requests for extra
patterns. Requests use the Responses API with `store=False`, a 6,000-token pattern
response limit, a 3,000-token golden response limit, and no automatic retries.
They use your provider account and incur its normal API usage.

To improve an existing saved run or the teaching fixture, keep its DUT and golden
model and start directly from its measured gaps:

```bash
python main.py --refine-from examples/coverage_demo \
  --api-key-file /path/to/api-key.txt \
  --coverage-target line=100 \
  --max-refinements 2 \
  --output examples/output/alu-refined
```

This first rechecks the saved patterns with real tools, then requests additional
patterns only if targets are unmet. It never regenerates the saved reference.
Use a new or empty output directory for every run. Saved snapshots remain
replayable with `--replay PATH --output NEW_PATH` and no key.

## Results and intermediate evidence

```text
output/
  specification.txt              # requirement used for this run
  dut.v                          # unchanged input RTL
  module_info.json               # declared interface and widths
  llm_initial_response.txt        # live initial response, when generated
  testbench_initial.v             # harness rendered from validated patterns
  golden_model.py                 # one frozen reference
  test_patterns.json              # latest accumulated inputs
  test_patterns_with_golden.json  # latest expected outputs
  testbench_final.v               # latest self-checking harness
  llm_calls.json                 # prompts/final text/usage, no credentials
  run_summary.json               # status, targets, versions, hashes, per-round counts
  round-00/                      # one directory per measured suite
    dut.v
    testbench_final.v
    test_patterns.json
    test_patterns_with_golden.json
    simulation.log
    waveform_raw.vcd
    waveform.vcd                 # comments removed for Covered compatibility
    coverage.cdd
    coverage_summary.rpt
    coverage_detail.rpt          # missed lines, transitions, expression conditions
    commands.json               # actual argv, exit codes, stdout/stderr, timeouts
    result.json
    feedback_prompt.txt         # actual report supplied to a refinement, if any
    proposed_additions.json     # model-proposed additional patterns, if any
```

Only DUT RTL is passed to `covered score` with the simulation instance `tb.dut`.
Testbench counters and checks do not inflate DUT coverage. Reported percentages
are derived from hit/miss/total counts; a zero denominator remains **N/A**. The
original rounded percentage from Covered is also retained.

Read the evidence in this order: compilation → simulation summary and golden
comparison → coverage counts → missed coverage → proposed additional inputs →
next round. A passing simulation, high structural coverage, and a correct
specification are different kinds of evidence. A model-generated golden model
requires independent review; matching it is not a proof that the design meets
the intended requirements. Unreachable targets can legitimately remain unmet.

## Controls and exit status

Run `python main.py --help` for the complete CLI. Main controls:

| Control | Meaning |
|---|---|
| `--coverage-target METRIC=PERCENT` | Repeat for `line`, `toggle01`, `toggle10`, `logic`; default is `line=100` |
| `--max-refinements N` | 0–10 additional pattern requests; default 2, replay 0 |
| `--tool-timeout SECONDS` | Positive time limit per EDA command; default 30 |
| `--no-coverage` | Run golden comparison without Covered; makes no coverage claim |
| `--replay DIR` | Recheck saved artifacts without model calls |
| `--refine-from DIR` | Recheck saved artifacts, then improve them with model feedback |
| `--api-key-file FILE` | Read a plain local key; never copy it into the output |

| Exit | Result |
|---|---|
| 0 | Golden checks and selected coverage targets met, or simulation passed with coverage explicitly disabled |
| 1 | Compilation/simulation/coverage/oracle/provider/configuration failure, or functional mismatches |
| 2 | Target unmet after the budget, no novel patterns, or a requested metric is N/A |

No-key generation fails explicitly; it does not fabricate mock success. Tool
failures and missing reports do not become zero/100% coverage. `config.yaml`
documents reference defaults; it is not loaded automatically by the CLI.

## Supported subset

Automatic harness generation currently supports one self-contained, stateless
combinational module with ANSI ports and literal numeric packed widths. Signed
ports and multiple outputs are supported. Pattern values are validated against
port widths. Parameters, includes, multi-module designs, sequential protocols,
latches and arbitrary SystemVerilog features are outside this automated flow.
Some valid SystemVerilog is also unsupported by Covered's older parser; preserve
and inspect its error rather than assuming a measured result.

The generated Python reference runs in an isolated child interpreter with a
minimal environment, pure-function syntax restrictions, a wall timeout and
POSIX CPU/memory/file limits. This is an educational runner, not a general OS
security sandbox. The golden worker receives no API credentials. Keys are
excluded from saved provider records and error messages. Keep secrets outside
the repository.

## Notebook, tests, and validated runs

`LLM_Aided_Testbench_Generation_Modified.ipynb` uses the same `src/` implementation
instead of embedding an older duplicate pipeline. It explains the stages, runs
an offline baseline, displays missed coverage, and provides opt-in live generation
and refinement cells. Open it from a checkout containing this coverage update;
a GitHub/Colab link only gets the update after it is pushed to the selected ref.

```bash
python -m unittest discover -s tests -v
```

Tests cover actual Icarus/Covered execution, feedback refinement with clearly
labeled model fixtures, signed inputs, malformed patterns, failing oracles,
functional mismatches, timeouts, missing tools, replay and exit status. EDA tests
are skipped when tools are absent; unit tests never make paid model requests.
Real API run results are documented in [VALIDATION.md](VALIDATION.md).

Technical references: [Covered score options](https://covered.sourceforge.net/user/chapter.score.html)
and [OpenAI Responses API](https://developers.openai.com/api/reference/python/resources/responses/methods/create).

## Pattern output contract

Initial and refinement requests now ask only for `{"patterns":[...]}` and send a
JSON schema to the model. The model does not generate a second Verilog testbench
alongside JSON. This avoids mixing Verilog literals such as `4'hf` into JSON;
use decimal `15`. Port names, values and pattern counts are still checked by the
host. Legacy JSON arrays and the previous fenced `TEST_PATTERNS` format remain
readable, but invalid expressions/literals are never evaluated or silently fixed.
No automatic generation retry is made after a parse/validation error. The CLI
retains the provider’s final response in `llm_calls.json`; the GUIDE webpage can
show that reply and its validation error as a failed generation attempt.

The SDK path uses the [OpenAI structured-output contract](https://developers.openai.com/api/docs/guides/structured-outputs).
The GUIDE adapter also uses the corresponding schema fields for Claude and Gemini.
