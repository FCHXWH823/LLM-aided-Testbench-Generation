"""Validate and render the supported stateless combinational Verilog subset."""
import re

IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"


def module_info(code):
    cleaned = re.sub(r"/\*.*?\*/|//[^\n]*", "", code, flags=re.S)
    if len(re.findall(r"\bmodule\b", cleaned)) != 1:
        raise ValueError("Provide one self-contained module")
    match = re.search(r"\bmodule\s+(" + IDENTIFIER + r")\s*\((.*?)\)\s*;", cleaned, re.S)
    if not match:
        raise ValueError("Use an ANSI header with literal numeric port widths; parameters are not supported")
    signals, direction, width, signed, packed = [], None, 1, False, ""
    for item in match[2].split(","):
        item = item.strip()
        declaration = re.match(r"^(input|output)\b(.*)$", item, re.S)
        if declaration:
            direction, item = declaration[1], declaration[2].strip()
            width, signed, packed = 1, bool(re.search(r"\bsigned\b", item)), ""
            item = re.sub(r"\b(?:wire|reg|logic|signed|unsigned)\b", "", item).strip()
            vector = re.match(r"\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*(.*)", item, re.S)
            if vector:
                width = abs(int(vector[1]) - int(vector[2])) + 1
                packed, item = "[%s:%s] " % (vector[1], vector[2]), vector[3].strip()
        if not direction or not re.fullmatch(IDENTIFIER, item) or not 1 <= width <= 1024:
            raise ValueError("Unsupported port declaration: " + item)
        signals.append(dict(name=item, direction=direction, width=width, signed=signed,
                            declaration=("signed " if signed else "") + packed + item))
    names = [signal["name"] for signal in signals]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate port names")
    if set(names) & {'tests', 'failed', 'dut', 'tb'}:
        raise ValueError('Port name conflicts with the generated harness: tests, failed, dut, tb')
    if not any(s["direction"] == "input" for s in signals) or not any(s["direction"] == "output" for s in signals):
        raise ValueError("At least one input and one output are required")
    if re.search(r"\b(?:posedge|negedge|initial|always_ff|always_latch)\b", cleaned):
        raise ValueError("The automated pattern harness supports stateless combinational modules only")
    return dict(module_name=match[1], signals=signals,
                inputs=[s["declaration"] for s in signals if s["direction"] == "input"],
                outputs=[s["declaration"] for s in signals if s["direction"] == "output"])


def validate_patterns(patterns, info, limit=4096):
    if not isinstance(patterns, list) or not 1 <= len(patterns) <= limit:
        raise ValueError("Provide between 1 and %d input patterns" % limit)
    inputs = {s["name"]: s for s in info["signals"] if s["direction"] == "input"}
    result, seen = [], set()
    for index, pattern in enumerate(patterns):
        if not isinstance(pattern, dict) or set(pattern) != set(inputs):
            raise ValueError("Pattern %d must contain exactly the input names" % index)
        normalized = {}
        for name, value in pattern.items():
            if isinstance(value, str) and re.fullmatch(r"[01]+", value):
                value = int(value, 2)
            bits, signed = inputs[name]["width"], inputs[name]["signed"]
            lower = -(1 << (bits - 1)) if signed else 0
            if type(value) is not int or not lower <= value < (1 << bits):
                raise ValueError("Pattern %d: %s is not a representable bit vector" % (index, name))
            normalized[name] = value & ((1 << bits) - 1)
        key = tuple(normalized[name] for name in inputs)
        if key not in seen:
            seen.add(key)
            result.append(normalized)
    return result


def render_testbench(info, patterns, checked=False):
    """Generate stimulus and checks from exactly the same validated JSON patterns."""
    lines = ["`timescale 1ns/1ps", "module tb;"]
    for signal in info["signals"]:
        lines.append("  %s %s;" % ("reg" if signal["direction"] == "input" else "wire", signal["declaration"]))
    lines += ["  integer tests, failed;", "  %s dut(%s);" % (info["module_name"],
              ", ".join(".%s(%s)" % (s["name"], s["name"]) for s in info["signals"])),
              "  initial begin", '    $dumpfile("waveform_raw.vcd");',
              "    $dumpvars(0, tb.dut);", "    tests = 0; failed = 0;"]
    inputs = [s for s in info["signals"] if s["direction"] == "input"]
    outputs = [s for s in info["signals"] if s["direction"] == "output"]
    for index, pattern in enumerate(patterns):
        values = pattern.get("inputs", pattern)
        lines.append("    " + " ".join("%s = %d'h%x;" %
                     (s["name"], s["width"], values[s["name"]] & ((1 << s["width"]) - 1)) for s in inputs))
        lines += ["    #10;", "    tests = tests + 1;"]
        if checked:
            expected = pattern.get("expected_outputs")
            if not isinstance(expected, dict) or set(expected) != {s["name"] for s in outputs}:
                raise ValueError("Golden model must return exactly all output names for every pattern")
            terms = []
            for signal in outputs:
                value, width = expected[signal["name"]], signal["width"]
                if isinstance(value, bool):
                    value = int(value)
                lower = -(1 << (width - 1)) if signal["signed"] else 0
                upper = 1 << (width - 1) if signal["signed"] else 1 << width
                if type(value) is not int or not lower <= value < upper:
                    raise ValueError("Golden output %s is outside its declared range" % signal["name"])
                terms.append("(%s !== %d'h%x)" % (signal["name"], width, value & ((1 << width) - 1)))
            lines += ["    if (%s) begin" % " || ".join(terms), "      failed = failed + 1;",
                      '      $display("FAIL pattern=%d");' % index, "    end"]
    lines += ['    $display("SUMMARY tests=%0d failed=%0d", tests, failed);']
    if checked:
        lines.append('    if (failed != 0) $fatal(1, "Golden comparison failed");')
    return "\n".join(lines + ["    $finish;", "  end", "endmodule", ""])
