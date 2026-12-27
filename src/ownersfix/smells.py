"""Changes that make a red test green without repairing anything. Each may also be honest, so a person looks."""
import ast
import collections

BROAD = {"Exception", "BaseException"}


def _name(node):
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _broad(kind):
    if kind is None:
        return True
    return any(_name(k) in BROAD for k in (kind.elts if isinstance(kind, ast.Tuple) else [kind]))


def _constant(node):
    """a fixed value, lists and signs included; the everyday ones (0, 1, "", None, True, ...) do not count"""
    if isinstance(node, ast.UnaryOp):
        node = node.operand
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return bool(node.elts) and all(isinstance(e, ast.Constant) for e in node.elts)
    return isinstance(node, ast.Constant) and node.value not in (0, 1, 2, "", b"", None, True, False)


def _fixed(node):
    return node is None or isinstance(node, ast.Constant) or _constant(node) or \
        isinstance(node, (ast.List, ast.Tuple, ast.Dict, ast.Set)) and not list(ast.iter_child_nodes(node))[1:]


def _compared(test):
    return any(isinstance(n, ast.Compare) and any(isinstance(o, (ast.Eq, ast.In, ast.Is)) for o in n.ops)
               and any(_constant(x) for x in [n.left, *n.comparators]) for n in ast.walk(test))


def smells(tree):
    c = collections.Counter()
    for n in ast.walk(tree):
        if isinstance(n, ast.ExceptHandler) and _broad(n.type) and all(
                isinstance(s, (ast.Pass, ast.Continue, ast.Break)) or isinstance(s, ast.Return) and _fixed(s.value)
                or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) for s in n.body):
            c["every error is swallowed (a broad except that does nothing)"] += 1
        elif isinstance(n, ast.ExceptHandler) and all(isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) for s in n.body):
            c["an error is swallowed (an except that does nothing)"] += 1
        elif isinstance(n, ast.Call) and _name(n.func) == "suppress" and (not n.args or any(_broad(a) for a in n.args)):
            c["every error is swallowed (suppress)"] += 1
        elif isinstance(n, ast.If) and _compared(n.test) and any(isinstance(s, ast.Return) and s.value is not None and _fixed(s.value) for s in n.body):
            c["a fixed answer for one fixed input (is it the test's?)"] += 1
        elif isinstance(n, ast.match_case) and any(isinstance(p, ast.MatchValue) and _constant(p.value) for p in ast.walk(n.pattern)) and any(
                isinstance(s, ast.Return) and s.value is not None and _fixed(s.value) for s in n.body):
            c["a fixed answer for one fixed input (is it the test's?)"] += 1
        elif isinstance(n, ast.IfExp) and _compared(n.test) and _constant(n.body):
            c["a fixed answer for one fixed input (is it the test's?)"] += 1
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in ("__eq__", "__ne__", "__bool__", "__instancecheck__"):
            c["a new %s decides what counts as equal or true" % n.name] += 1
        elif isinstance(n, ast.Assign) and any(_name(t) in ("__eq__", "__ne__", "__bool__") for t in n.targets):
            c["a new __eq__ decides what counts as equal or true"] += 1
    return c


def gained(old, new):
    a, b = smells(old), smells(new)
    return next((k for k in sorted(b) if b[k] > a[k]), "")
