import unittest
from unittest.mock import Mock
from src.testbench_generator import TestbenchGenerator,parse_pattern_response,patterns_schema
from src.patterns import module_info

RTL='module mux(input a,b,sel,output y); assign y=sel?b:a; endmodule'

class PatternJsonTests(unittest.TestCase):
 def setUp(self):self.info=module_info(RTL)
 def test_strict_json_and_legacy_arrays_parse_without_inventing_values(self):
  for text in ['{"patterns":[{"a":0,"b":1,"sel":0}]}','[{"a":0,"b":1,"sel":0}]','```json\n{"patterns":[{"a":0,"b":1,"sel":0}]}\n```','TESTBENCH_CODE:\n```verilog\n// old reply\n```\nTEST_PATTERNS:\n```json\n[{"a":0,"b":1,"sel":0}]\n```']:
   self.assertEqual(parse_pattern_response(text,self.info),[dict(a=0,b=1,sel=0)])
 def test_verilog_hex_expressions_and_trailing_commas_are_rejected(self):
  for bad in ["4'b0",'0x0','1<<0','0,']:
   with self.assertRaisesRegex(ValueError,'not valid JSON'):
    parse_pattern_response('{"patterns":[{"a":'+bad+',"b":1,"sel":0}]}',self.info)
 def test_schema_is_derived_from_actual_input_ports(self):
  schema=patterns_schema(self.info)
  self.assertEqual(schema['properties']['patterns']['items']['required'],['a','b','sel'])
  self.assertFalse(schema['properties']['patterns']['items']['additionalProperties'])
 def test_only_one_model_call_and_no_llm_verilog_required(self):
  client=Mock();client.generate.return_value='{"patterns":[{"a":0,"b":1,"sel":0}]}'
  result=TestbenchGenerator(client).generate_testbench('A mux',RTL)
  self.assertEqual(client.generate.call_count,1)
  self.assertIn('response_schema',client.generate.call_args.kwargs)
  self.assertEqual(result['llm_testbench_code'],'')
  self.assertIn('module tb;',result['testbench_code'])
 def test_refinement_may_stop_with_empty_array(self):
  self.assertEqual(parse_pattern_response('{"patterns":[]}',self.info,allow_empty=True),[])
  with self.assertRaises(ValueError):parse_pattern_response('{"patterns":[]}',self.info)

if __name__=='__main__':unittest.main()
