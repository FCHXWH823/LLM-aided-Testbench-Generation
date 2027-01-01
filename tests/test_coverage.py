import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from src.coverage_checker import CoverageChecker, parse_coverage, targets_met, validate_targets
from src.golden_model_generator import GoldenModelGenerator
from src.llm_client import LLMClient
from src.patterns import module_info, validate_patterns, render_testbench
from src.testbench_generator import TestbenchGenerator
from main import main


class TestCoverage(unittest.TestCase):
    def test_exact_counts_and_not_applicable_denominator(self):
        summary = ('Accumulated 1/2/3 33%\nAccumulated 0/0/0 100% 1/2/3 33%\n'
                   'Accumulated 0/0/0 100%\n')
        metrics = parse_coverage(summary)
        self.assertAlmostEqual(metrics['line']['percent'], 100/3)
        self.assertIsNone(metrics['logic']['percent'])
        self.assertFalse(targets_met(metrics, {'logic': 100}))
        self.assertFalse(targets_met(metrics, {'line': 33.34}))
        with self.assertRaises(ValueError):
            parse_coverage(summary.replace('1/2/3', '1/2/4'))
        with self.assertRaises(ValueError):
            parse_coverage('')

    def test_invalid_thresholds(self):
        for targets in [{}, {'bogus': 20}, {'line': 101}, {'line': float('nan')}, {'line': True}]:
            with self.assertRaises(ValueError):
                validate_targets(targets)

    def test_pattern_validation_and_signed_values(self):
        info = module_info('module x(input signed [3:0] a, b, output signed [3:0] y); assign y=a; endmodule')
        self.assertEqual([s['width'] for s in info['signals']], [4, 4, 4])
        self.assertEqual(validate_patterns([dict(a=-1,b=0),dict(a=15,b=0)],info), [dict(a=15,b=0)])
        for patterns in [[dict(a=16,b=0)], [dict(a=1)], [dict(a=True,b=0)], []]:
            with self.assertRaises(ValueError):
                validate_patterns(patterns, info)
        computed = GoldenModelGenerator(LLMClient()).compute_golden_outputs(
            "def x_golden(a,b):\n    return {'y': a}", [dict(a=15,b=0)], info)
        self.assertEqual(computed[0]['expected_outputs']['y'], -1)
        self.assertIn("y !== 4'hf", render_testbench(info, computed, checked=True))

    def test_unsupported_interfaces_fail_clearly(self):
        for code in ['module x(input [N:0] a,output y); endmodule',
                     'module x(input clk,output reg y); always @(posedge clk) y<=1; endmodule']:
            with self.assertRaises(ValueError):
                module_info(code)

    def test_golden_worker_rejects_external_access(self):
        worker = GoldenModelGenerator(LLMClient())
        for code in ['import os\ndef x_golden(a):\n return {}',
                     'def x_golden(a):\n return open("secret").read()']:
            with self.assertRaisesRegex(ValueError, 'Golden model evaluation failed'):
                worker.compute_golden_outputs(code, [dict(a=0)], dict(module_name='x'))

    def test_model_patterns_are_json_not_python_expressions(self):
        class Client:
            def generate(self, *args, **kwargs):
                return 'TEST_PATTERNS:\n```json\n[__import__("os")]\n```'
        with self.assertRaisesRegex(ValueError, 'Invalid initial test patterns'):
            TestbenchGenerator(Client()).generate_testbench('AND gate',
                'module and_gate(input a,b,output y); assign y=a&b; endmodule')

    def test_missing_tools_are_errors(self):
        with patch('src.coverage_checker.shutil.which', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'Missing EDA tools'):
                CoverageChecker().check_tools()

    @unittest.skipUnless(shutil.which('iverilog') and shutil.which('vvp'), 'Icarus required')
    def test_compile_and_timeout_errors_are_not_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            checker = CoverageChecker(timeout=0.5)
            broken = checker.run('invalid verilog', 'module tb; endmodule', 'dut',
                                 Path(temporary)/'compile', 1, coverage=False)
            self.assertEqual(broken['status'], 'compile_error')
            looping = checker.run('module dut; endmodule', 'module tb; initial forever #1; endmodule',
                                  'dut', Path(temporary)/'timeout', 1, coverage=False)
            self.assertEqual(looping['status'], 'simulation_error')
            self.assertTrue(looping['commands'][-1]['timed_out'])

    @unittest.skipUnless(all(shutil.which(s) for s in ['iverilog','vvp','covered']), 'EDA tools required')
    def test_cli_exit_codes(self):
        fixture = Path(__file__).resolve().parents[1]/'examples/coverage_demo'
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(main(['--replay', str(fixture), '--output', temporary+'/unmet']), 2)
            self.assertEqual(main(['--replay', str(fixture), '--output', temporary+'/pass',
                                   '--coverage-target', 'line=40']), 0)
            self.assertEqual(main(['--replay', str(fixture), '--output', temporary+'/simulation',
                                   '--no-coverage']), 0)


if __name__ == '__main__':
    unittest.main()
