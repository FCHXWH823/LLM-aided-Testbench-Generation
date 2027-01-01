"""Add deterministic checks for every golden output; no extra model call needed."""
from .patterns import render_testbench


class TestbenchUpdater:
    def __init__(self, llm_client):
        self.llm_client = llm_client

    def update_testbench(self, testbench_code, test_patterns_with_outputs, module_info):
        # Re-render from the same validated patterns used for coverage stimulus.
        # This avoids guessing where an LLM placed $display/$finish statements.
        return render_testbench(module_info, test_patterns_with_outputs, checked=True)
