"""Pipeline regressions with genuine Icarus/Covered execution, no paid requests."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from src.llm_client import LLMClient
from src.testbench_pipeline import TestbenchPipeline

FIXTURE = Path(__file__).resolve().parents[1]/'examples/coverage_demo'
TOOLS = all(shutil.which(name) for name in ['iverilog', 'vvp', 'covered'])


class FixtureLLM:
    """Labeled test double: EDA tools remain real, responses are authored fixtures."""
    api_key = 'test-only-credential'
    history = []

    def __init__(self, refinement=None, golden=None):
        self.history, self.refinement = [], refinement
        self.golden = golden or (FIXTURE/'golden_model.py').read_text()

    def is_available(self):
        return True

    def generate(self, prompt, system_prompt=None, **kwargs):
        self.history.append(dict(prompt=prompt, system=system_prompt))
        if 'Generate directed input patterns' in prompt:
            return 'TESTBENCH_CODE:\n```verilog\n// authored test fixture\n```\nTEST_PATTERNS:\n```json\n' + (FIXTURE/'test_patterns.json').read_text() + '\n```'
        if 'additional input objects' in prompt:
            return json.dumps(self.refinement if self.refinement is not None else
                              json.loads((FIXTURE/'extended_patterns.json').read_text()))
        return self.golden


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='tb test with spaces ')
        self.root = Path(self.temporary.name)
        self.code = (FIXTURE/'dut.v').read_text()
        self.spec = (FIXTURE/'specification.txt').read_text()

    def tearDown(self):
        self.temporary.cleanup()

    def test_missing_key_does_not_report_mock_success(self):
        with patch.dict('os.environ', {}, clear=True):
            with self.assertRaisesRegex(ValueError, 'API key'):
                TestbenchPipeline().run(self.spec, self.code, self.root/'no-key')

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_saved_baseline_real_coverage_and_no_model_requests(self):
        client = FixtureLLM()
        result = TestbenchPipeline(llm_client=client).run(self.spec, self.code,
            self.root/'replay', saved_artifacts=FIXTURE, max_refinements=0)
        self.assertEqual(result['summary']['status'], 'budget_exhausted')
        self.assertEqual(result['summary']['rounds'][0]['coverage']['line']['hit'], 2)
        self.assertEqual(result['summary']['rounds'][0]['coverage']['line']['total'], 5)
        self.assertEqual(client.history, [])
        self.assertTrue((self.root/'replay/round-00/coverage_detail.rpt').is_file())
        with self.assertRaisesRegex(ValueError, 'empty output'):
            TestbenchPipeline(llm_client=client).run(self.spec, self.code,
                self.root/'replay', saved_artifacts=FIXTURE, max_refinements=0)

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_feedback_refinement_keeps_oracle_dut_and_old_patterns(self):
        client = FixtureLLM()
        result = TestbenchPipeline(llm_client=client).run(self.spec, self.code,
            self.root/'refined', max_refinements=1)
        summary = result['summary']
        self.assertEqual(summary['status'], 'targets_met')
        self.assertEqual(len(summary['rounds']), 2)
        self.assertEqual(summary['rounds'][1]['coverage']['line']['percent'], 100)
        self.assertEqual(summary['rounds'][1]['checks']['failed'], 0)
        self.assertEqual(len(client.history), 3)  # patterns, oracle, feedback
        self.assertIn('Missed Lines', client.history[-1]['prompt'])
        self.assertIn('"percent": 40.0', client.history[-1]['prompt'])
        for index in range(2):
            self.assertEqual((self.root/f'refined/round-{index:02d}/dut.v').read_text(), self.code)
        baseline = json.loads((FIXTURE/'test_patterns.json').read_text())
        self.assertTrue(all(p in result['test_patterns'] for p in baseline))
        expected_oracle = TestbenchPipeline(llm_client=client).golden_gen._extract_python_code(client.golden)
        self.assertEqual(result['python_golden_model'], expected_oracle)
        self.assertEqual((self.root/'refined/golden_model.py').read_text(), expected_oracle)

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_functional_failure_is_not_repaired_by_changing_tests(self):
        client = FixtureLLM()
        buggy = self.code.replace('0: y = a + b;', '0: y = a ^ b;')
        # Make the existing baseline expose the changed addition.
        client.refinement = []
        result = TestbenchPipeline(llm_client=client).run(self.spec, buggy,
            self.root/'bug', max_refinements=2)
        self.assertEqual(result['summary']['status'], 'functional_failure')
        self.assertGreater(result['summary']['rounds'][0]['checks']['failed'], 0)
        self.assertIsNotNone(result['summary']['rounds'][0]['coverage'])
        self.assertEqual(len(client.history), 2)

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_no_new_patterns_stops_without_unbounded_calls(self):
        client = FixtureLLM(refinement=[])
        result = TestbenchPipeline(llm_client=client).run(self.spec, self.code,
            self.root/'stalled', max_refinements=4)
        self.assertEqual(result['summary']['status'], 'no_new_patterns')
        self.assertEqual(len(client.history), 3)

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_live_refinement_of_saved_artifacts_only_calls_for_new_patterns(self):
        client = FixtureLLM()
        result = TestbenchPipeline(llm_client=client).run(self.spec, self.code,
            self.root/'refine-saved', saved_artifacts=FIXTURE,
            refine_saved_artifacts=True, max_refinements=1)
        self.assertEqual(result['summary']['status'], 'targets_met')
        self.assertEqual(len(client.history), 1)
        self.assertIn('Actual EDA feedback', client.history[0]['prompt'])
        self.assertEqual(result['python_golden_model'], (FIXTURE/'golden_model.py').read_text())
        self.assertEqual(result['summary']['provenance'], 'live refinement of saved artifacts')

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_refinement_budget_zero_does_not_make_feedback_requests(self):
        client = FixtureLLM()
        result = TestbenchPipeline(llm_client=client).run(self.spec, self.code,
            self.root/'zero-budget', max_refinements=0)
        self.assertEqual(result['summary']['status'], 'budget_exhausted')
        self.assertEqual(len(client.history), 2)

    @unittest.skipUnless(TOOLS, 'Icarus and Covered required')
    def test_oracle_errors_are_not_silently_dropped(self):
        client = FixtureLLM(golden='def selectable_alu_golden(a,b,op):\n    raise ValueError("review oracle")')
        with self.assertRaisesRegex(ValueError, 'Golden evaluation failed'):
            TestbenchPipeline(llm_client=client).run(self.spec, self.code, self.root/'golden-error')
        summary = json.loads((self.root/'golden-error/run_summary.json').read_text())
        self.assertEqual(summary['status'], 'error')
        self.assertFalse((self.root/'golden-error/testbench_final.v').exists())


if __name__ == '__main__':
    unittest.main()
