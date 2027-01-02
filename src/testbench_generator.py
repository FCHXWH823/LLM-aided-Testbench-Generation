"""Generate strict JSON input vectors; render their Verilog harness in Python."""
import json
import re
from .patterns import module_info, validate_patterns, render_testbench


def patterns_schema(info):
    names = [s['name'] for s in info['signals'] if s['direction'] == 'input']
    return {'type':'object','properties':{'patterns':{'type':'array','items':{
        'type':'object','properties':{name:{'type':'integer'} for name in names},
        'required':names,'additionalProperties':False}}},
        'required':['patterns'],'additionalProperties':False}


def parse_pattern_response(response, info, allow_empty=False, limit=64):
    """Parse JSON, plus the previous fenced format; never evaluate expressions."""
    text = response.strip()
    if 'TEST_PATTERNS:' in text:
        text = text.split('TEST_PATTERNS:',1)[1].strip()
    if text.startswith('```'):
        match = re.fullmatch(r'```(?:json)?\s*\n?(.*?)\s*```',text,re.S|re.I)
        if not match:
            raise ValueError('Incomplete or malformed JSON code block')
        text = match[1]
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError('Patterns are not valid JSON at line %d, column %d. Use decimal integers, not Verilog/hex literals, expressions, comments or trailing commas.' %
                         (error.lineno,error.colno)) from None
    if isinstance(value,dict):
        if set(value) != {'patterns'}:
            raise ValueError('The JSON object must contain exactly a patterns array')
        value = value['patterns']
    if value == [] and allow_empty:
        return []
    return validate_patterns(value,info,limit=limit)


class TestbenchGenerator:
    def __init__(self,llm_client):
        self.llm_client = llm_client

    def generate_testbench(self,description,verilog_code):
        info = self._extract_module_info(verilog_code)
        names = [s['name'] for s in info['signals'] if s['direction']=='input']
        example = json.dumps({'patterns':[{name:0 for name in names}]})
        prompt = f'''Generate directed input patterns for this stateless combinational circuit.
Cover operations, corner cases, boundaries and representative combinations.
Return between 1 and 64 patterns. Use exhaustive enumeration only for tiny spaces.

Specification:
{description}

RTL under test (it may contain bugs; do not change it):
{verilog_code}

Input declarations: {info['inputs']}
Return exactly one JSON object, for example:
{example}
Every pattern must contain exactly all input signal names. Values must be plain
DECIMAL JSON integers within the declared widths, e.g. 15, not 0xf, 4'hf,
4'b1111, 1 << 3, ranges, comments, ellipses or arithmetic expressions.
Do not include Verilog, Markdown fences, expected outputs or test-number fields.
The JSON is authoritative: the host will render its own harness from it.
'''
        response = self.llm_client.generate(prompt,'You design digital verification experiments. Return strict JSON only.',
            max_tokens=6000,response_schema=patterns_schema(info))
        try:
            patterns = parse_pattern_response(response,info)
        except (ValueError,TypeError) as error:
            raise ValueError('Invalid initial test patterns: %s' % error) from None
        return dict(testbench_code=render_testbench(info,patterns),test_patterns=patterns,
                    module_info=info,raw_response=response,llm_testbench_code='')

    def refine_patterns(self,description,verilog_code,info,patterns,feedback,max_new=64):
        prompt = f'''Extend the input patterns using actual uncovered DUT behavior.
Do not change the RTL or golden specification. Return a JSON object with only
"patterns": an array with at most {max_new} additional input objects. Exactly all
input names and plain DECIMAL JSON integers. No Verilog, hex/binary literals,
expressions, comments, Markdown, expected outputs or test-number fields.
Do not repeat existing patterns. Address uncovered lines, both bit-transition
directions and expression truth tables. If no additional input can help, return
{{"patterns":[]}}. High structural coverage does not prove correctness.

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
        response = self.llm_client.generate(prompt,'Improve test coverage using measured reports. Return strict JSON only.',
            max_tokens=6000,response_schema=patterns_schema(info))
        return parse_pattern_response(response,info,allow_empty=True,limit=max_new)

    def _extract_module_info(self,verilog_code):
        if not verilog_code.strip():
            return dict(module_name='',inputs=[],outputs=[])
        return module_info(verilog_code)

    def _extract_section(self,text,marker,start_delim,end_delim):
        start = text.find(marker)
        if start < 0:return ''
        start = text.find(start_delim,start)
        if start < 0:return ''
        start += len(start_delim)
        end = text.find(end_delim,start)
        return text[start:end].strip() if end >= 0 else ''
