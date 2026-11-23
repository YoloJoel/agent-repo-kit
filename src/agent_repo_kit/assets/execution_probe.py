"""Execute a Python test command and retain actual assertion line observations.

This adapter does not prove assertion semantics. It preserves failed/uncalled assertions,
and supports Python script, -m and the common exec(open(...).read()) command form.
"""
import ast
import contextvars
import dis
import json
import os
from pathlib import Path
import runpy
import sys
import traceback
import unittest


def main():
    output, root, encoded, roots = sys.argv[1:5]
    args = json.loads(encoded)
    root = Path(root).resolve()
    test_roots = [root / value for value in json.loads(roots)]
    assertions, active = {}, {}
    passed, failed = set(), set()
    outcomes = contextvars.ContextVar('assertion_outcomes', default=(passed, failed))
    original_run = unittest.TestCase.run
    inline_path = root / '@command.py'

    def source(filename):
        path = Path(filename)
        if not path.is_absolute():
            path = Path.cwd() / path
        path = path.resolve()
        if path == inline_path and path in assertions:
            return path
        if not path.is_relative_to(root) or not any(path == t or path.is_relative_to(t) for t in test_roots):
            return None
        if path not in assertions:
            try:
                tree = ast.parse(path.read_text(encoding='utf-8'))
                assertions[path] = {node.lineno: node.end_lineno for node in ast.walk(tree)
                                    if isinstance(node, ast.Assert) or isinstance(node, ast.Expr)
                                    and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
                                    and node.value.func.attr.startswith('assert')}
            except (OSError, SyntaxError, UnicodeError):
                assertions[path] = {}
        return path

    # Enumerate before execution so skipped/never-called assertions remain observable.
    for directory in test_roots:
        for path in ([directory] if directory.is_file() else directory.rglob('*.py')):
            source(str(path))

    def run_case(test, result=None):
        # Native unittest can skip the whole test after one of its assertions ran.
        # Keep per-invocation observations so a skip cannot erase another run of the same line.
        local_passed, local_failed = set(), set()
        parent_passed, parent_failed = outcomes.get()
        token = outcomes.set((local_passed, local_failed))
        prior_skips = len(getattr(result, 'skipped', []))
        try:
            result = original_run(test, result)
            new_skips = getattr(result, 'skipped', [])[prior_skips:]
            if not any(skipped is test for skipped, _ in new_skips):
                parent_passed.update(local_passed)
                parent_failed.update(local_failed)
            return result
        finally:
            outcomes.reset(token)

    def trace(frame, event, arg):
        path = source(frame.f_code.co_filename)
        if path is None or frame.f_code.co_name in {'<genexpr>', '<listcomp>', '<setcomp>', '<dictcomp>', '<lambda>'}:
            return None
        previous = active.get(frame)
        if event == 'line':
            line = frame.f_lineno
            start = next((a for a, b in assertions[path].items() if a <= line <= b), None)
            current = (path, start) if start is not None else None
            if previous != current:
                if previous is not None:
                    outcomes.get()[0].add(active.pop(frame))
                if current is not None:
                    active[frame] = current
        elif previous is not None and event in {'exception', 'return'}:
            opcode = dis.opname[frame.f_code.co_code[frame.f_lasti]]
            if event == 'exception':
                exc = arg[1]
                # Delegated iteration can finish normally inside an await/yield from.
                if opcode == 'SEND' and isinstance(exc, StopIteration):
                    return trace
                active.pop(frame)
                if not isinstance(exc, (unittest.SkipTest, GeneratorExit)):
                    outcomes.get()[1].add(previous)
            elif opcode in {'RETURN_VALUE', 'RETURN_CONST'}:
                outcomes.get()[0].add(active.pop(frame))
            # A yield also emits a return event. Depending on Python version its
            # offset points at YIELD_VALUE or the following RESUME. Keep it pending.
        return trace

    status = 0
    sys.path.insert(0, str(Path.cwd()))
    try:
        unittest.TestCase.run = run_case
        sys.settrace(trace)
        if args[0] == '-m':
            sys.argv = args[1:]
            runpy.run_module(args[1], run_name='__main__', alter_sys=True)
        elif args[0] == '-c':
            sys.argv = ['-c', *args[2:]]
            code, filename = args[1], str(inline_path)
            # Preserve the original exec command's globals and argv, while assigning
            # the actual test filename to the code object used for line observations.
            tree = ast.parse(code)
            if len(tree.body) == 1 and isinstance(tree.body[0], ast.Expr):
                call = tree.body[0].value
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == 'exec' and len(call.args) == 1:
                    read = call.args[0]
                    if isinstance(read, ast.Call) and isinstance(read.func, ast.Attribute) and read.func.attr == 'read' and not read.args:
                        opening = read.func.value
                        if isinstance(opening, ast.Call) and isinstance(opening.func, ast.Name) and opening.func.id == 'open' and opening.args and isinstance(opening.args[0], ast.Constant) and isinstance(opening.args[0].value, str):
                            filename = str(Path(opening.args[0].value).resolve())
                            code = Path(filename).read_text(encoding='utf-8')
            if filename == str(inline_path):
                assertions[inline_path] = {node.lineno: node.end_lineno for node in ast.walk(tree) if isinstance(node, ast.Assert)}
            exec(compile(code, filename, 'exec'), {'__name__': '__main__', '__builtins__': __builtins__})
        elif args and not args[0].startswith('-'):
            sys.argv = args
            sys.path[0] = str(Path(args[0]).resolve().parent)
            runpy.run_path(args[0], run_name='__main__')
        else:
            raise ValueError('Unsupported Python flags; use an explicit test report adapter')
    except SystemExit as exc:
        status = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException:
        traceback.print_exc()
        status = 1
    finally:
        sys.settrace(None)
        unittest.TestCase.run = original_run
        cases = [{'id': path.relative_to(root).as_posix() + ':L' + str(line),
                  'status': 'FAIL' if (path, line) in failed else 'PASS' if (path, line) in passed else 'NOT_RUN'}
                 for path, lines in sorted(assertions.items()) for line in sorted(lines)]
        Path(output).write_text(json.dumps({'schema_version': 1, 'run_id': os.environ['ARK_RUN_ID'],
                                           'adapter': 'python-assertion-trace', 'cases': cases}), encoding='utf-8')
    return status


if __name__ == '__main__':
    raise SystemExit(main())
