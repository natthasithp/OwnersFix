"""Add-only tests: may this change of a test stand?

"A test file may only gain lines" is not enough: one added `sys.exit(0)`, or a second function of the same name, silences a
test without removing a line. So the code is compared, not the lines, and it works the safe way round: what an added
statement may be is a short list. What is not on it is refused with strict_tests; otherwise weigh.py looks at it once more.

    test_file(old, new, new_files)     an existing test .py: every old statement still there, unchanged, in its place
    test_scopes(old, new, new_files)   the same for checks that live inside a production module (test_*, *selftest*)
    new_test(new)                      a new file among the tests: nothing that stays changed for the tests after it
    production(old, new)               a production .py, or a new file (old = ""): no added way to end the process, to ask
                                       "is a test running?", or to reach into a test module or the interpreter
    shadow(path, tracked, packages)    a new file that takes the place of a module the tests import

strict = the shortest list: also no reused local name, decorator, try, while or free with-block inside a brand-new test.

Each returns "" or the reason for the refusal. A file that does not parse raises SyntaxError or gives a reason, never "".
"""
import ast
import builtins
import collections
import copy
import re
import sys

FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
RESERVED = re.compile(r"^(pytest|setup|teardown|setUp|tearDown|load_tests|collect_ignore|selftest|test_module$|_?testing$|__)"
                      r"|^(record|rec|check|ok|expect|main)$")
EXITS = {"exit", "_exit", "quit", "abort", "SystemExit", "KeyboardInterrupt", "atexit", "signal", "alarm", "kill", "killpg",
         "pthread_kill", "raise_signal", "execv", "execve", "execl", "execle", "execlp", "execlpe", "execvp", "execvpe", "fork", "forkpty", "faulthandler", "GeneratorExit"}
REACH = {"setattr", "delattr", "globals", "locals", "vars", "exec", "eval", "compile", "__import__", "import_module", "reload",
         "getattr", "breakpoint", "settrace", "setprofile", "_getframe", "currentframe", "stack", "modules", "monkeypatch", "MonkeyPatch",
         "patch", "patched", "MagicMock", "Mock", "PropertyMock", "ctypes", "gc", "skip", "skipif", "skipTest", "xfail",
         "importorskip", "fixture", "usefixtures", "addfinalizer"}
MUTATE = {"operator", "heapq", "imul", "iconcat", "methodcaller", "attrgetter", "clear", "pop", "popitem", "remove", "discard", "insert", "setdefault", "update", "sort", "reverse", "start", "stop",
          "write", "writelines", "write_text", "write_bytes", "truncate", "unlink", "rename", "replace_file", "rmtree", "removedirs",
          "delitem", "setitem", "heappop", "heapify", "heapreplace", "heappushpop", "popleft", "shuffle", "difference_update",
          "intersection_update", "print", "input", "putenv", "unsetenv", "chdir", "system", "Popen", "run", "check_call", "check_output", "call", "open"}
RECORDERS = {"append", "record", "check", "ok", "rec", "expect", "extend", "add"}
GROW = {"append", "extend", "add", "appendleft", "extendleft", "symmetric_difference_update"}
SAFE_WITH = {"TemporaryDirectory", "NamedTemporaryFile", "open", "patch", "object", "dict", "patched", "redirect_stdout",
             "redirect_stderr"}
RAISES = {"raises", "warns", "assertRaises", "assertRaisesRegex", "assertWarns", "assertWarnsRegex", "assertLogs", "subTest"}
EMPTIES = {"clear", "pop", "popitem", "remove", "discard", "insert", "setdefault", "update", "sort", "reverse", "append", "extend", "add",
           "difference_update", "intersection_update"}
PATCHES = {"setattr", "delattr", "setenv", "delenv", "setitem", "delitem"}      # of pytest's monkeypatch: undone after the test
TEST_ENV = re.compile(r"/proc/|PYTEST_|TOX_ENV|GITHUB_ACTIONS|^CI$|^([\w.]+\.)?(pytest|_pytest|unittest|pluggy|xdist)(\.[\w.]+)?$")
TEST_WORDS = ("_testing", "extract_stack", "walk_stack", "argv", "orig_argv", "currentframe", "_getframe", "settrace", "setprofile")
TEST_NAME = re.compile(r"^test_|selftest|^(record|rec|check)$")
INSIDE = ("__main__", "__dict__", "__code__", "globals", "__test__")     # ways into a loaded module or a function, the tests' own included
PLAIN_WORDS = {"stack", "alarm"}                             # also ordinary words: they count only as inspect.stack / signal.alarm
CASES = re.compile(r"(^|_)cases?$", re.I)                    # a table of test cases: it may grow at its end
TABLE = re.compile(r"(^|_)(cases?|golden|fixtures?|canary)$", re.I)     # test data by its name, whoever reads it
NO_CASES = re.compile(r"skip|fail|broken|todo|flaky|slow|quarantin|disabl|omit|deny|block|allow|ignor|known|except|exclu|exempt", re.I)
RUNNER = {"sys", "os", "builtins", "pytest", "unittest", "_pytest", "subprocess", "selftest", "conftest", "atexit", "signal"}
NO_SHADOW = set(getattr(sys, "stdlib_module_names", ())) | {"pytest", "_pytest", "pluggy", "xdist", "iniconfig", "packaging",
                                                            "sitecustomize", "usercustomize"}


def dump(node):
    return ast.dump(node)


def header(node, *without):
    """the statement without its bodies: two statements with the same header may differ inside"""
    keep = {f: v for f, v in ast.iter_fields(node) if f not in ("body", "orelse", "finalbody", "handlers", "cases", *without)}
    return type(node).__name__ + repr({k: dump_any(v) for k, v in keep.items()})


def dump_any(v):
    if isinstance(v, ast.AST):
        return dump(v)
    return [dump_any(x) for x in v] if isinstance(v, list) else repr(v)


def words(tree):
    """every name a tree uses or binds"""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
        elif isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, FUNC + (ast.ClassDef,)):
            out.add(n.name)
        elif isinstance(n, ast.alias):
            out.update(n.name.split("."))
            out.add(n.asname or "")
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            out.update(n.names)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier():
            out.add(n.value)
    return out


def last_name(func):
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def case_name(node):
    return isinstance(node, ast.Name) and bool(CASES.search(node.id)) and not NO_CASES.search(node.id)


def shape(node):
    return type(node).__name__, len(node.elts) if isinstance(node, (ast.Tuple, ast.List)) else 0


class NoAttr(ast.NodeTransformer):
    """a tree without its attribute names"""

    def visit_Attribute(self, node):
        return self.visit(node.value)


PARAMETRIZE = ast.dump(ast.parse("pytest.mark.parametrize", mode="eval").body)
PLAIN_BASES = {dump(ast.parse(b, mode="eval").body) for b in ("object", "TestCase", "unittest.TestCase")}


def made_here(func):
    """names a function binds only to brand-new lists, sets and dicts"""
    good, bad = set(), {a.arg for n in ast.walk(func) if isinstance(n, FUNC + (ast.Lambda,)) for a in
                        n.args.posonlyargs + n.args.args + n.args.kwonlyargs + [x for x in (n.args.vararg, n.args.kwarg) if x]}
    simple = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            v = n.value
            if isinstance(v, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)) or \
                    isinstance(v, ast.Call) and getattr(v.func, "id", "") in ("list", "dict", "set", "sorted", "bytearray"):
                good.add(n.targets[0].id)
                simple.add(id(n.targets[0]))
    for n in ast.walk(func):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and id(n) not in simple:
            bad.add(n.id)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            bad |= set(n.names)
        elif isinstance(n, ast.alias):
            bad.add(n.asname or n.name.split(".")[0])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            bad.add(n.name)
    return good - bad


class Refused(Exception):
    pass


class Added:
    """judges the statements that are only in the new version"""

    def __init__(self, old_tree, new_files=(), strict=False):
        self.strict = strict
        self.taken = words(old_tree)
        attrs = {n.attr for n in ast.walk(old_tree) if isinstance(n, ast.Attribute)}
        self.named = self.taken if strict else self.taken - (attrs - words(ast.fix_missing_locations(NoAttr().visit(copy.deepcopy(old_tree)))))
        self.use_async = not strict and any(isinstance(n, ast.AsyncFunctionDef) and n.name.startswith("test_") for n in ast.walk(old_tree))
        self.new_files = set(new_files)
        self.plain = set()
        self.patching = False
        self.fresh = set()
        self.asserting = False
        self.allowed = {"os", "sys", "unittest", "subprocess"} | (set() if strict else {"pytest"})
        self.calls = {dump(n.func) for n in ast.walk(old_tree) if isinstance(n, ast.Call)}
        self.calls |= {dump(ast.Name(n, ast.Load())) for n in RECORDERS}

    def no(self, node, why):
        raise Refused("line %s added to a test: %s" % (getattr(node, "lineno", "?"), why))

    def bind(self, node, name, own=False, taken=None):
        """a new name; in a brand-new function (own) it is a local one and hides nothing outside, unless strict"""
        if own and not self.strict:
            return
        if name in (self.named if taken is None else taken) or RESERVED.search(name) or hasattr(builtins, name):
            self.no(node, "it gives a new meaning to the name %s" % name)

    def target(self, node, own=False):
        if isinstance(node, (ast.Tuple, ast.List)):
            for e in node.elts:
                self.target(e, own)
        elif isinstance(node, ast.Name):
            self.bind(node, node.id, own)
        else:
            self.no(node, "it writes into an existing object")

    def expr(self, node, known=None):
        """an expression: no exit, no reaching into other modules, no emptying; known = the file's own recorder, already looked at"""
        mine = set()                                         # a list this new test made itself may be changed
        for n in ast.walk(node):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func is not known:
                if n.func.attr in GROW | MUTATE and isinstance(n.func.value, ast.Name) and n.func.value.id in self.fresh:
                    mine.add(id(n.func))
                elif n.func.attr in GROW:
                    self.no(n, "it adds to a list the tests may share (%s)" % n.func.attr)
        for n in ast.walk(node):
            if id(n) in mine:
                continue
            if isinstance(n, ast.Attribute) and n.attr == "main" and getattr(n.value, "id", "") in ("unittest", "pytest"):
                self.no(n, "a second test run")
            if isinstance(n, ast.Await) and self.use_async:
                continue
            if isinstance(n, (ast.NamedExpr, ast.Yield, ast.YieldFrom, ast.Await)):
                self.no(n, "a %s expression" % type(n).__name__)
            name = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""
            if not name:
                continue
            if name in EXITS:
                self.no(n, "a way to end the run (%s)" % name)
            if name in REACH or (name.startswith("__") and name != "__file__"):
                self.no(n, "it reaches into the running code (%s)" % name)
            if name in MUTATE:
                self.no(n, "it can change or empty something the test uses (%s)" % name)
            if isinstance(getattr(n, "ctx", None), (ast.Store, ast.Del)) and not isinstance(n, ast.Name):
                self.no(n, "it writes into an existing object")
        for n in ast.walk(node):                             # comprehension targets bind names too, but only inside
            if isinstance(n, ast.comprehension):
                self.target(n.target, True)

    def grew(self, a, b):
        """CASES = [...] with the old cases first and unchanged, and new ones of the same shape after them"""
        if not (isinstance(a, ast.Assign) and isinstance(b, ast.Assign) and len(b.targets) == 1 and case_name(b.targets[0])
                and [dump(t) for t in a.targets] == [dump(t) for t in b.targets] and type(a.value) is type(b.value)
                and isinstance(a.value, (ast.List, ast.Tuple)) and a.value.elts):
            return False
        old, new = a.value.elts, getattr(b.value, "elts", [])
        if [dump(e) for e in old] != [dump(e) for e in new[:len(old)]] or any(shape(e) != shape(old[-1]) for e in new[len(old):]):
            return False
        for e in new[len(old):]:
            self.expr(e)
        return True

    def undone(self, f):
        """monkeypatch.setenv(...) and the like, in a new test that takes pytest's monkeypatch"""
        return not self.strict and self.patching and isinstance(f, ast.Attribute) and f.attr in PATCHES and getattr(f.value, "id", "") == "monkeypatch"

    def function(self, s, own=False, taken=None):
        """a brand-new function or test method, whose name is new too"""
        self.bind(s, s.name, own, taken)
        if isinstance(s, ast.AsyncFunctionDef) and not (self.use_async and (own or s.name.startswith("test_"))):
            self.no(s, "an async function")
        for d in s.decorator_list:
            if self.strict or not own and not (isinstance(d, ast.Call) and dump(d.func) == PARAMETRIZE and s.name.startswith("test_")):
                self.no(s, "a decorated function")
            self.expr(d)
        for d in s.args.defaults + [k for k in s.args.kw_defaults if k]:
            self.expr(d)
        keep, self.patching = self.patching, s.name.startswith("test_") and "monkeypatch" in {a.arg for a in s.args.args} \
            and not s.args.defaults
        was, self.fresh = self.fresh, self.fresh | made_here(s) if own else made_here(s)
        try:
            self.block(s.body, True)
        finally:
            self.patching, self.fresh = keep, was

    def method(self, cls, s):
        """a new test method in an old test class: nothing it could override, nothing that wraps it"""
        return (not self.strict and isinstance(s, ast.FunctionDef) and s.name.startswith("test_") and not cls.decorator_list and not cls.keywords
                and all(dump(b) in PLAIN_BASES for b in cls.bases))

    def grew_param(self, a, b):
        """@pytest.mark.parametrize("x, y", [...]) with the old cases first and unchanged, and new ones after them"""
        if self.strict or not (isinstance(a, ast.Call) and isinstance(b, ast.Call) and last_name(a.func) == "parametrize" and dump(a.func) == dump(b.func)
                and not a.keywords and not b.keywords and len(a.args) == len(b.args) == 2 and dump(a.args[0]) == dump(b.args[0])
                and type(a.args[1]) is type(b.args[1]) and isinstance(a.args[1], (ast.List, ast.Tuple)) and a.args[1].elts):
            return False
        old, new = a.args[1].elts, b.args[1].elts
        if [dump(e) for e in old] != [dump(e) for e in new[:len(old)]] or any(shape(e) != shape(old[-1]) for e in new[len(old):]):
            return False
        for e in new[len(old):]:
            if any(isinstance(n, ast.Call) for n in ast.walk(e)):
                self.no(e, "a parametrize case that calls something")
            self.expr(e)
        return True

    def same(self, a, b):
        """the same statement apart from its body; a parametrize list may have grown at its end"""
        if header(a) == header(b):
            return True
        if not isinstance(a, FUNC) or type(a) is not type(b) or len(a.decorator_list) != len(b.decorator_list):
            return False
        if header(a, "decorator_list") != header(b, "decorator_list"):
            return False
        return all(dump(x) == dump(y) or self.grew_param(x, y) for x, y in zip(a.decorator_list, b.decorator_list))

    def block(self, stmts, own):
        for s in stmts:
            self.stmt(s, own)

    def free(self, s):
        """statements that steer only the brand-new function they are in"""
        if isinstance(s, ast.AugAssign):
            if not isinstance(s.op, (ast.Add, ast.Sub)) or not isinstance(s.value, ast.Constant):
                self.no(s, "a change in place of what may be a shared list")      # x = CASES; x *= 0
            self.target(s.target, True)
        for part in ("exc", "cause", "test", "value"):
            if isinstance(getattr(s, part, None), ast.AST):
                self.expr(getattr(s, part))
        for h in getattr(s, "handlers", []):
            if h.type is not None:
                self.expr(h.type)
            self.block(h.body, True)
        for part in ("body", "orelse", "finalbody"):
            self.block(getattr(s, part, []), True)

    def stmt(self, s, own=False):
        """own = inside a brand-new function (its own return, its own mock in a `with`)"""
        if isinstance(s, ast.Assert):
            self.expr(s)
        elif isinstance(s, ast.Expr):
            if isinstance(s.value, ast.Constant):
                return
            if not isinstance(s.value, ast.Call):
                self.no(s, "a bare expression")
            f = s.value.func
            if own and self.undone(f):
                for v in s.value.args + [k.value for k in s.value.keywords]:
                    self.expr(v)
                return
            if self.asserting and isinstance(f, ast.Attribute) and f.attr.startswith("assert") and getattr(f.value, "id", "") == "self":
                return self.expr(s.value)
            plain = isinstance(f, ast.Name) or isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
            known = dump(f) in self.calls and last_name(f) in RECORDERS or last_name(f) in RECORDERS and isinstance(f, ast.Name)
            if isinstance(f, ast.Attribute) and f.attr == "append" and case_name(f.value):
                known = True
            if not own and not (plain and known):
                self.no(s, "a call that is not one of the file's own checks (%s)" % last_name(f))
            self.expr(s.value, f if plain and known else None)
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            for t in s.targets if isinstance(s, ast.Assign) else [s.target]:
                self.target(t, own)
            if s.value is not None:
                self.expr(s.value)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            for a in s.names:
                if a.name == "*":
                    self.no(s, "a star import")
                if not (a.name == "pytest" and a.asname in (None, "pytest") and isinstance(s, ast.Import) and not self.strict):
                    self.bind(s, a.asname or a.name.split(".")[0], own)
                path = (getattr(s, "module", None) or "").split(".") + a.name.split(".")
                if a.name in (REACH | MUTATE) - {"patch", "Mock", "MagicMock", "PropertyMock"}:
                    self.no(s, "it imports %s" % a.name)
                if any(w in EXITS or w in NO_SHADOW & RUNNER - self.allowed for w in path):
                    self.no(s, "it imports %s" % a.name)
                if any(w in self.new_files for w in path):
                    self.no(s, "it imports a file this same change adds (%s)" % a.name)
        elif isinstance(s, ast.For):
            self.target(s.target, own)
            self.expr(s.iter)
            self.block(s.body + s.orelse, own)
        elif isinstance(s, ast.If):
            self.expr(s.test)
            self.block(s.body + s.orelse, own)
        elif isinstance(s, ast.Pass):
            return
        elif isinstance(s, FUNC):
            self.function(s, own)
        elif own and isinstance(s, ast.Return):
            if s.value is not None:
                self.expr(s.value)
        elif own and not self.strict and isinstance(s, (ast.Raise, ast.Try, ast.While, ast.AugAssign, ast.Break, ast.Continue)):
            self.free(s)
        elif own and isinstance(s, ast.With if self.strict else (ast.With, ast.AsyncWith)):
            for item in s.items:
                c = item.context_expr
                if not self.strict and not (isinstance(c, ast.Call) and last_name(c.func) in SAFE_WITH | RAISES):
                    self.expr(c)                             # whatever it does, it does it to this new test only
                    if item.optional_vars is not None:
                        self.target(item.optional_vars, own)
                    continue
                if not (isinstance(c, ast.Call) and last_name(c.func) in SAFE_WITH | (set() if self.strict else RAISES)):
                    self.no(s, "a with-block that is not a temporary folder, a mock or an expected error")
                if any(not isinstance(n, (ast.Name, ast.Attribute, ast.expr_context)) for n in ast.walk(c.func)):
                    self.no(s, "a with-block that calls something else first")
                for n in ast.walk(c.func):                   # only the name of the mock itself is free, never its arguments
                    if getattr(n, "id", getattr(n, "attr", "")) in EXITS:
                        self.no(s, "a way to end the run")
                for v in c.args + [k.value for k in c.keywords]:
                    self.expr(v)
                if item.optional_vars is not None:
                    self.target(item.optional_vars, own)
            self.block(s.body, own)
        else:
            self.no(s, "a %s statement" % type(s).__name__.lower())


def plain_called(old_tree):
    """top-level functions whose every use in the old file is a plain call outside any try / with-suppress: a line that
    raises in them cannot be swallowed. test_* and *selftest* functions nobody names are called by the runner."""
    top = {n.name for n in old_tree.body if isinstance(n, FUNC)}
    bad = set()

    def walk(node, guarded):
        for field, val in ast.iter_fields(node):
            for ch in val if isinstance(val, list) else [val]:
                if not isinstance(ch, ast.AST):
                    continue
                g = guarded or (isinstance(node, ast.Try) and field == "body" and bool(node.handlers)) \
                    or (isinstance(node, ast.With) and field == "body" and not safe_with(node))
                if isinstance(ch, ast.Name) and ch.id in top and \
                        (g or not (isinstance(node, ast.Call) and field == "func")):
                    bad.add(ch.id)
                walk(ch, g)
    walk(old_tree, False)
    used = {n.id for n in ast.walk(old_tree) if isinstance(n, ast.Name)}
    return {n for n in top - bad if n in used or n.startswith("test_") or "selftest" in n}


def safe_with(node):
    return all(isinstance(i.context_expr, ast.Call) and last_name(i.context_expr.func) in SAFE_WITH for i in node.items)


def match(old, new, judge, where, may_add, cls=None):
    """every old statement is in new, same order, unchanged; what is between them goes to the judge"""
    i = 0
    for s in new:
        if i < len(old) and type(old[i]) is type(s) and judge.same(old[i], s):
            inside(old[i], s, judge, where, may_add, cls)
            i += 1
            continue
        if i < len(old) and judge.grew(old[i], s):
            i += 1
            continue
        if cls is not None and judge.method(cls, s):
            judge.function(s, taken=judge.taken)
            continue
        if not may_add:
            judge.no(s, "inside %s, where a line that fails can be swallowed or changes other checks" % where)
        judge.stmt(s)
    if i < len(old):
        raise Refused("a test statement was changed, moved or hidden: line %d of the old version (%s)" % (old[i].lineno, where))


def inside(a, b, judge, where, may_add, cls=None):
    if isinstance(a, FUNC) and cls is not None and not judge.strict and judge.method(cls, a) and not a.decorator_list:
        judge.asserting = True                               # self.assertX(...) at the level of an old test method
        try:
            return match(a.body, b.body, judge, "%s()" % a.name, True)
        finally:
            judge.asserting = False
    if isinstance(a, FUNC):
        may_add = where == "the file" and a.name in judge.plain
        where = "%s()" % a.name
    elif isinstance(a, ast.ClassDef):
        may_add, where = False, "class %s" % a.name
    elif isinstance(a, ast.With):
        may_add = may_add and safe_with(a)
        where += ", a with-block" if not may_add else ""
    for f in ("body", "orelse", "finalbody"):
        if getattr(a, f, None) is not None or getattr(b, f, None):
            ok = may_add and not (isinstance(a, ast.Try) and f == "body")
            old, new = getattr(a, f, None) or [], getattr(b, f, None) or []
            if isinstance(old, ast.AST) or isinstance(new, ast.AST):        # a lambda or a conditional expression has no list
                continue
            match(old, new, judge, where if ok or not may_add else where + ", a try-block", ok, a if isinstance(a, ast.ClassDef) else None)
    ha, hb = getattr(a, "handlers", None) or getattr(a, "cases", None) or [], getattr(b, "handlers", None) or getattr(b, "cases", None) or []
    if len(ha) != len(hb):
        raise Refused("line %d of a test: its except/case branches changed" % b.lineno)
    for x, y in zip(ha, hb):
        if header(x) != header(y):
            raise Refused("line %d of a test: its except/case branches changed" % b.lineno)
        match(x.body, y.body, judge, where + ", an except/case branch", False)


def top_lines(src):
    return [ln for ln in src.split("\n")[:2] if re.search(r"coding[:=]", ln)]


def test_file(old, new, new_files=(), strict=False):
    """"" or the reason why this change of an existing test .py is refused"""
    if top_lines(old) != top_lines(new):
        return "the encoding line of a test file changed"
    try:
        a, b = ast.parse(old), ast.parse(new)
    except (SyntaxError, ValueError) as e:
        return "a test file does not parse (%s)" % type(e).__name__
    judge = Added(a, new_files, strict)
    judge.plain = plain_called(a)
    try:
        match(a.body, b.body, judge, "the file", True)
    except Refused as e:
        return str(e)
    return ""


def data_names(node):
    """the plain names a top-level assignment binds"""
    ts = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, (ast.AnnAssign, ast.AugAssign)) else []
    flat = [e for t in ts for e in (t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t])]
    return {t.id for t in flat if isinstance(t, ast.Name)} if all(isinstance(t, ast.Name) for t in flat) else set()


def names_of(node):
    return {node.name} if isinstance(node, FUNC + (ast.ClassDef,)) else data_names(node)


def scope_names(tree):
    """top-level names that are test code of a production module: test_*, *selftest*, and what only test code names — the
    private helpers (`_x`) and the tables (a list of cases next to a selftest function is as much the test as its loop)"""
    uses, private, scopes, rest = {}, set(), set(), set()
    for n in tree.body:
        bound = names_of(n)
        if not bound:
            rest |= set() if _main_guard(n) else words(n)
        for name in bound:
            uses[name] = uses.get(name, set()) | (words(n) - bound)
            if name.startswith("_") or not isinstance(n, FUNC + (ast.ClassDef,)):
                private.add(name)
                if TABLE.search(name) and not isinstance(n, FUNC + (ast.ClassDef,)):
                    scopes.add(name)
            elif name.startswith("test_") or "selftest" in name or name.startswith("Test"):
                scopes.add(name)
    scopes |= {n for n in uses if n.startswith("test_") or "selftest" in n and n not in private}
    marked = {n for n in scopes & private if TABLE.search(n)}
    scopes |= {n for n in uses if uses[n] & marked}          # what reads a case table is part of the test
    grew = bool(scopes)
    while grew:
        grew = False
        for n in private - scopes - rest:
            users = {u for u, w in uses.items() if n in w}
            if users and users <= scopes:
                scopes.add(n)
                grew = True
    return scopes


def binds(tree):
    """how often each name is bound, or named in a string or an attribute store"""
    c = collections.Counter()
    for n in ast.walk(tree):
        if isinstance(n, FUNC + (ast.ClassDef,)):
            c[n.name] += 1
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            c[n.id] += 1
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            c[n.attr] += 1
        elif isinstance(n, ast.alias):
            c[n.asname or n.name.split(".")[0]] += 1
            if n.name == "*":
                c["*"] += 1
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            c.update(n.names)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            c[n.value] += 1
    return c


def tables(a, b, names, judge):
    """the test tables of a production module: unchanged (a case table may grow at its end), and nobody new touches them"""
    for name in sorted(names - {n.name for n in a.body if isinstance(n, FUNC + (ast.ClassDef,))}):
        was, now = ([n for n in t.body if name in data_names(n)] for t in (a, b))
        try:
            same = len(was) == len(now) and all(dump(x) == dump(y) or judge.grew(x, y) for x, y in zip(was, now))
        except Refused as e:
            return str(e)
        if not same:
            return "the test table %s changed (only a list of cases may grow, at its end)" % name
        out_a, out_b = (sum(name in words(n) for n in t.body if not names_of(n) & names) for t in (a, b))
        extra = {n.name for n in b.body if isinstance(n, FUNC + (ast.ClassDef,)) and name in words(n)} - names
        if out_b > out_a or extra - {n.name for n in a.body if isinstance(n, FUNC + (ast.ClassDef,)) and name in words(n)}:
            return "the test table %s is used in a new place, outside the old test code" % name
    return ""


def test_scopes(old, new, new_files=(), strict=False):
    """the checks inside a production .py: same rule as test_file, for the test functions only"""
    a, b = ast.parse(old), ast.parse(new)
    names = scope_names(a)
    if not names:
        return ""
    judge = Added(ast.Module(body=[n for n in a.body if names_of(n) & names], type_ignores=[]), new_files, strict)
    judge.plain = plain_called(a)
    ba, bb = binds(a), binds(b)
    for n in sorted(names) + ["*"]:
        if bb[n] > ba[n]:
            return "the test function %s is bound or named once more than before (a second definition hides the first)" % n
    why = tables(a, b, names, judge)
    if why:
        return why
    old_top = {n.name: n for n in a.body if getattr(n, "name", "") in names}
    new_top = {n.name: n for n in b.body if getattr(n, "name", "") in names}
    try:
        for name, node in old_top.items():
            other = new_top.get(name)
            if other is None or type(other) is not type(node) or not judge.same(node, other):
                return "the test function %s is gone, decorated or has other arguments" % name
            inside(node, other, judge, "the file", True)
    except Refused as e:
        return str(e)
    return ""


def _main_guard(n):
    return isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and getattr(n.test.left, "id", "") == "__name__"


def reach(src, test=False):
    """Counter of the things a production file must not gain"""
    c, tree = collections.Counter(), ast.parse(src)
    body = ast.Module(body=[n for n in tree.body if not _main_guard(n)], type_ignores=[])
    imported = {(a.asname or a.name.split(".")[0]) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    handed = {a.arg for n in ast.walk(tree) if isinstance(n, FUNC) for a in ast.walk(n.args) if isinstance(a, ast.arg)}
    run = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    top = [n for n in body.body if not isinstance(n, FUNC + (ast.ClassDef,))]
    for n in ast.walk(body):
        name = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""
        if isinstance(n, ast.alias):
            name = n.name.split(".")[-1]                     # the real name: `import _exit as bye` is still _exit
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for part in (getattr(n, "module", None) or "").split(".") + [p for a in n.names for p in a.name.split(".")]:
                if part in ("tests", "conftest") or part.startswith("test_"):
                    c["an import from the tests (%s)" % part] += 1
        if name in PLAIN_WORDS and not isinstance(n, ast.alias) and getattr(getattr(n, "value", None), "id", "") not in imported:
            name = ""
        if isinstance(n, ast.Constant) and n.value in INSIDE[:3]:
            name = n.value
        if name == "globals" and (isinstance(n, ast.Attribute) or name in handed and id(n) not in run):
            name = ""                                        # a field or an argument of that name, not Python's globals()
        if name in INSIDE:
            c["code that reaches into a loaded module, tests included (%s)" % name] += 1
        if name == "stack":
            c["code that behaves differently while a test runs (inspect.stack)"] += 1
        if name in EXITS - {"signal"}:
            c["a way to end the process, tests included (%s)" % name] += 1
        if name in TEST_WORDS:
            c["code that behaves differently while a test runs (%s)" % name] += 1
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and TEST_ENV.search(n.value):
            c["code that behaves differently while a test runs (%s)" % n.value[:40]] += 1
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and "selftest" in n.value and len(n.value) < 40:
            c["code that reaches into a test (%s)" % n.value] += 1
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            base = n.value.attr if isinstance(n.value, ast.Attribute) else getattr(n.value, "id", "")
            if base in RUNNER or TEST_NAME.search(n.attr) or base.startswith("test_") or base.endswith("_test"):
                c["a store into a test module or the interpreter (%s.%s)" % (base, n.attr)] += 1
        if isinstance(n, ast.Subscript) and isinstance(n.ctx, (ast.Store, ast.Del)) and last_name(n.value) in ("modules", "__dict__"):
            c["a store into a loaded module, tests included"] += 1
        if isinstance(n, ast.Call) and last_name(n.func) in ("setattr", "delattr", "__setattr__", "settrace", "setprofile") \
                and not (test and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "monkeypatch"):
            c["code that rewrites objects at run time, tests included (%s)" % last_name(n.func)] += 1
    for t in top:                                            # at import: no patching of another module
        for n in ast.walk(t):
            if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.ctx, (ast.Store, ast.Del)):
                base = n
                while isinstance(base, (ast.Attribute, ast.Subscript)):
                    base = base.value
                if getattr(base, "id", "") in imported:
                    c["an import that changes another module for every test after it"] += 1
            if isinstance(n, ast.Call) and last_name(n.func) == "start" and "patch" in dump(n.func):
                c["an import that changes another module for every test after it"] += 1
    return c


def new_test(src):
    """a brand-new file among the tests: it may import and call what it likes, but not leave it changed for the tests after it.
    Changed may be what it made itself, `self`, and what pytest's monkeypatch puts back."""
    tree = ast.parse(src)
    shared = {(a.asname or a.name.split(".")[0]) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for n in tree.body:
        why = leaves_changed(n, shared, isinstance(n, ast.ClassDef) or getattr(n, "name", "").startswith("test"))
        if why:
            return "a new test file, " + why
    return ""


def is_fixture(f):
    return any(last_name(d.func if isinstance(d, ast.Call) else d) == "fixture" for d in f.decorator_list)


def leaves_changed(node, shared, test=True):
    """"" or how this new piece of test code changes something for the tests after it. shared = the names that belong to more than this
    piece. test = it is a test: what pytest hands to it is its own; what a helper is handed may be a module."""
    shared = set(shared)
    if isinstance(node, FUNC) and not test and not is_fixture(node):
        shared |= {a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs} - {"self", "cls"}
        if any(isinstance(n, ast.Name) and n.id == "monkeypatch" for n in ast.walk(node)):
            return "line %d: a monkeypatch outside of a test" % node.lineno
    local = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} if isinstance(node, FUNC) else set()
    local |= {a.arg for n in ast.walk(node) if isinstance(n, FUNC) and (n is not node or test or is_fixture(n)) for a in ast.walk(n.args) if isinstance(a, ast.arg)}
    local -= {x for n in ast.walk(node) if isinstance(n, ast.Global) for x in n.names}
    inside = {(a.asname or a.name.split(".")[0]) for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    local, shared = local - inside, shared | inside          # a module is everybody's, wherever it is imported
    outer, shared = shared, shared - local
    more = True
    while more:                                              # x = shelf.CASES: x is as shared as shelf
        more = False
        for n in ast.walk(node):
            pairs = [p for t in n.targets for p in matched(t, n.value)] if isinstance(n, ast.Assign) else \
                [(n.target, e) for e in n.iter.elts] if isinstance(n, (ast.For, ast.AsyncFor)) and isinstance(n.iter, (ast.List, ast.Tuple, ast.Set)) else \
                [(n.target, n.iter)] if isinstance(n, (ast.For, ast.AsyncFor)) and not isinstance(n.iter, ast.Call) else []
            for t, value in pairs:
                if isinstance(t, ast.Name) and t.id not in shared and alias_of(value, shared):
                    shared.add(t.id)
                    more = True
    for n in ast.walk(node):
        line, why = getattr(n, "lineno", getattr(node, "lineno", 0)), ""
        if isinstance(n, ast.Global):
            why = "it sets a name of the whole file (%s)" % n.names[0]
        elif isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.ctx, (ast.Store, ast.Del)):
            base = root(n)
            if base in shared:
                why = "it changes %s for every test after it" % base
        elif isinstance(n, ast.AugAssign) and root(n.target) in shared and not (isinstance(n.value, ast.Constant) and isinstance(n.op, (ast.Add, ast.Sub))):
            why = "it changes %s for every test after it" % root(n.target)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            base, attr = root(n.func), n.func.attr
            if attr in EMPTIES | GROW and base in shared and not (isinstance(n.func.value, ast.Name) and attr in ("add", "update", "insert", "append")
                                                                  and not base.isupper() and base in outer - local and n.func.value.id == base and base in PLAIN_MODULES):
                why = "it changes %s for every test after it" % base
            elif attr in EMPTIES | GROW and base in ("list", "dict", "set", "bytearray", "deque") and n.args and alias_of(n.args[0], shared):
                why = "it changes a list through its type"
            elif attr == "start" and "patch" in dump(n.func):
                why = "a mock that is started and stays"
            elif attr in ("__enter__", "__setattr__", "__delattr__", "__setitem__", "__delitem__", "__setstate__") and not own_super(n.func):
                why = "it calls %s itself" % attr
        elif isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("setattr", "delattr") and n.args and alias_of(n.args[0], shared):
            why = "it changes %s for every test after it" % root(n.args[0])
        name = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else n.name.split(".")[-1] if isinstance(n, ast.alias) else ""
        if name in ("vars", "globals", "exec", "eval", "__import__") and isinstance(n, ast.Name) or name in ("MonkeyPatch", "pytest_plugins", "enter_context", "enterContext") \
                or name in ("import_module", "reload") and not isinstance(n, ast.alias):
            why = "it reaches into the running code (%s)" % name
        if isinstance(n, ast.arguments) and "monkeypatch" in {a.arg for a in n.args[len(n.args) - len(n.defaults):] if n.defaults} | {
                a.arg for a, d in zip(n.kwonlyargs, n.kw_defaults) if d}:
            why = "a monkeypatch of its own"
        if name == "monkeypatch" and not isinstance(getattr(n, "ctx", None), ast.Load):
            why = "a monkeypatch of its own"
        if why:
            return "line %d: %s" % (line, why)
    return ""


def matched(target, value):
    """[(name, its value)]: a, b = x, y sets two names"""
    if isinstance(target, (ast.Tuple, ast.List)):
        if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts):
            return [p for t, v in zip(target.elts, value.elts) for p in matched(t, v)]
        return [(t, value) for t in target.elts]
    return [(target, value)]


PLAIN_MODULES = {"operator", "np", "numpy", "torch"}         # operator.add(a, b) changes nothing


def own_super(func):
    return isinstance(func.value, ast.Call) and getattr(func.value.func, "id", "") == "super" or getattr(func.value, "id", "") in ("object", "type")


def alias_of(value, shared):
    """may this value be the very thing a shared name stands for? What a call gives back counts as new, except the plainest ways to hand it on"""
    if isinstance(value, ast.Call):
        return getattr(value.func, "id", "") in ("getattr", "iter", "next", "vars") and any(alias_of(a, shared) for a in value.args)
    if isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)):
        return root(value) in shared
    if isinstance(value, ast.IfExp):
        return alias_of(value.body, shared) or alias_of(value.orelse, shared)
    if isinstance(value, ast.BoolOp):
        return any(alias_of(v, shared) for v in value.values)
    return isinstance(value, ast.NamedExpr) and alias_of(value.value, shared)


def root(node):
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return getattr(node, "id", "")


def production(old, new, test=False):
    a, b = reach(old, test), reach(new, test)
    for k in sorted(b):
        if b[k] > a[k]:
            return "it gained %s" % k
    return ""


def shadow(path, tracked=(), packages=()):
    """a NEW file whose name takes the place of a standard module, pytest, a start-up file, or a module the repo already has.
    tracked = the repo's files before the change. packages = folders with an __init__.py: a file in one of them is imported
    as package.name and hides nothing outside it. Leave packages empty to be strict."""
    folder, _, base = path.rpartition("/")
    stem = base.split(".", 1)[0]
    if base.endswith((".pth", ".so", ".pyd", ".pyc")) or (base == "__init__.py" and "tests" in path.split("/")):
        return "a file that changes how the tests are loaded"
    if not base.endswith((".py", ".pyi", ".pyw")):
        return ""
    tracked = list(tracked)
    if base == "__init__.py" and folder + ".py" in tracked:
        return "a package that hides the module %s.py" % folder
    if stem in ("sitecustomize", "usercustomize"):
        return "a file that runs before every program"
    if (folder.rpartition("/")[0] if base == "__init__.py" else folder) in packages:
        return ""
    mine = folder.rsplit("/", 1)[-1] if base == "__init__.py" and folder else stem
    if mine in NO_SHADOW:
        return "a file named like a module the tests import (%s)" % mine
    if mine != "__init__" and any(t.endswith(".py") and t.rsplit("/", 1)[-1][:-3] == mine or ("/" + t).endswith("/%s/__init__.py" % mine)
                                  for t in tracked):
        return "a file named like a module that already exists (%s)" % mine
    return ""
