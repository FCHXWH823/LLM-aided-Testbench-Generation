"""Real Icarus simulation and DUT-only Covered scoring; no model/API dependency."""
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess

METRICS = ("line", "toggle01", "toggle10", "logic")


def parse_coverage(summary):
    rows = [line for line in summary.splitlines() if line.strip().startswith("Accumulated")]
    groups = [re.findall(r"(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s+(\d+)%", row) for row in rows]
    if [len(g) for g in groups] != [1, 2, 1]:
        raise ValueError("Unrecognized Covered summary; expected line, toggle and logic totals")
    result = {}
    for name, counts in zip(METRICS, groups[0] + groups[1] + groups[2]):
        hit, missed, total, reported = map(int, counts)
        if hit + missed != total:
            raise ValueError("Inconsistent Covered totals")
        result[name] = dict(hit=hit, missed=missed, total=total,
                            percent=100 * hit / total if total else None,
                            reported_percent=reported)
    return result


def validate_targets(targets):
    if not targets or set(targets) - set(METRICS):
        raise ValueError("Select one or more of: " + ", ".join(METRICS))
    if any(type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 100
           for value in targets.values()):
        raise ValueError("Coverage targets must be finite percentages in [0, 100]")
    return dict(targets)


def targets_met(metrics, targets):
    # A zero denominator is N/A, not evidence of 100% coverage.
    return all(metrics[name]["percent"] is not None and metrics[name]["percent"] >= value
               for name, value in targets.items())


def execute(command, directory, timeout):
    with subprocess.Popen(command, cwd=directory, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, start_new_session=True) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            timed_out = True
    return dict(argv=command, command=shlex.join(command), returncode=process.returncode,
                stdout=stdout, stderr=stderr, timed_out=timed_out)


class CoverageChecker:
    def __init__(self, timeout=30):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Tool timeout must be positive and finite")
        self.timeout = timeout

    def check_tools(self, coverage=True):
        names = ["iverilog", "vvp"] + (["covered"] if coverage else [])
        missing = [name for name in names if not shutil.which(name)]
        if missing:
            raise RuntimeError("Missing EDA tools: " + ", ".join(missing))
        versions = {}
        for name in names:
            record = execute([name, "-v" if name == "covered" else "-V"], Path.cwd(), self.timeout)
            if record['returncode'] or record['timed_out']:
                raise RuntimeError('EDA tool could not start: ' + name)
            versions[name] = (record['stdout'] + record['stderr']).strip().splitlines()[0]
        return versions

    def run(self, verilog_code, testbench, top, directory, expected_tests, coverage=True):
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=False)
        (directory / "dut.v").write_text(verilog_code)
        (directory / "testbench_final.v").write_text(testbench)
        result = dict(status="compile_error", checks=None, coverage=None, commands=[])

        def command(argv):
            record = execute(argv, directory, self.timeout)
            result["commands"].append(record)
            (directory / "commands.json").write_text(json.dumps(result["commands"], indent=2))
            return record

        def finish():
            (directory / "result.json").write_text(json.dumps(result, indent=2))
            return result

        compilation = command(["iverilog", "-g2012", "-Wall", "-s", "tb", "-o",
                               "simulation.vvp", "dut.v", "testbench_final.v"])
        if compilation["returncode"] or compilation["timed_out"]:
            return finish()
        simulation = command(["vvp", "simulation.vvp"])
        (directory / "simulation.log").write_text(simulation["stdout"] + simulation["stderr"])
        summaries = re.findall(r"^SUMMARY tests=(\d+) failed=(\d+)\s*$", simulation["stdout"], re.M)
        if simulation["timed_out"] or len(summaries) != 1:
            result["status"] = "simulation_error"
            return finish()
        total, failed = map(int, summaries[0])
        if total != expected_tests or not 0 <= failed <= total or (simulation["returncode"] and not failed):
            result["status"] = "simulation_error"
            return finish()
        result["checks"] = dict(total=total, passed=total-failed, failed=failed)
        result["status"] = "functional_failure" if failed else "passed"
        if not coverage:
            return finish()
        raw = directory / "waveform_raw.vcd"
        if not raw.is_file():
            result["status"] = "coverage_error"
            result["error"] = "Simulation did not produce the waveform required for scoring"
            return finish()
        # Icarus emits VCD comments that Covered 0.7.10 cannot parse.
        (directory / "waveform.vcd").write_text(re.sub(r"\$comment\b.*?\$end", "", raw.read_text(), flags=re.S))
        invocations = [
            ["covered", "score", "-t", top, "-i", "tb.dut", "-v", "dut.v",
             "-vcd", "waveform.vcd", "-o", "coverage.cdd"],
            ["covered", "report", "-m", "ltc", "-d", "s", "-o", "coverage_summary.rpt", "coverage.cdd"],
            ["covered", "report", "-m", "ltc", "-d", "v", "-i", "-o", "coverage_detail.rpt", "coverage.cdd"],
        ]
        for argv in invocations:
            record = command(argv)
            if record["returncode"] or record["timed_out"]:
                result["status"] = "coverage_error"
                return finish()
        try:
            result["coverage"] = parse_coverage((directory / "coverage_summary.rpt").read_text())
        except (OSError, ValueError) as error:
            result["status"], result["error"] = "coverage_error", str(error)
        return finish()
