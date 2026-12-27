"""Weighs a change of old tests: did a check become weaker, only different, or stay as strong?

addonly.py knows one answer: nothing old may change. That is safe and stops nearly every honest repair. This module is asked
only after addonly.py has said no, and gives one of three answers for each old test:

    nothing    every old check is still there and as strong, whatever else moved
    ASK        different, and nobody can tell from the code alone whether that is right (another expected value, another input)
    REFUSED    weaker: a check, a case or a test is gone, skipped, swallowed, cannot be reached, or says less than before

How: the checks of the old and the new function are listed, each with how much it says (LEVEL), about what, and under which
conditions it runs. Local names that are set once are replaced by their value, so moving a value into a variable is no change.
"""
import ast
import builtins
import collections
import copy
import difflib
import re

from . import addonly
from .addonly import FUNC, NO_CASES, RESERVED, last_name

REFUSED, ASK = "refused", "ask a person"
SKIPS = re.compile(r"^(skip|skipif|skipunless|skiptest|xfail|expectedfailure|importorskip|nottest|quarantine\w*|flaky)$", re.I)
CHECKER = re.compile(r"^(assert|check|verify|expect|ensure|must)", re.I)
HOOKS = re.compile(r"^(pytest_\w+|setup\w*|teardown\w*|setUp\w*|tearDown\w*|load_tests|collect_ignore\w*|__\w+__|_?testing)$")
STOPS = {"_exit", "abort", "kill", "killpg", "execv", "execve", "execl", "execle", "execlp", "execlpe", "execvp", "execvpe", "fork", "forkpty",
         "pthread_kill", "raise_signal"}
BROAD = {"Exception", "BaseException"}
# how much a check says, 6 = one exact value ... 1 = nearly nothing, 0 = always true
LEVEL = {"assertEqual": 6, "assertDictEqual": 6, "assertListEqual": 6, "assertTupleEqual": 6, "assertSetEqual": 6, "assertSequenceEqual": 6,
         "assertMultiLineEqual": 6, "assertCountEqual": 5, "assertIs": 5, "assertIsNone": 5, "assertAlmostEqual": 5, "assertIn": 4, "assertRegex": 4,
         "assertNotIn": 3, "assertGreater": 3, "assertGreaterEqual": 3, "assertLess": 3, "assertLessEqual": 3, "assertIsInstance": 3,
         "assertNotEqual": 2, "assertIsNot": 2, "assertIsNotNone": 1,
         "assert_called_once_with": 6, "assert_awaited_once_with": 6, "assert_called_with": 5, "assert_not_called": 5, "assert_has_calls": 4,
         "assert_any_call": 4, "assert_called_once": 3, "assert_called": 2, "assert_array_equal": 6, "assert_allclose": 5}
OPS = {ast.Eq: 6, ast.Is: 5, ast.In: 4, ast.NotIn: 3, ast.Lt: 3, ast.LtE: 3, ast.Gt: 3, ast.GtE: 3, ast.NotEq: 2, ast.IsNot: 2}
ERRORS = {"raises", "warns", "assertRaises", "assertRaisesRegex", "assertWarns", "assertWarnsRegex", "assertLogs", "deprecated_call"}

OWN_CHECK = re.compile(r"test|check|verify|assert", re.I)         # a function pytest does not collect, but a runner of one's own may call
RECORDERS = re.compile(r"^(rec|record|ok|chk)$|" + CHECKER.pattern, re.I)

Check = collections.namedtuple("Check", "level about says when line node")


class Plain(ast.NodeTransformer):
    """the code without what does not run: docstrings, annotations, a print"""

    def visit_FunctionDef(self, n):
        self.generic_visit(n)
        n.returns, n.type_comment = None, None
        for a in ast.walk(n.args):
            if isinstance(a, ast.arg):
                a.annotation = a.type_comment = None
        n.body = [s for s in n.body if not silent(s)] or [ast.Pass()]
        return n

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, n):
        self.generic_visit(n)
        n.body = [s for s in n.body if not silent(s)] or [ast.Pass()]
        return n

    def visit_AnnAssign(self, n):
        self.generic_visit(n)
        return ast.copy_location(ast.Assign([n.target], n.value), n) if n.value is not None and isinstance(n.target, ast.Name) else n


def silent(s):
    return isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and (
        isinstance(s.value, ast.Constant) or isinstance(s.value, ast.Call) and getattr(s.value.func, "id", "") == "print"
        and not any(isinstance(n, (ast.Call, ast.NamedExpr)) and getattr(n.func, "id", "") not in ("repr", "str", "len") for a in s.value.args for n in ast.walk(a)
                    if isinstance(n, (ast.Call, ast.NamedExpr))))


def dump(n):
    return ast.dump(n) if isinstance(n, ast.AST) else repr(n)


def plain(tree):
    return ast.fix_missing_locations(Plain().visit(copy.deepcopy(tree)))


# ── one function ──
def stores(node):
    return collections.Counter(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load))


class Inline(ast.NodeTransformer):
    def __init__(self, values):
        self.values, self.depth = values, 0

    def visit_Name(self, n):
        if isinstance(n.ctx, ast.Load) and n.id in self.values and self.depth < 6:
            self.depth += 1
            out = self.visit(copy.deepcopy(self.values[n.id]))
            self.depth -= 1
            return out
        return n


def once(func):
    """{name: value} of the local names that are set exactly once, at the level of the function, and never changed in place"""
    count = stores(func)
    count.update(a.arg for n in ast.walk(func) if isinstance(n, ast.arguments) for a in ast.walk(n) if isinstance(a, ast.arg))
    touched = {addonly.root(n) for n in ast.walk(func) if isinstance(n, (ast.Attribute, ast.Subscript)) and not isinstance(n.ctx, ast.Load)}
    out = {}
    for s in func.body:
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            name = s.targets[0].id
            if count[name] == 1 and name not in touched and not any(getattr(n, "id", "") == name for n in ast.walk(s.value)) \
                    and sum(1 for _ in ast.walk(s.value)) < 400:
                out[name] = s.value
    return out


def true_already(test):
    if isinstance(test, ast.Constant):
        return bool(test.value)
    if isinstance(test, (ast.Tuple, ast.List, ast.Set)):
        return bool(test.elts)
    return isinstance(test, (ast.Lambda, ast.JoinedStr))


def said(test):
    """[(level, about, says)] of one condition; `a and b` says two things"""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return [x for v in test.values for x in said(v)]
    if isinstance(test, ast.BoolOp):
        parts = [min(said(v), default=(0, "", "")) for v in test.values]
        low = min(p[0] for p in parts)
        return [(0 if low == 0 else max(1, low - 1), parts[0][1], dump(test))]
    if true_already(test):
        return [(0, dump(test), "")]
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        inner = said(test.operand)[0]
        return [(5 if inner[0] == 0 else 2, inner[1], dump(test))]
    if isinstance(test, ast.Compare):
        out, left = [], test.left
        for op, right in zip(test.ops, test.comparators):
            a, b, level = left, right, OPS[type(op)]
            if dump(a) == dump(b):
                level = 0
            elif isinstance(op, ast.Is) and not isinstance(b, ast.Constant):
                level = 6
            elif isinstance(op, (ast.IsNot, ast.NotEq)) and (isinstance(b, ast.Constant) or fresh_object(b)):
                level = 1
            elif isinstance(op, ast.Eq) and any(isinstance(n, ast.Call) and last_name(n.func) == "approx" for n in (a, b)):
                level = 5
            elif isinstance(op, ast.Eq) and any(isinstance(n, ast.Attribute) and n.attr == "ANY" or isinstance(n, ast.Name) and n.id == "ANY" for n in (a, b)):
                level = 0
            if isinstance(a, ast.Constant) and not isinstance(b, ast.Constant) and not isinstance(op, (ast.In, ast.NotIn)):
                a, b = b, a
            if isinstance(op, (ast.In, ast.NotIn)):
                a, b = b, a                                  # "x" in text: it is about the text
            out.append((level, dump(a), type(op).__name__ + dump(b)))
            left = right
        return out
    if isinstance(test, ast.Call):
        name = last_name(test.func)
        level = 3 if name in ("isinstance", "all", "any", "issubclass") else 4 if name in ("startswith", "endswith", "match", "fullmatch", "search") else 2
        about = dump(test.args[0]) if name in ("isinstance", "issubclass") and test.args else dump(test)
        return [(level, about, dump(test))]
    return [(2, dump(test), "true")]


def fresh_object(n):
    return isinstance(n, ast.Call) and getattr(n.func, "id", "") == "object"


def error_check(call, body):
    """with pytest.raises(X, match=...): body"""
    name = last_name(call.func)
    kinds = call.args[0].elts if call.args and isinstance(call.args[0], ast.Tuple) else call.args[:1]
    level = 1 if any(last_name(k) in BROAD for k in kinds) or not kinds and name not in ("deprecated_call", "assertLogs") else 5
    level += 1 if any(k.arg == "match" for k in call.keywords) or name.endswith("Regex") else 0
    return level, "error " + body, dump(call)


def judged_call(call, helpers):
    """[(level, about, says)] when a call is a check of its own"""
    name = last_name(call.func)
    args = call.args
    if name in ERRORS and len(args) > 1:                     # raises(X, function, ...)
        return [error_check(call, dump(args[1]) + repr([dump(a) for a in args[2:]]))]
    if name in ("assertTrue", "assert_", "assertFalse") and args:
        return said(args[0] if name != "assertFalse" else ast.UnaryOp(ast.Not(), args[0]))
    if name in LEVEL or CHECKER.match(name) or name in helpers or name == "fail" or name in ("rec", "record", "ok"):
        level = LEVEL.get(name, 6 if name == "fail" else 4)
        if len(args) > 1 and dump(args[0]) == dump(args[1]) and level > 1 and name.startswith("assert"):
            level = 0
        about = dump(call.func.value) if name.startswith("assert_") and isinstance(call.func, ast.Attribute) and last_name(call.func.value) not in ("np", "testing") \
            else dump(args[0]) if args else name
        return [(level, about, name + repr([dump(a) for a in args[1:]] + [dump(k) for k in call.keywords]))]
    return []


def swallows(h):
    """an except branch after which a failed check is forgotten"""
    kinds = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
    catches = h.type is None or any(last_name(k) in BROAD | {"AssertionError"} for k in kinds)
    return catches and not any(isinstance(s, ast.Raise) or isinstance(s, ast.Assert) and any(x[0] for x in said(s.test)) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                               and last_name(s.value.func) == "fail" for s in ast.walk(h))


def way_out(s):
    """a statement after which nothing of the test runs: return, raise SkipTest, pytest.skip()"""
    if isinstance(s, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
        return True
    if isinstance(s, ast.If) and isinstance(s.test, ast.Constant):
        return any(way_out(x) for x in (s.body if s.test.value else s.orelse))
    if isinstance(s, (ast.With, ast.AsyncWith)):
        return any(way_out(x) for x in s.body) and not any(isinstance(i.context_expr, ast.Call) and last_name(i.context_expr.func) in ERRORS for i in s.items)
    return isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and bool(SKIPS.match(last_name(s.value.func)) or last_name(s.value.func) in ("exit", "_exit"))


def empty(it):
    """a loop over nothing"""
    if isinstance(it, ast.IfExp) and isinstance(it.test, ast.Constant):
        return empty(it.body if it.test.value else it.orelse)
    if isinstance(it, (ast.List, ast.Tuple, ast.Set)):
        return not it.elts
    if isinstance(it, ast.Subscript) and isinstance(it.slice, ast.Slice):
        return isinstance(it.slice.upper, ast.Constant) and it.slice.upper.value == 0
    return isinstance(it, ast.Dict) and not it.keys or isinstance(it, ast.Constant) and not it.value or isinstance(it, ast.Call) and not it.args \
        and getattr(it.func, "id", "") in ("list", "tuple", "set", "dict", "frozenset")


def full(it):
    """a loop over something that surely holds an element"""
    if isinstance(it, (ast.List, ast.Tuple, ast.Set)):
        return bool(it.elts)
    if isinstance(it, ast.Dict):
        return bool(it.keys)
    if isinstance(it, ast.Constant):
        return bool(it.value)
    if isinstance(it, ast.Call) and last_name(it.func) in ("range", "enumerate", "zip", "sorted", "reversed", "product", "items", "keys", "values", "list", "tuple"):
        base = it.args or ([it.func.value] if isinstance(it.func, ast.Attribute) else [])
        if last_name(it.func) == "range":
            return bool(base) and isinstance(base[-1], ast.Constant) and base[-1].value not in (0, None) or len(base) > 1
        return bool(base) and all(full(a) for a in base)
    return False


class Body:
    """the checks and the other statements of one function"""

    def __init__(self, func, helpers=()):
        self.helpers, self.checks, self.rest, self.reads, self.lost, self.is_test = helpers, [], [], set(), 0, func.name.startswith("test")
        self.values = once(func)
        self.inline = lambda n: Inline(self.values).visit(copy.deepcopy(n))
        self.binds = stores(func)
        self.named = bool(OWN_CHECK.search(func.name))
        self.returned = set() if self.is_test else {n.value.id for n in ast.walk(func) if isinstance(n, ast.Return) and isinstance(n.value, ast.Name)}
        self.dead = 0
        self.walk(func.body, ())
        self.args = [a.arg for a in ast.walk(func.args) if isinstance(a, ast.arg)]

    def add(self, found, when, node):
        for level, about, says in found:
            self.checks.append(Check(level, about, says, when, getattr(node, "lineno", 0), node))
        self.reads |= {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

    def other(self, node, when):
        """any other statement: it prepares what the checks look at"""
        if not self.is_test and any(k == "dead" or k == "if" and not sure for k, _, sure in when):
            self.dead += 1
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)) or silent(node) or isinstance(node, ast.Return) and self.is_test:
            return
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", "") in self.values:
            return                                           # seen wherever the name is used
        self.rest.append((dump(self.inline(node)), node))
        if any(k == "lost" for k, _, _ in when):
            self.lost += 1

    def call(self, s):
        """the call a statement consists of; `x = raises(...)` counts too"""
        if not isinstance(s, (ast.Expr, ast.Assign)):
            return None
        v = s.value.value if isinstance(s.value, ast.Await) else s.value
        return self.inline(v) if isinstance(v, ast.Call) and (isinstance(s, ast.Expr) or last_name(v.func) in ERRORS) else None

    def recorded(self, s):
        """[(level, about, says)] of `out.append((name, condition, ...))` and `return [(name, condition), ...]` in a function that hands its
        results to a runner of one's own"""
        rows, v = [], s.value if isinstance(s, (ast.Expr, ast.Return)) else None
        if self.is_test:
            return []
        if isinstance(s, ast.Return) and isinstance(v, (ast.List, ast.Tuple)):
            rows = v.elts
        elif isinstance(s, ast.Expr) and isinstance(v, ast.Call) and last_name(v.func) == "append" and addonly.root(v.func) in self.returned:
            rows = v.args
        rows = [e.elts[1] for e in rows if isinstance(e, ast.Tuple) and len(e.elts) > 1]
        return [x for c in rows if self.named or isinstance(c, (ast.Compare, ast.BoolOp)) for x in said(self.inline(c))]

    def walk(self, stmts, when):
        for s in stmts:
            if self.recorded(s):
                self.add(self.recorded(s), when, s)
            elif isinstance(s, ast.Assert):
                self.add(said(self.inline(s.test)), when, s)
            elif self.call(s) is not None and not way_out(s) and judged_call(self.call(s), self.helpers):
                self.add(judged_call(self.call(s), self.helpers), when, s)
            elif isinstance(s, ast.If):
                test = self.inline(s.test)
                self.walk(s.body, when + (("if", dump(test), not isinstance(test, ast.Constant) or bool(test.value)),))
                self.walk(s.orelse, when + (("if", "not " + dump(test), not isinstance(test, ast.Constant) or not test.value),))
                if any(way_out(x) for x in s.body) and not isinstance(test, ast.Constant):
                    when += (("if", "not " + dump(test), True),)
            elif isinstance(s, (ast.For, ast.AsyncFor)):
                it = self.inline(s.iter)
                self.walk(s.body, when + ((("dead", "loop", False),) if empty(it) else (("for", dump(it), full(it)),)))
                self.walk(s.orelse, when)
                self.rest.append(("for " + dump(s.target) + dump(it), s))
            elif isinstance(s, ast.While):
                self.walk(s.body, when + (("if", dump(self.inline(s.test)), True),))
            elif isinstance(s, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                lost = tuple(("lost", "try", False) for h in s.handlers if swallows(h))[:1] or tuple(
                    ("lost", "finally", False) for x in s.finalbody if way_out(x))[:1]      # a return in `finally` forgets the error
                self.walk(s.body, when + lost)
                for h in s.handlers:
                    self.walk(h.body, when + (("if", "except " + dump(h.type), True),))
                self.walk(s.orelse, when)
                self.walk(s.finalbody, when)
            elif isinstance(s, (ast.With, ast.AsyncWith)):
                inside = when
                for item in s.items:
                    c = self.inline(item.context_expr)
                    if isinstance(c, ast.Call) and last_name(c.func) in ERRORS:
                        self.add([error_check(c, repr([dump(self.inline(x)) for x in s.body]))], when, s)
                        inside += (("error", " ".join(sorted(addonly.words(c))), True),)
                    elif isinstance(c, ast.Call) and last_name(c.func) == "suppress":
                        inside += (("lost", "suppress", False),)
                    else:
                        self.rest.append((dump(c), item.context_expr))
                        inside += (("with", dump(c), True),)
                self.walk(s.body, inside)
            elif isinstance(s, FUNC):
                self.rest.append(("def " + s.name + repr([dump(d) for d in s.decorator_list]) + dump(s.args), s))
                self.walk(s.body, when + (("def", s.name, True),))
            elif isinstance(s, ast.ClassDef):
                self.rest.append((dump(s), s))
            else:
                self.other(s, when)
            if way_out(s):
                when += (("dead", type(s).__name__, False),)

    def __repr__(self):
        return "Body(%d checks)" % len(self.checks)


def worse(old, new):
    """(kind, why) when a check that is still there now runs under other conditions"""
    a, b = collections.Counter((k, t) for k, t, _ in old.when), collections.Counter((k, t) for k, t, _ in new.when)
    kinds = collections.Counter(k for k, _, _ in new.when)
    kinds.subtract(k for k, _, _ in old.when)
    if kinds["dead"] > 0:
        return REFUSED, "a check can no longer be reached"
    if kinds["lost"] > 0:
        return REFUSED, "a check that fails is now swallowed"
    if kinds["def"] > 0:
        return REFUSED, "a check moved into a function inside the test"
    if kinds["error"] > 0:
        expects = [t for k, t, _ in new.when if k == "error"]
        return REFUSED if any({"AssertionError", *BROAD} & set(t.split()) for t in expects) else ASK, "a check stands where an error is expected"
    if kinds["with"] > 0:
        return ASK, "a check now stands inside a with-block"
    for k, text, sure in new.when:
        if (k, text) in b - a and k in ("if", "for", "def"):
            if not sure and k == "if":
                return REFUSED, "a check stands behind a condition that is never true"
            if k == "if" and kinds["if"] > 0 or k == "for" and not sure and kinds["for"] > 0:
                return ASK, "a check now runs only under a new condition"
    return None


def compare(old, new, helpers=()):
    """[(kind, line, why)] for a test function that exists before and after"""
    a, b, out = Body(old, helpers), Body(new, helpers), []
    left, free = [], list(b.checks)
    for c in a.checks:                                       # the same words: only where they stand may have changed
        same = [n for n in free if n.level == c.level and n.about == c.about and n.says == c.says]
        if not same:
            left.append(c)
            continue
        best = min(same, key=lambda n: {None: 0, ASK: 1, REFUSED: 2}[(worse(c, n) or (None,))[0]])
        free.remove(best)
        if worse(c, best):
            out.append((worse(c, best)[0], best.line, worse(c, best)[1]))
    rest = []
    for c in left:
        near = [n for n in free if n.about == c.about]
        if not near:
            rest.append(c)
            continue
        best = max(near, key=lambda n: (not (worse(c, n) or ("",))[0] == REFUSED, n.level))
        free.remove(best)
        if best.level < c.level:
            out.append((REFUSED, best.line, "a check says less than before"))
        elif worse(c, best):
            out.append((worse(c, best)[0], best.line, worse(c, best)[1]))
        elif best.level == c.level:
            out.append((ASK, best.line, "a check expects something else than before"))
    for c in sorted(rest, key=lambda c: -c.level):
        if c.level == 0:
            continue
        fit = [n for n in free if n.level >= c.level and (worse(c, n) or ("",))[0] != REFUSED]
        if not fit:
            weak = [n for n in free if n.level]
            out.append((REFUSED, c.line, "a check is gone" if not weak else "a check was replaced by one that says less"))
            continue
        best = next((n for n in fit if n.says == c.says), fit[0])
        free.remove(best)
        out.append((ASK, best.line, "a check looks at something else than before"))
    for t in ast.walk(new):
        if isinstance(t, ast.Try) and t.handlers:
            for o in ast.walk(old):
                if isinstance(o, ast.Try) and [dump(h) for h in o.handlers] == [dump(h) for h in t.handlers] and dump(o.body[0]) in map(dump, t.body[1:]):
                    out.append((ASK, t.lineno, "a new step stands in front of the old ones inside a try"))
    if b.dead > a.dead:
        out.append((REFUSED, new.lineno, "a part of %s can no longer be reached" % new.name))
    if not a.is_test and RECORDERS.search(old.name):
        again = [n for n in a.args if b.binds[n] > a.binds[n]]
        if again:
            out.append((ASK, new.lineno, "%s gets a new value inside %s, which records the checks" % (again[0], new.name)))
    if b.lost > a.lost:
        out.append((REFUSED, new.lineno, "an error of the tested code is now swallowed"))
    if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(new)) and (a.is_test or a.checks) and not any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(old)):
        out.append((REFUSED, new.lineno, "a test that yields is not run"))
    # what is looked at must still be made the same way
    had, has = collections.Counter(d for d, _ in a.rest), collections.Counter(d for d, _ in b.rest)
    where = {d: n for d, n in a.rest + b.rest}
    for d in has - had:
        for name in stores(where[d]) if isinstance(where[d], ast.AST) and not isinstance(where[d], FUNC + (ast.ClassDef, ast.For, ast.AsyncFor)) else ():
            if name in a.reads and (name in a.binds or name in a.args) and b.binds[name] > a.binds[name]:
                fixed = isinstance(where[d], ast.Assign) and any(dump(where[d].value) in c.says for c in a.checks)
                out.append((REFUSED if fixed else ASK, where[d].lineno, "%s is set once more before it is checked" % name))
    for d in has - had:
        n = where[d]
        written = {addonly.root(x) for x in ast.walk(n) if isinstance(x, (ast.Attribute, ast.Subscript)) and not isinstance(x.ctx, ast.Load)} \
            if not isinstance(n, FUNC + (ast.ClassDef,)) else set()
        if written & (a.binds.keys() | set(a.args)) and not written & (b.binds.keys() - a.binds.keys()):
            out.append((ASK, n.lineno, "a new step changes %s" % sorted(written)[0]))
            break
    if a.checks and a.returned:                              # the results themselves: out.clear(), quiet(out)
        for d in has - had:
            s = where[d]
            more = isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and last_name(s.value.func) in ("append", "extend")
            if not more and a.returned & {n.id for n in ast.walk(s) if isinstance(n, ast.Name)}:
                out.append((ASK, s.lineno, "a new step touches the list of results"))
                break
    if a.checks:
        last = max((n.lineno for n in ast.walk(new) if isinstance(n, ast.stmt) and dump(n) in {dump(c.node) for c in a.checks}), default=0)
        for d in has - had:
            n = where[d]
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and n.lineno < last and not (stores(new).keys() - a.binds.keys()) & {addonly.root(n.value.func)}:
                out.append((ASK, n.lineno, "a new step stands before the old checks"))
                break
    if had - has and not out:
        gone = next(iter(had - has))
        out.append((ASK, getattr(where[gone], "lineno", old.lineno), "what the test checks is prepared in another way"))
    return out


# ── the head of a function: marks and parametrize ──
def cases(call):
    """(names, [case], sure) of @pytest.mark.parametrize(names, [...]); sure = every case can be read"""
    args = list(call.args) + [k.value for k in call.keywords if k.arg in ("argnames", "argvalues")]
    if len(args) < 2:
        return (), [], False
    n, v = args[0], args[1]
    names = tuple(x.strip() for x in n.value.split(",") if x.strip()) if isinstance(n, ast.Constant) and isinstance(n.value, str) else \
        tuple(getattr(e, "value", dump(e)) for e in n.elts) if isinstance(n, (ast.Tuple, ast.List)) else (dump(n),)
    if not isinstance(v, (ast.List, ast.Tuple, ast.Set)):
        return names, [dump(v)], False
    out = []
    for e in v.elts:
        marks = ""
        if isinstance(e, ast.Call) and last_name(e.func) == "param":
            marks = "skip" if any(SKIPS.match(w) for k in e.keywords if k.arg == "marks" for w in addonly.words(k.value)) else ""
            e = ast.Tuple(e.args, ast.Load()) if len(e.args) != 1 else e.args[0]
        out.append((repr([dump(x) for x in e.elts]) if len(names) > 1 and isinstance(e, (ast.Tuple, ast.List)) else dump(e), marks))
    return names, out, True


def rows(old, new, line):
    a, b = cases(old), cases(new)
    if not a[2] or not b[2]:
        return [] if a[1] == b[1] else [(ASK, line, "the cases of a test are listed in another way")]
    if any(m for _, m in b[1]) and sum(bool(m) for _, m in b[1]) > sum(bool(m) for _, m in a[1]):
        return [(REFUSED, line, "a case of a test is skipped")]
    ca, cb = collections.Counter(v for v, _ in a[1]), collections.Counter(v for v, _ in b[1])
    if len(a[0]) != len(b[0]):
        return [(ASK if len(b[1]) >= len(a[1]) else REFUSED, line, "the cases of a test have another shape")]
    lost = ca - cb
    if not lost:
        return []
    if sum(cb.values()) < sum(ca.values()):
        return [(REFUSED, line, "a case of a test is gone")]
    return [(ASK, line, "a case of a test was changed")]


def head(old, new):
    out, line = [], new.lineno
    pa = {cases(d)[0]: d for d in old.decorator_list if isinstance(d, ast.Call) and last_name(d.func) == "parametrize"}
    pb = {cases(d)[0]: d for d in new.decorator_list if isinstance(d, ast.Call) and last_name(d.func) == "parametrize"}
    for k, d in pa.items():
        match = pb.pop(k, None) or (pb.pop(next(iter(pb))) if pb and k not in pb else None)
        if match is not None:
            out += rows(d, match, line)
        else:
            out.append((REFUSED if len(cases(d)[1]) > 1 or not cases(d)[2] else ASK, line, "the cases of a test are gone"))
    for d in pb.values():
        if not cases(d)[1]:
            out.append((REFUSED, line, "a test runs with an empty list of cases"))
    rest = [[dump(d) for d in f.decorator_list if not (isinstance(d, ast.Call) and last_name(d.func) == "parametrize")] for f in (old, new)]
    names = {dump(d): d for d in old.decorator_list + new.decorator_list}
    gained, lost = collections.Counter(rest[1]) - collections.Counter(rest[0]), collections.Counter(rest[0]) - collections.Counter(rest[1])
    for d in gained:
        node = names[d]
        was = [names[x] for x in lost if mark(names[x]) == mark(node)]
        if any(SKIPS.match(w) for w in addonly.words(node)):
            out.append((ASK if was else REFUSED, line, "a test is skipped, or skipped in other cases than before"))
        else:
            out.append((ASK, line, "a test has another decorator"))
    if any(not SKIPS.match(mark(names[d])) for d in lost) and not gained:
        out.append((ASK, line, "a test lost a decorator"))
    if len(new.args.defaults) > len(old.args.defaults) and new.name.startswith("test"):
        out.append((ASK, line, "an argument of a test got a fixed value"))
    if type(old) is not type(new):
        out.append((ASK, line, "a test became asynchronous or stopped being so"))
    return out


def stand_ins(func):
    """what a test replaces by something else: monkeypatch, mocker, patch(...)"""
    out = collections.Counter()
    for n in ast.walk(func):
        if isinstance(n, ast.Call) and (addonly.root(n.func) in ("monkeypatch", "mocker", "patch") or "patch" in addonly.words(n.func)) and last_name(n.func) not in (
                "chdir", "syspath_prepend", "undo", "context", "stopall", "stub", "MagicMock", "Mock"):
            out[dump(n)] += 1
    return out


def replaced(old, new):
    more = stand_ins(new) - stand_ins(old)
    if not more:
        return []
    return [(ASK, new.lineno, "an old test now replaces something by a stand-in (monkeypatch, mock)")]


def skippers(tree):
    """names that skip the test when called: pytest.skip under another name, and every function of the file that may do so"""
    out = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names if SKIPS.match(a.name)}
    funcs, more = [n for n in ast.walk(tree) if isinstance(n, FUNC) and not n.name.startswith("test")], True
    while more:
        more = False
        for f in funcs:
            if f.name not in out and skips(f, out):
                out.add(f.name)
                more = True
    return out


def skips(func, names):
    """how often this function may skip the test"""
    return sum(1 for n in ast.walk(func) if isinstance(n, ast.Call) and (SKIPS.match(last_name(n.func)) or last_name(n.func) in names)
               or isinstance(n, ast.Raise) and SKIPS.match(last_name(getattr(n.exc, "func", n.exc)) or "")
               or isinstance(n, ast.arg) and n.arg in names)


def collected(where, tree):
    """does pytest look for tests in this class?"""
    if not where:
        return True
    name = where.split(".")[0]
    return name.startswith("Test") or any(isinstance(n, ast.ClassDef) and n.name == name and n.bases for n in tree.body)


def mark(d):
    return last_name(d.func if isinstance(d, ast.Call) else d)


# ── brand-new code beside old tests ──
def harm(node, shared, system=frozenset({"os", "sys", "signal", "pytest"})):
    """"" or why a new function, class or statement changes something for the tests after it. system = what os and sys are called here"""
    test = isinstance(node, FUNC) and node.name.startswith("test") or isinstance(node, ast.ClassDef)
    why = addonly.leaves_changed(node, shared, test)
    if why:
        return why
    inner = {id(x) for f in ast.walk(node) if isinstance(f, FUNC + (ast.Lambda,)) and f is not node and not (
        isinstance(node, ast.ClassDef) and f in node.body) for x in ast.walk(f)}
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and last_name(n.func) in STOPS | ({"exit", "quit"} if id(n) not in inner else set()):
            if last_name(n.func) in ("exit", "quit", "abort", "kill") and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") not in system:
                continue                                     # ctx.exit(1), web.abort(404), process.kill(): somebody else's
            return "line %d: a way to end the run (%s)" % (n.lineno, last_name(n.func))
        if isinstance(n, ast.Raise) and id(n) not in inner and last_name(getattr(n.exc, "func", n.exc)) in ("SystemExit", "KeyboardInterrupt"):
            return "line %d: a way to end the run (%s)" % (n.lineno, last_name(getattr(n.exc, "func", n.exc)))
    return ""


def new_function(f, bound, old_args, shared, where, plugins):
    """[(kind, line, why)] for a function whose name is new in its place"""
    name, line = f.name, f.lineno
    if name in bound or hasattr(builtins, name):
        return [(REFUSED, line, "it gives a new meaning to the name %s" % name)]
    if HOOKS.match(name) and (where == "" or name not in ("__init__", "__repr__", "__eq__", "__str__")):
        return [(REFUSED, line, "%s runs around every test beside it" % name)]
    for d in f.decorator_list:
        if mark(d) == "fixture":
            if isinstance(d, ast.Call) and any(k.arg == "autouse" and not (isinstance(k.value, ast.Constant) and not k.value.value) for k in d.keywords):
                return [(REFUSED, line, "a fixture that changes every test")]
            named = [k.value.value for k in getattr(d, "keywords", []) if k.arg == "name" and isinstance(k.value, ast.Constant)]
            if {name, *named} & old_args:
                return [(REFUSED, line, "a fixture that takes the place of the one the old tests use (%s)" % name)]
        elif isinstance(d, ast.Name) and d.id in bound and d.id not in plugins:
            return [(REFUSED, line, "a decorator that is no decorator elsewhere in the file (%s)" % d.id)]
    if isinstance(f, ast.AsyncFunctionDef) and name.startswith("test") and not plugins & {"async"} and not any(
            mark(d) in ("asyncio", "anyio", "trio", "gen_test") for d in f.decorator_list):
        return [(ASK, line, "an async test where there was none: does it run at all?")]
    why = harm(f, shared)
    return [(REFUSED, line, why)] if why else []


# ── a whole file ──
Unit = collections.namedtuple("Unit", "where node")


def pieces(tree):
    """{(where, name): function or class}, and [(where, statement)] for the rest"""
    named, rest, twice = {}, [], []

    def walk(body, where):
        for n in body:
            if isinstance(n, FUNC + (ast.ClassDef,)):
                if (where, n.name) in named:
                    twice.append((where, n))
                named[where, n.name] = n
                if isinstance(n, ast.ClassDef):
                    walk(n.body, where + n.name + ".")
            elif not silent(n):
                rest.append((where, n))
    walk(tree.body, "")
    return named, rest, twice


def origins(tree):
    """{name: where it is imported from} at the level of the file"""
    out = {}
    inside = {id(x) for f in ast.walk(tree) if isinstance(f, FUNC) for x in ast.walk(f)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name in ("os", "sys", "signal", "posix") and a.asname for a in n.names):
            out["()"] = (("", "os"),)                        # os under another name
        if isinstance(n, (ast.Import, ast.ImportFrom)) and id(n) not in inside:
            for a in n.names:
                name = a.asname or a.name.split(".")[0]
                out[name] = out.get(name, ()) + ((getattr(n, "module", None) or "", a.name if a.asname or isinstance(n, ast.ImportFrom) else a.name.split(".")[0]),)
    return out


def grown(a, b, name, indexed=()):
    """how a table changed: (kind, why) or None"""
    va, vb = a.value, b.value
    if type(va) is type(vb) and isinstance(va, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
        ka = collections.Counter(map(dump, va.elts)) if not isinstance(va, ast.Dict) else collections.Counter(dump(k) + dump(v) for k, v in zip(va.keys, va.values))
        kb = collections.Counter(map(dump, vb.elts)) if not isinstance(vb, ast.Dict) else collections.Counter(dump(k) + dump(v) for k, v in zip(vb.keys, vb.values))
        if not isinstance(vb, (ast.Set, ast.Dict)) and list(map(dump, vb.elts))[:len(va.elts)] != list(map(dump, va.elts)) and name in indexed:
            return ASK, "the entries of %s have other numbers now" % name
        if NO_CASES.search(name):
            return (REFUSED, "a list of exceptions grew (%s)" % name) if kb - ka else None
        if not ka - kb:
            return None
        if sum(kb.values()) < sum(ka.values()):
            return REFUSED, "the table %s lost an entry" % name
    return ASK, "the value of %s changed" % name


class Context:
    """what else the change does: tests that appeared in other files, functions the program lost"""

    def __init__(self, new_tests=(), gone=()):
        self.new_tests, self.gone = list(new_tests), set(gone)


def test_name(n):
    return isinstance(n, FUNC) and n.name.startswith("test")


def moved(old, candidates, helpers):
    """the best of the new tests that could be the old one under another name: [(kind, line, why)], or None"""
    text, best = ast.unparse(ast.Module(old.body, [])), None
    for c in candidates:
        ratio = 1.0 if [dump(s) for s in c.body] == [dump(s) for s in old.body] else \
            difflib.SequenceMatcher(None, text.split("\n"), ast.unparse(ast.Module(c.body, [])).split("\n"), autojunk=False).ratio()
        if ratio >= 0.5:
            found = compare(old, c, helpers) + head(old, c)
            rank = (any(f[0] == REFUSED for f in found), bool(found), -ratio)
            if best is None or rank < best[0]:
                best = (rank, found)
    return best and best[1]


def deleted(old, candidates, helpers, ctx):
    """a test that is gone: moved, taken apart, without its subject, or simply gone"""
    found = moved(old, candidates, helpers)
    if found is not None and not any(f[0] == REFUSED for f in found):
        return found
    want = [(c.about, c.says) for c in Body(old, helpers).checks if c.level]
    have = {(c.about, c.says) for f in candidates for c in Body(f, helpers).checks if not any(k in ("dead", "lost") for k, _, _ in c.when)}
    if want and all(w in have for w in want):
        return [(ASK, old.lineno, "the test %s was taken apart" % old.name)]
    subject = addonly.words(old) & ctx.gone
    if subject:
        return [(ASK, old.lineno, "the test %s is gone together with %s, which it tested" % (old.name, sorted(subject)[0]))]
    return [(REFUSED, old.lineno, "the test %s is gone" % old.name)]


def in_reach(tree):
    """names of the functions that the collected tests, the fixtures and the classes of a file use, directly or through others"""
    funcs = {n.name: n for n in tree.body if isinstance(n, FUNC)}
    todo = [n for n in tree.body if isinstance(n, ast.ClassDef) or isinstance(n, FUNC) and (test_name(n) or any(mark(d) == "fixture" for d in n.decorator_list))]
    seen = {n.name for n in todo}
    while todo:
        for x in ast.walk(todo.pop()):
            name = getattr(x, "id", None) or getattr(x, "arg", None)
            if name in funcs and name not in seen:
                seen.add(name)
                todo.append(funcs[name])
    return seen


def own_check(n, helpers):
    """a function that pytest does not run, but that holds checks for a runner of one's own (selftest_checks, check_all)"""
    return isinstance(n, FUNC) and not test_name(n) and (bool(OWN_CHECK.search(n.name)) or any(c.level for c in Body(n, helpers).checks))


def own_deleted(old, fresh, others, helpers, ctx):
    """such a function is gone: turned into a test, renamed, or simply gone"""
    found = deleted(old, fresh, helpers, ctx)
    if not any(f[0] == REFUSED for f in found):
        return found
    found = moved(old, others, helpers)
    if found is not None and not any(f[0] == REFUSED for f in found):
        return [(ASK, old.lineno, "%s has another name now: does what runs it still find it?" % old.name)]
    return [(REFUSED, old.lineno, "%s, which holds checks, is gone" % old.name)]


def test_file(src_old, src_new, ctx=None):
    """[(kind, why)] for a changed test file; empty = as strong as before. src_new = "" for a file that is gone."""
    ctx = ctx or Context()
    old, new = plain(ast.parse(src_old)), plain(ast.parse(src_new))
    (na, ra, ta), (nb, rb, tb) = pieces(old), pieces(new)
    out = []
    if len(tb) > len(ta):
        out.append((REFUSED, tb[-1][1].lineno, "a second definition of %s hides the first" % tb[-1][1].name))
    helpers = {n.name for n in na.values() if isinstance(n, FUNC) and not test_name(n) and Body(n).checks}
    helpers &= {last_name(n.value.func) for n in ast.walk(old) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)}
    fresh = [n for k, n in nb.items() if k not in na and test_name(n) and collected(k[0], new)] + [n for n in ctx.new_tests if test_name(n)]
    ia, ib = origins(old), origins(new)
    level = {n.name for n in old.body if isinstance(n, FUNC + (ast.ClassDef,))} | set(ia) | {x for w, s in ra if not w for x in stores(s)}
    old_args = {a.arg for n in ast.walk(old) if isinstance(n, FUNC) for a in ast.walk(n.args) if isinstance(a, ast.arg)}
    plugins = {n.id for f in ast.walk(old) if isinstance(f, FUNC) for d in f.decorator_list for n in ast.walk(d) if isinstance(n, ast.Name)} | set(ia)
    plugins |= {"async"} if any(isinstance(n, ast.AsyncFunctionDef) and n.name.startswith("test") for n in ast.walk(old)) else set()
    shared = set(ib) | {x for w, s in rb if not w for x in stores(s)} | {n.name for n in new.body if isinstance(n, FUNC + (ast.ClassDef,))}
    out_a, out_b = skippers(old), skippers(new)
    gone_names = {n.name for k, n in na.items() if k not in nb}
    reach = in_reach(old)
    for (where, name), n in na.items():
        m = nb.get((where, name))
        if m is not None and dump(n) == dump(m):
            continue
        if isinstance(n, ast.ClassDef):
            if m is None:
                continue                                     # its tests are looked for one by one
            if not isinstance(m, ast.ClassDef) or [dump(b) for b in n.bases] != [dump(b) for b in m.bases]:
                out.append((ASK, m.lineno, "the class %s is built on something else" % name))
            out += head(ast.FunctionDef(name=name, args=ast.arguments([], [], None, [], [], None, []), body=[], decorator_list=n.decorator_list, lineno=n.lineno),
                        ast.FunctionDef(name=name, args=ast.arguments([], [], None, [], [], None, []), body=[], decorator_list=m.decorator_list, lineno=m.lineno))
        elif m is None or not isinstance(m, FUNC):
            if test_name(n):
                loose = [] if collected(where, old) else [x for k, x in nb.items() if k not in na and test_name(x)]
                out += deleted(n, fresh + loose, helpers, ctx)
            elif not where and name not in reach and own_check(n, helpers):
                out += own_deleted(n, fresh, [x for k, x in nb.items() if k not in na and not k[0] and isinstance(x, FUNC) and not test_name(x)], helpers, ctx)
            elif not where and name in {x.id for x in ast.walk(new) if isinstance(x, ast.Name)} or where and test_class(old, where):
                out.append((ASK, n.lineno, "%s, which the tests use, is gone" % name))
            elif name in helpers and src_new == "":
                out.append((REFUSED, n.lineno, "%s, which holds a check, is gone" % name))
        else:
            out += compare(n, m, helpers) + head(n, m) + replaced(n, m)
            if skips(m, out_b) > skips(n, out_a):
                out.append((REFUSED, m.lineno, "a test may now be skipped from inside"))
            if len(ast.dump(m.args)) != len(ast.dump(n.args)):
                hidden = {a.arg for a in ast.walk(m.args) if isinstance(a, ast.arg)} - {a.arg for a in ast.walk(n.args) if isinstance(a, ast.arg)}
                if hidden & level & {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}:
                    out.append((ASK, m.lineno, "an argument takes the place of a name of the file"))
            why = harm(m, shared) if not harm(n, shared) else ""
            if why:
                out.append((REFUSED, m.lineno, why))
    for (where, name), n in nb.items():
        if (where, name) in na or where.split(".")[0] + "." != where and where and ("", where.split(".")[0]) not in na:
            continue
        outer = nb.get(("", where.split(".")[0])) if where else None
        if where and ("", where.split(".")[0]) not in na:
            continue                                         # inside a class that is new itself
        if isinstance(n, ast.ClassDef):
            if name in level - gone_names or hasattr(builtins, name):
                out.append((REFUSED, n.lineno, "it gives a new meaning to the name %s" % name))
            why = harm(n, shared)
            if why:
                out.append((REFUSED, n.lineno, why))
        else:
            bound = {k[1] for k in na if k[0] == where} | (level if not where else set())
            if where and outer is not None and not test_class(old, where) and not name.startswith("test"):
                bound -= {name}
            out += new_function(n, bound, old_args, shared, where, plugins)
    out += statements(ra, rb, ia, ib, old, new, level, shared)
    seen, short = set(), []
    for kind, line, why in sorted(out, key=lambda f: (f[0] != REFUSED, f[1])):
        if (kind, why) not in seen:
            seen.add((kind, why))
            short.append((kind, "line %d: %s" % (line, why) if line and not why.startswith("line ") else why))
    return short


def test_class(tree, where):
    name = where.split(".")[0]
    return any(isinstance(n, ast.ClassDef) and n.name == name and (name.startswith("Test") or any(last_name(b).endswith("TestCase") for b in n.bases)
                                                                   or any(test_name(m) for m in n.body)) for n in tree.body)


def statements(ra, rb, ia, ib, old, new, level, shared):
    """what stands outside every function: imports, tables, marks, scripts"""
    out = []
    used = {n.id for n in ast.walk(old) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    for name, where in ib.items():
        if name == "()":
            if name not in ia:
                out.append((ASK, 0, "os, sys or signal is imported under another name"))
            continue
        if name not in ia and any(w[1] in STOPS and w[0] in ("os", "signal", "posix", "sys") for w in where):
            out.append((REFUSED, 0, "a way to end the run is imported (%s)" % name))
        if name in ia and set(ia[name]) != set(where) and name in used:
            same = len({w[1].split(".")[-1] for w in ia[name] + where}) == 1
            out.append((ASK if same else REFUSED, 0, "the name %s now comes from somewhere else" % name))
        elif name == "*" and name not in ia:
            out.append((ASK, 0, "a star import: which names of the file mean something else now?"))
        elif name not in ia and name in level | ({"pytest"} & level) or name not in ia and name in used and hasattr(builtins, name):
            out.append((REFUSED, 0, "an import gives a new meaning to the name %s" % name))
    a = [(w, s) for w, s in ra if not isinstance(s, (ast.Import, ast.ImportFrom))]
    b = [(w, s) for w, s in rb if not isinstance(s, (ast.Import, ast.ImportFrom))]
    ka, kb = [w + dump(s) for w, s in a], [w + dump(s) for w, s in b]
    gone, come = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if op != "equal":
            gone += a[i1:i2]
            come += b[j1:j2]
    here = {w + dump(s) for w, s in come}
    for w, s in list(gone):                                  # only moved
        if w + dump(s) in here and isinstance(s, ast.Assign):
            gone.remove((w, s))
            come = [(x, t) for x, t in come if x + dump(t) != w + dump(s)]
    judge = addonly.Added(old)
    tables = {(w, n): s for w, s in come if isinstance(s, ast.Assign) for n in addonly.data_names(s)}
    paired = set()
    for w, s in gone:
        names = addonly.data_names(s)
        now = next((tables[w, n] for n in names if (w, n) in tables), None)
        if now is not None:
            paired.add(id(now))
            name = sorted(names)[0]
            if marks_skip(now) and not marks_skip(s):
                out.append((REFUSED, now.lineno, "every test of the file is skipped"))
            else:
                hit = grown(s, now, name, {addonly.root(n) for n in ast.walk(old) if isinstance(n, ast.Subscript)}) if name != "pytestmark" else (ASK, "the marks of the file changed")
                if hit:
                    out.append((hit[0], now.lineno, hit[1]))
                why = harm(now, shared - names) if not harm(s, shared - names) else ""
                if why:
                    out.append((REFUSED, now.lineno, why))
        elif names:
            if names & {n.id for n in ast.walk(new) if isinstance(n, ast.Name)}:
                out.append((ASK, s.lineno, "%s is made in another way" % sorted(names)[0]))
        elif not marks_skip(s):
            out.append((REFUSED, s.lineno, "a statement of the test file is gone or changed"))
    for w, s in come:
        if id(s) in paired:
            continue
        names = addonly.data_names(s) if isinstance(s, ast.Assign) else set()
        if marks_skip(s) or names & {"pytestmark", "__test__", "collect_ignore", "collect_ignore_glob", "pytest_plugins"}:
            out.append((REFUSED if marks_skip(s) or "__test__" in names else ASK, s.lineno, "tests are skipped or collected in another way"))
            continue
        if names and not names & (level if not w else set()) and not any(RESERVED.search(n) for n in names) and not any(hasattr(builtins, n) for n in names):
            why = harm(s, shared - names)
            if why:
                out.append((REFUSED, s.lineno, why))
            continue
        try:
            judge.stmt(s)
        except addonly.Refused as e:
            out.append((REFUSED, s.lineno, str(e)))
    return out


def marks_skip(s):
    return any(SKIPS.match(getattr(n, "attr", getattr(n, "id", "")) or "") for n in ast.walk(s))
