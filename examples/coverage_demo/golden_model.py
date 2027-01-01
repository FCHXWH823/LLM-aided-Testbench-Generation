# Authored demonstration oracle, not an LLM result.
def selectable_alu_golden(a, b, op):
    if op == 0:
        return {'y': (a + b) & 15}
    if op == 1:
        return {'y': (a - b) & 15}
    if op == 2:
        return {'y': a & b}
    return {'y': a ^ b}
