"""Constrained pure-Python golden evaluation in a short-lived child process.

This is a resource-limited educational runner, not an OS security sandbox.
"""
import ast
import json
import sys


def run(request):
    tree = ast.parse(request['code'])
    allowed = dict(abs=abs, min=min, max=max, int=int, bool=bool, sum=sum, len=len,
                   range=range, enumerate=enumerate, zip=zip, pow=pow, divmod=divmod,
                   dict=dict, list=list, tuple=tuple, set=set, sorted=sorted,
                   all=all, any=any, ValueError=ValueError)
    functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            raise ValueError('Golden source must contain only pure function definitions')
        if node.decorator_list or node.returns or any(arg.annotation for arg in node.args.args):
            raise ValueError('Use plain functions without decorators or annotations')
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Attribute, ast.Global, ast.Nonlocal,
                             ast.ClassDef, ast.AsyncFunctionDef, ast.With, ast.AsyncWith)):
            raise ValueError('Golden source must use pure arithmetic without imports or attributes')
        if isinstance(node, ast.Name) and node.id.startswith('__'):
            raise ValueError('Dunder names are not supported')
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in set(allowed) | functions):
            raise ValueError('Unsupported function call in golden source')
    namespace = {'__builtins__': allowed}
    exec(compile(tree, '<golden_model>', 'exec'), namespace)
    golden = namespace[request['function']]
    results = []
    for pattern in request['patterns']:
        inputs = dict(pattern.get('inputs', pattern))
        for signal in request.get('signals', []):
            if signal['direction'] == 'input' and signal['signed'] and inputs[signal['name']] >= 1 << (signal['width']-1):
                inputs[signal['name']] -= 1 << signal['width']
        item = dict(pattern)
        try:
            item['expected_outputs'] = golden(**inputs)
        except Exception as error:
            item.update(expected_outputs=None, error=str(error))
        results.append(item)
    return results


if __name__ == '__main__':
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        resource.setrlimit(resource.RLIMIT_AS, (256*1024*1024, 256*1024*1024))
        resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024*1024, 16*1024*1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    except ImportError:
        pass
    try:
        print(json.dumps({'results': run(json.load(sys.stdin))}))
    except Exception as error:
        print(json.dumps({'error': str(error)}))
        sys.exit(1)
