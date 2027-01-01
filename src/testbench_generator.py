"""Generate initial stimulus and add patterns using actual coverage feedback."""
import json
import re
from .patterns import module_info, validate_patterns, render_testbench


class TestbenchGenerator:
    def __init__(self, llm_client):
        self.llm_client = llm_client

    def generate_testbench(self, description, verilog_code):
        info = self._extract_module_info(verilog_code)
        prompt = f'''Generate directed input patterns for this stateless combinational circuit.
Cover operations, corner cases, boundaries and representative input combinations.
Use exhaustive enumeration only for very small input spaces; at most 64 patterns.

Specification:
{description}

RTL under test (it may contain bugs; do not change it):
{verilog_code}

Return two fenced sections, exactly:
TESTBENCH_CODE:
```verilog
// A stimulus-only Verilog testbench, no expected outputs yet.
```
TEST_PATTERNS:
```json
[{{"input_name": 0}}]
```
Every JSON object must contain exactly all input signal names. Values must be
integers in the declared range, or plain binary strings without prefixes.
No expected outputs or test-number fields. Use only these input declarations:
{info['inputs']}
The JSON is authoritative: the host will render its own harness from it.
'''
        response = self.llm_client.generate(prompt, "You design digital verification experiments.", max_tokens=6000)
        code = self._extract_section(response, "TESTBENCH_CODE:", "```verilog", "```")
        raw = self._extract_section(response, "TEST_PATTERNS:", "```json", "```")
        try:
            patterns = validate_patterns(json.loads(raw), info)
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid initial test patterns: %s" % error) from None
        return dict(testbench_code=render_testbench(info, patterns), test_patterns=patterns,
                    module_info=info, raw_response=response, llm_testbench_code=code)

    def refine_patterns(self, description, verilog_code, info, patterns, feedback, max_new=64):
        prompt = f'''Extend the input patterns to address the measured uncovered DUT behavior.
Do not change the RTL or golden specification. Return ONLY a JSON array with at
most {max_new} additional input objects. Exactly all input names, integer values,
no expected outputs. Do not repeat existing patterns. Address uncovered lines,
bit transitions in BOTH directions, and combinational expression truth tables.
If a target seems unreachable, explain nothing in the array: return [] when no
additional input can help. High structural coverage does not prove correctness.

Specification:
{description}
RTL under test:
{verilog_code}
Input declarations: {info['inputs']}
Existing patterns (preserve all of these):
{json.dumps(patterns)}
Actual EDA feedback:
{feedback}
'''
        response = self.llm_client.generate(prompt, "You improve test coverage using measured tool reports.", max_tokens=6000)
        text = response.strip()
        if text.startswith('```'):
            match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
            if not match:
                raise ValueError("Malformed refinement JSON block")
            text = match[1]
        raw = json.loads(text)
        if raw == []:
            return []
        return validate_patterns(raw, info, limit=max_new)

    def _extract_module_info(self, verilog_code):
        if not verilog_code.strip():
            return dict(module_name="", inputs=[], outputs=[])
        return module_info(verilog_code)

    def _extract_section(self, text, marker, start_delim, end_delim):
        start = text.find(marker)
        if start < 0:
            return ""
        start = text.find(start_delim, start)
        if start < 0:
            return ""
        start += len(start_delim)
        end = text.find(end_delim, start)
        return text[start:end].strip() if end >= 0 else ""
