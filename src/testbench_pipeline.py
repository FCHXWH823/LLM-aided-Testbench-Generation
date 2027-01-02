"""Generate, check, measure coverage, and refine without changing DUT or oracle."""
import hashlib
import json
from pathlib import Path
from .coverage_checker import CoverageChecker, targets_met, validate_targets
from .golden_model_generator import GoldenModelGenerator
from .llm_client import LLMClient, redact
from .patterns import module_info, render_testbench, validate_patterns
from .testbench_generator import TestbenchGenerator
from .testbench_updater import TestbenchUpdater


class TestbenchPipeline:
    def __init__(self, api_key=None, model="gpt-4.1-mini", provider="openai", llm_client=None):
        self.llm_client = llm_client if llm_client is not None else LLMClient(api_key, model, provider)
        self.testbench_gen = TestbenchGenerator(self.llm_client)
        self.golden_gen = GoldenModelGenerator(self.llm_client)
        self.testbench_updater = TestbenchUpdater(self.llm_client)

    def run(self, description, verilog_code, output_dir="output", coverage=True,
            targets=None, max_refinements=2, tool_timeout=30, saved_artifacts=None,
            refine_saved_artifacts=False):
        """New runs need a model; saved-artifact replay never calls a provider.

        A round contains ALL accumulated patterns. The golden model is generated
        once from the specification/interface, then frozen for every refinement.
        """
        targets = validate_targets({'line': 100} if targets is None else targets)
        if type(max_refinements) is not int or not 0 <= max_refinements <= 10:
            raise ValueError("max_refinements must be an integer between 0 and 10")
        if saved_artifacts and max_refinements and not refine_saved_artifacts:
            raise ValueError("Saved-artifact replay requires max_refinements=0")
        if refine_saved_artifacts and (not saved_artifacts or not coverage):
            raise ValueError('Refining saved artifacts requires a source and coverage checking')
        if (not saved_artifacts or refine_saved_artifacts) and not self.llm_client.is_available():
            raise ValueError("Configure an API key for generation, or use --replay for saved artifacts")
        info = module_info(verilog_code)
        checker = CoverageChecker(timeout=tool_timeout)
        versions = checker.check_tools(coverage)
        root = Path(output_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        if any(p.name != '.gitkeep' for p in root.iterdir()):
            raise ValueError("Choose a new/empty output directory to avoid mixing runs")
        key = getattr(self.llm_client, 'api_key', '') or ''

        def save(path, data):
            text = data if isinstance(data, str) else json.dumps(data, indent=2)
            (root / path).write_text(redact(text, key))

        history_start = len(getattr(self.llm_client, 'history', []))
        manifest = dict(status="running", coverage_enabled=coverage, targets=targets,
                        max_refinements=max_refinements, rounds=[], tool_versions=versions,
                        provenance=("live refinement of saved artifacts" if refine_saved_artifacts else
                                    "saved-artifact replay" if saved_artifacts else "live model generation"),
                        golden_model_review="Model-generated reference requires independent review; structural coverage is not a correctness proof.",
                        dut_sha256=hashlib.sha256(verilog_code.encode()).hexdigest())
        save('specification.txt', description)
        save('dut.v', verilog_code)
        save('module_info.json', info)
        save('run_summary.json', manifest)
        try:
            print('[1] Generate input patterns and stimulus')
            if saved_artifacts:
                source = Path(saved_artifacts)
                patterns = validate_patterns(json.loads((source/'test_patterns.json').read_text()), info)
                python_code = (source/'golden_model.py').read_text()
                initial = render_testbench(info, patterns)
            else:
                generated = self.testbench_gen.generate_testbench(description, verilog_code)
                patterns, initial = generated['test_patterns'], generated['testbench_code']
                save('llm_initial_response.txt', generated['raw_response'])
                if generated.get('llm_testbench_code'):
                    save('testbench_llm_initial.v', generated['llm_testbench_code'])
                print('[2] Generate Python golden model from specification and interface only')
                python_code = self.golden_gen.generate_python_model(description, info)
            save('testbench_initial.v', initial)
            save('golden_model.py', python_code)
            manifest['golden_sha256'] = hashlib.sha256(python_code.encode()).hexdigest()
            final_testbench, enriched = '', []
            for index in range(max_refinements + 1):
                print('[3–5] Round %d: compute golden outputs, render checks, simulate and measure coverage' % index)
                enriched = self.golden_gen.compute_golden_outputs(python_code, patterns, info)
                if len(enriched) != len(patterns) or any(p.get('expected_outputs') is None for p in enriched):
                    save('golden_errors.json', enriched)
                    raise ValueError('Golden evaluation failed; no test cases may be silently skipped')
                final_testbench = self.testbench_updater.update_testbench(initial, enriched, info)
                round_name = 'round-%02d' % index
                result = checker.run(verilog_code, final_testbench, info['module_name'], root/round_name,
                                     expected_tests=len(patterns), coverage=coverage)
                save(round_name+'/test_patterns.json', patterns)
                save(round_name+'/test_patterns_with_golden.json', enriched)
                save('test_patterns.json', patterns)
                save('test_patterns_with_golden.json', enriched)
                save('testbench_final.v', final_testbench)
                manifest['rounds'].append(dict(round=index, directory=round_name,
                    patterns=len(patterns), status=result['status'], checks=result['checks'],
                    coverage=result['coverage']))
                save('run_summary.json', manifest)
                # Mismatches stop refinement: do not fix the oracle to fit buggy RTL.
                if result['status'] != 'passed':
                    manifest['status'] = result['status']
                    break
                if not coverage:
                    manifest['status'] = 'simulation_passed'
                    break
                if targets_met(result['coverage'], targets):
                    manifest['status'] = 'targets_met'
                    break
                if index == max_refinements:
                    manifest['status'] = 'budget_exhausted'
                    break
                if any(result['coverage'][name]['percent'] is None for name in targets):
                    manifest['status'] = 'target_not_applicable'
                    break
                report = (root/round_name/'coverage_detail.rpt').read_text()
                feedback = json.dumps(result, indent=2) + '\nDetailed missed coverage:\n' + report
                save(round_name+'/feedback_prompt.txt', feedback)
                print('[6] Ask model for additional patterns using actual uncovered DUT evidence')
                additions = self.testbench_gen.refine_patterns(description, verilog_code, info, patterns, feedback)
                save(round_name+'/proposed_additions.json', additions)
                merged = validate_patterns(patterns+additions, info)
                if len(merged) == len(patterns):
                    manifest['status'] = 'no_new_patterns'
                    break
                patterns = merged
            save('run_summary.json', manifest)
            print('Flow result: %s; evidence: %s' % (manifest['status'], root))
            return dict(description=description, verilog_code=verilog_code, module_info=info,
                        initial_testbench=initial, python_golden_model=python_code,
                        final_testbench=final_testbench, test_patterns=patterns,
                        test_patterns_with_outputs=enriched, output_dir=str(root), summary=manifest)
        except Exception as error:
            manifest.update(status='error', error=redact(str(error), key))
            save('run_summary.json', manifest)
            raise
        finally:
            calls = getattr(self.llm_client, 'history', [])[history_start:]
            save('llm_calls.json', calls)
