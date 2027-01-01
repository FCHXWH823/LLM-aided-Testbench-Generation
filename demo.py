#!/usr/bin/env python3
"""Offline educational baseline; exits 2 when the coverage target is unmet."""
import sys
from pathlib import Path
from main import main

if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    sys.exit(main(['--replay', str(root/'examples/coverage_demo'),
                   '--output', str(root/'demo_output/coverage-baseline')] + sys.argv[1:]))
