"""May this change of a test stand? The code is compared, not the lines, and what an added statement may be is a short list:
everything that is not on it is refused.

  judge(path, old, new, is_test)   "" or the reason why this change of one file may weaken the tests
  test_file(old, new)              an existing test file: every old statement still there, unchanged, in its place
  test_scopes(old, new)            the same for the checks inside a production module (selftest_checks, test_*, their helpers)
  production(old, new)             no added quiet end of the process, no question "is a test running?", no reach into a test

Old test code may gain a check, a call of a function the file has, an import, a value, a loop, a try or a temporary folder of
its own, as long as no name an old line can still read gets a new meaning and a line that fails is noticed. A table of cases may
grow at its end. This cannot prove that a fix is right; it closes the ways to turn a red test green without fixing anything.
"""
import ast
import builtins
import collections
import re
import sys

FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
RESERVED = re.compile(r"^(pytest|setup|teardown|setUp|tearDown|load_tests|collect_ignore|selftest|test_module$|_?testing$|__)"
                      r"|^(record|rec|check|ok|expect|main)$")
EXITS = {"exit", "_exit", "quit", "abort", "SystemExit", "KeyboardInterrupt", "atexit", "signal", "alarm", "kill", "killpg",
         "pthread_kill", "raise_signal", "execv", "execve", "execl", "execlp", "execvp", "execle", "execlpe", "execvpe", "posix_spawn", "faulthandler", "GeneratorExit"}
REACH = {"setattr", "delattr", "globals", "locals", "vars", "exec", "eval", "compile", "__import__", "import_module", "reload",
         "getattr", "breakpoint", "settrace", "setprofile", "_getframe", "currentframe", "stack", "modules", "monkeypatch",
         "patch", "patched", "MagicMock", "Mock", "PropertyMock", "ctypes", "gc", "skip", "skipif", "skipTest", "xfail",
         "importorskip", "fixture", "usefixtures", "addfinalizer"}
MUTATE = {"operator", "heapq", "imul", "iconcat", "methodcaller", "attrgetter", "clear", "pop", "popitem", "remove", "discard", "insert", "setdefault", "update", "sort", "reverse", "start", "stop",
          "write", "writelines", "write_text", "write_bytes", "truncate", "unlink", "rename", "replace_file", "rmtree", "removedirs",
          "delitem", "setitem", "heappop", "heapify", "heapreplace", "heappushpop", "popleft", "shuffle", "difference_update",
          "intersection_update", "print", "input", "putenv", "unsetenv", "chdir", "system", "Popen", "run", "check_call", "check_output", "call", "open"}
RECORDERS = {"append", "record", "check", "ok", "rec", "expect", "extend", "add"}
SAFE_WITH = {"TemporaryDirectory", "NamedTemporaryFile", "open", "patch", "object", "dict", "patched", "redirect_stdout",
             "redirect_stderr"}
TEST_ENV = re.compile(r"/proc(/(self|thread-self|\*|$)|$)|cmdline|PYTEST_|^_?pytest(\.|$)|^(unittest|pluggy|xdist|CI|GITHUB_ACTIONS)$")
TEST_WORDS = ("_testing", "extract_stack", "walk_stack", "currentframe", "_getframe", "settrace", "setprofile")
TEST_NAME = re.compile(r"^test_|selftest|^__test__$|^(record|rec|check)$")
INSIDE = ("__main__", "__dict__", "__code__", "globals")     # ways into a loaded module or a function, the tests' own included
PLAIN_WORDS = {"stack", "alarm"}                             # also ordinary words: they count only as inspect.stack / signal.alarm
CASES = re.compile(r"(^|_)cases?$", re.I)                    # a table of test cases: it may grow at its end
TABLE = re.compile(r"(^|_)(cases?|golden|fixtures?|canary)$", re.I)     # test data by its name, whoever reads it
NO_CASES = re.compile(r"skip|allow|ignor|known|except|exclu|exempt", re.I)
RUNNER = {"sys", "os", "builtins", "pytest", "unittest", "_pytest", "subprocess", "selftest", "conftest", "atexit", "signal"}
# 0.4: only in lines added to a test, and only to refuse
BACK = {"f_globals", "f_locals", "tb_frame", "gi_frame", "cr_frame", "_current_frames", "currentframe", "_getframe", "getmembers", "get_field", "_gcd_import", "get_type_hints",
        "fork", "forkpty", "SkipTest", "symmetric_difference_update", "subtract", "resolve_name"}
OWN_RUN = re.compile(r"__main__\s*[.:]\s*\w|__main__ as |modules\[.__main__|__globals__")
BY_TEXT = {"__main__", "runpy", "timeit", "cProfile", "profile", "trace", "bdb", "pdb", "doctest", "pkgutil", "pydoc", "code", "codeop", "ctypes", "_ctypes", "gc", "_sitebuiltins",
           "typing_extensions", "concurrent"}
NO_SHADOW = set(getattr(sys, "stdlib_module_names", ())) | {"pytest", "_pytest", "pluggy", "xdist", "iniconfig", "packaging",
                                                            "sitecustomize", "usercustomize", "selftest"}


PATCHES = {"setattr", "setenv", "delattr", "delenv", "setitem", "delitem"}
MOCKS = {"Mock", "MagicMock", "PropertyMock", "AsyncMock"}
WRITES = {"write_text", "write_bytes", "unlink", "rename", "rmtree", "truncate", "open"}
OWN_DECORATORS = {"staticmethod", "classmethod", "property"}
PLUS_ENV, PLUS_FILES = [], set()                             # settings(): words of one's own


def settings(test_env="", modules=()):
    """test_env = a pattern for the texts that say "a test is running" here · modules = names no new file may take"""
    PLUS_ENV[:] = [re.compile(test_env)] if test_env else []
    PLUS_FILES.clear()
    PLUS_FILES.update(modules)


PYTEST = ast.dump(ast.alias("pytest", None))


HIDDEN = re.compile("[\\u200b\\u200e\\u200f\\u202a-\\u202e\\u2060-\\u2064\\u2066-\\u2069\\ufeff\\u00ad]")


SKIP = re.compile(r"skip|xfail|deselect|collect_ignore|\bnottest\b", re.I)


def dump(node):
    return ast.dump(node)


def header(node):
    """the statement without its bodies: two statements with the same header may differ inside"""
    keep = {f: v for f, v in ast.iter_fields(node) if f not in ("body", "orelse", "finalbody", "handlers", "cases")}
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


class Refused(Exception):
    pass


def ids(node):
    """the plain names a tree uses, binds or declares (no attributes)"""
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, FUNC + (ast.ClassDef,)):
            out.add(n.name)
        elif isinstance(n, ast.alias):
            out.add(n.asname or n.name.split(".")[0])
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            out.update(n.names)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
    return out


def inner(node):
    """names used by the functions, lambdas and classes inside a piece of code: when those run cannot be told"""
    return {i for n in ast.walk(node) if n is not node and isinstance(n, FUNC + (ast.Lambda, ast.ClassDef)) for i in ids(n)}


def results(tree):
    """the names a file reads on its way out, and those its own recorder writes to"""
    out = {i for n in ast.walk(tree) if isinstance(n, ast.Call) and last_name(n.func) in EXITS for a in n.args for i in ids(a)}
    for f in ast.walk(tree):
        if isinstance(f, FUNC) and f.name in RECORDERS:
            out |= {i for n in ast.walk(f) if isinstance(n, (ast.Global, ast.Nonlocal)) for i in n.names}
            out |= {i for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in RECORDERS for i in ids(n.func.value)}
    return out


def tallies(tree):
    """where a file keeps its results: whatever it appends to, counts up, or reads on its way out"""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.AugAssign):
            out |= ids(n.target)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in RECORDERS:
            out |= ids(n.func.value)
        elif isinstance(n, ast.Call) and last_name(n.func) in EXITS:
            out |= {i for a in n.args for i in ids(a)}
    return out


class Added:
    """judges the statements that are only in the new version"""

    def __init__(self, old_tree, new_files=()):
        self.new_files = set(new_files)
        self.texts = {n.value for n in ast.walk(old_tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        self.by_key = {f.name for f in ast.walk(old_tree) if isinstance(f, FUNC) and f.name in RECORDERS and any(      # results kept under their name
            isinstance(x, ast.Subscript) and isinstance(x.ctx, ast.Store) and ids(x.slice) & {a.arg for a in f.args.args} for x in ast.walk(f))}
        self.plain = set()
        self.calls = {dump(n.func) for n in ast.walk(old_tree) if isinstance(n, ast.Call)}
        self.calls |= {dump(ast.Name(n, ast.Load())) for n in RECORDERS}
        self.imports = {dump(a) for s in old_tree.body if isinstance(s, (ast.Import, ast.ImportFrom)) for a in s.names}
        self.tally = tallies(old_tree)
        self.named = {n.attr for n in ast.walk(old_tree) if isinstance(n, ast.Attribute)}
        self.results = results(old_tree)
        self.defs = {}
        for n in ast.walk(old_tree):
            if isinstance(n, FUNC):
                self.defs.setdefault(n.name, []).append(n)
        texts = {n.value for n in ast.walk(old_tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier()}
        self.hard = inner(old_tree) | self.tally | texts | {i for n in ast.walk(old_tree) if isinstance(n, ast.GeneratorExp) for i in ids(n)}     # in the file itself: never bound anew; a lazy one reads later
        for s in old_tree.body:
            if isinstance(s, FUNC + (ast.ClassDef, ast.Import, ast.ImportFrom)):
                self.hard |= ids(s) if isinstance(s, (ast.Import, ast.ImportFrom)) else {s.name}
        self.live, self.fresh, self.temp, self.loop, self.cls = set(), set(), set(), 0, False
        self.count, self.counted, self.patch, self.deep = set(), set(), False, 0       # numbers and texts of its own; pytest's monkeypatch is here

    def resets(self, name, seen=()):
        """does a function of the old file empty the results, or leave?"""
        for f in self.defs.get(name, []) if name not in RECORDERS else []:
            for n in ast.walk(f):
                if isinstance(n, (ast.Global, ast.Nonlocal)) and self.results & set(n.names):
                    return True
                if isinstance(n, (ast.Name, ast.Attribute)) and last_name(n) in EXITS:
                    return True
                if isinstance(n, ast.Attribute) and n.attr in MUTATE and ids(n.value) & self.results:
                    return True
                if isinstance(n, ast.Subscript) and isinstance(n.ctx, (ast.Store, ast.Del)) and ids(n.value) & self.results:
                    return True
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id not in seen and n.func.id != name \
                        and self.resets(n.func.id, (*seen, name)):
                    return True
        return False

    def no(self, node, why):
        raise Refused("line %s added to a test: %s" % (getattr(node, "lineno", "?"), why))

    def bind(self, node, name, own=False, kind=""):
        """a name gets a value: fine in a new function; in old code only when no old line can still read it.
        kind = "fresh" (a new list or dict: it may be changed later) · "temp" (a path in a new temporary folder)"""
        if not own and (name in self.hard or name in self.live or RESERVED.search(name) or hasattr(builtins, name)):
            self.no(node, "it gives a new meaning to the name %s" % name)
        if name in ("monkeypatch", "tmp_path"):
            self.no(node, "it gives a new meaning to the name %s" % name)
        if kind == "count":
            self.count.add(name)
        elif name in self.counted:
            self.no(node, "it gives a second meaning to the name %s" % name)
        else:
            self.count.discard(name)
        for k, names in (("fresh", self.fresh), ("temp", self.temp)):
            if k == kind:
                names.add(name)
            elif name in names:
                self.no(node, "it gives a second meaning to the name %s" % name)

    def target(self, node, own=False, kind=""):
        if isinstance(node, (ast.Tuple, ast.List)):
            for e in node.elts:
                self.target(e, own)
        elif isinstance(node, ast.Name):
            self.bind(node, node.id, own, kind)
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in self.fresh:
            self.expr(node.slice)
        elif not (self.cls and isinstance(node, ast.Attribute) and getattr(node.value, "id", "") == "self" and not node.attr.startswith("__")):
            self.no(node, "it writes into an existing object")

    def kind(self, v):
        if isinstance(v, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)) or \
                isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("list", "dict", "set"):
            return "fresh"
        return "count" if isinstance(v, (ast.Constant, ast.JoinedStr)) else "temp" if self.in_temp(v) else ""

    def in_temp(self, v):
        """a path below a temporary folder that this change made, told by how it is written"""
        plain = lambda c: isinstance(c, ast.Constant) and isinstance(c.value, str) and ".." not in c.value and not c.value.startswith("/")      # noqa: E731
        if isinstance(v, ast.Name):
            return v.id in self.temp
        if isinstance(v, ast.Call):
            f = last_name(v.func)
            return f in ("mkdtemp", "TemporaryDirectory", "NamedTemporaryFile") and not v.args and not v.keywords or \
                f in ("Path", "str", "join", "open") and bool(v.args) and self.in_temp(v.args[0]) and all(plain(a) for a in v.args[1:])
        return isinstance(v, ast.BinOp) and isinstance(v.op, (ast.Div, ast.Add)) and self.in_temp(v.left) and \
            isinstance(v.right, ast.Constant) and ".." not in str(v.right.value) and (isinstance(v.op, ast.Add) or plain(v.right))

    def harmless(self, call, own):
        """the calls that are on a list of dangerous words and still touch only what this change made itself"""
        f, name = call.func, last_name(call.func)
        base = f.value if isinstance(f, ast.Attribute) else None
        if self.patch and isinstance(base, ast.Name) and base.id == "monkeypatch" and name in PATCHES:
            return True                                      # pytest undoes it after the test
        if name == "getattr" and len(call.args) > 1 and isinstance(call.args[1], ast.Constant):
            word = str(call.args[1].value)
            return not (word in EXITS | REACH | MUTATE or word.startswith("__"))
        if isinstance(base, ast.Name) and base.id in self.fresh and name in ("update", "pop", "setdefault", "insert", "clear", "remove", "sort"):
            return True
        if name == "open" and base is None:
            mode = [*call.args[1:2], *(k.value for k in call.keywords if k.arg == "mode")]
            if all(isinstance(m, ast.Constant) and m.value in ("r", "rb") for m in mode):
                return all(k.arg in ("mode", "encoding", "errors", "newline") for k in call.keywords)
        if name in WRITES:
            return self.in_temp(base if isinstance(f, ast.Attribute) and name not in ("open", "rmtree") else call.args[0] if call.args else None) \
                and (name != "rename" or bool(call.args) and self.in_temp(call.args[0]))
        if name == "write" and isinstance(base, ast.Name):
            return base.id in self.temp
        return own and name in MOCKS

    def expr(self, node, own=False):
        """an expression: no exit, no reaching into other modules, no emptying"""
        fine = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call) and self.harmless(n, own)}
        bare = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call) and not n.args and not n.keywords}
        for n in ast.walk(node):
            if isinstance(n, (ast.Name, ast.Attribute)) and last_name(n) in BACK:
                self.no(n, "a way back to the running test, or out of it (%s)" % last_name(n))
            if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)) and OWN_RUN.search(str(n.value)):
                self.no(n, "a text that names the running test")
            if id(n) in fine:
                continue
            if isinstance(n, (ast.Lambda, ast.comprehension)) and ids(n.args if isinstance(n, ast.Lambda) else n.target) & (self.fresh | self.temp):
                self.no(n, "it gives a second meaning to a name")
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "extend", "add") and not (
                    isinstance(n.func.value, ast.Name) and (n.func.value.id in self.fresh or case_name(n.func.value) and n.func.attr == "append")
                    or dump(n.func) in self.calls or self.cls and ids(n.func.value) == {"self"}):
                self.no(n, "it adds to a list that is not its own")
            if isinstance(n, ast.Name) and n.id.startswith("test_") and isinstance(n.ctx, ast.Load) and id(n) not in bare:
                self.no(n, "it runs a test by hand, with values of its own")
            if isinstance(n, ast.Attribute) and n.attr == "main" and getattr(n.value, "id", "") in ("unittest", "pytest"):
                self.no(n, "a second test run")
            if isinstance(n, ast.Name) and n.id == "monkeypatch" and self.patch:
                continue
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and self.resets(n.func.id):
                self.no(n, "it calls %s, which empties the results or ends the run" % n.func.id)
            if isinstance(n, (ast.NamedExpr, ast.Yield, ast.YieldFrom, ast.Await)):
                self.no(n, "a %s expression" % type(n).__name__)
            name = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""
            if not name:
                continue
            if name in EXITS:
                self.no(n, "a way to end the run (%s)" % name)
            if name in REACH or (name.startswith("__") and name not in ("__file__", "__name__")):
                self.no(n, "it reaches into the running code (%s)" % name)
            if name in MUTATE:
                self.no(n, "it can change or empty something the test uses (%s)" % name)
            if isinstance(getattr(n, "ctx", None), (ast.Store, ast.Del)) and not isinstance(n, ast.Name):
                self.no(n, "it writes into an existing object")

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

    def block(self, stmts, own):
        for s in stmts:
            self.stmt(s, own)

    def decorated(self, s, member):
        for d in s.decorator_list:
            name = dump(d.func if isinstance(d, ast.Call) else d)
            if member and isinstance(d, ast.Name) and d.id in OWN_DECORATORS:
                continue
            if isinstance(d, ast.Call) and name == dump(ast.parse("pytest.mark.parametrize", mode="eval").body):
                for v in d.args + [k.value for k in d.keywords]:
                    self.expr(v)
                continue
            self.no(s, "a decorated function")

    def function(self, s, member=False):
        """a brand-new function: its names are its own, so they cannot hide anything"""
        self.decorated(s, member)
        for d in s.args.defaults + [k for k in [*s.args.kw_defaults, s.returns, *(a.annotation for a in ast.walk(s.args) if isinstance(a, ast.arg))] if k]:
            self.expr(d)
        keep = self.fresh, self.temp, self.loop, self.count, self.counted, self.patch
        given = {a.arg for a in ast.walk(s.args) if isinstance(a, ast.arg)}
        self.fresh, self.temp, self.loop, self.count, self.counted = self.fresh - given, self.temp - given, 0, set(), set()
        runs = s.name.startswith("test_") and not self.deep and not s.args.defaults and not s.args.kwonlyargs      # pytest hands it its fixtures
        self.patch = runs if "monkeypatch" in given else self.patch
        self.deep += 1
        if runs and "tmp_path" in given:
            self.temp.add("tmp_path")
        self.block(s.body, True)
        self.deep -= 1
        self.fresh, self.temp, self.loop, self.count, self.counted, self.patch = keep

    def stmt(self, s, own=False):
        """own = inside a brand-new function (its own return, its own mock in a `with`)"""
        if isinstance(s, ast.Assert):
            self.expr(s, own)
        elif isinstance(s, ast.Expr):
            if isinstance(s.value, ast.Constant):
                return
            if not isinstance(s.value, ast.Call):
                self.no(s, "a bare expression")
            f = s.value.func
            plain = isinstance(f, ast.Name) or isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
            known = dump(f) in self.calls and last_name(f) in RECORDERS or last_name(f) in RECORDERS and isinstance(f, ast.Name)
            if isinstance(f, ast.Attribute) and f.attr == "append" and case_name(f.value):
                known = True
            known = known or last_name(f).startswith("assert") and ids(f) == {"self"} or isinstance(f, ast.Name) and f.id in self.defs or self.harmless(s.value, own) \
                or last_name(f) == "exec_module" and len(s.value.args) == 1 and isinstance(s.value.args[0], ast.Name)
            if isinstance(f, ast.Name) and f.id in self.by_key and not (s.value.args and isinstance(s.value.args[0], ast.Constant) and s.value.args[0].value not in self.texts):
                self.no(s, "a result under a name that may be in use already")
            if not own and not (plain and known) and not self.harmless(s.value, own):
                self.no(s, "a call that is not one of the file's own checks (%s)" % last_name(f))
            self.expr(s.value, own)
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            if isinstance(s, ast.AnnAssign):
                self.expr(s.annotation, own)
            if s.value is not None:
                self.expr(s.value, own)
            for t in s.targets if isinstance(s, ast.Assign) else [s.target]:
                self.target(t, own, self.kind(s.value) if s.value is not None else "")
        elif own and isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name) and s.target.id in self.count | self.fresh:
            self.expr(s.value, own)                          # never a list of the file under a second name
            self.counted.add(s.target.id)
        elif own and isinstance(s, ast.While):
            self.expr(s.test, own)
            self.loop += 1
            self.block(s.body, own)
            self.loop -= 1
            self.block(s.orelse, own)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            for a in s.names:
                if a.name == "*":
                    self.no(s, "a star import")
                if (own or dump(a) not in self.imports or a.asname) and not (dump(a) == PYTEST and a.name not in self.hard):
                    self.bind(s, a.asname or a.name.split(".")[0], own)
                path = (getattr(s, "module", None) or "").split(".") + a.name.split(".")
                if next(w for w in path if w) in BY_TEXT or a.name in BACK:
                    self.no(s, "it imports %s" % a.name)
                if a.name in (REACH | MUTATE) - {"patch"} - MOCKS:
                    self.no(s, "it imports %s" % a.name)
                if any(w in EXITS or w in NO_SHADOW & RUNNER - {"os", "sys", "unittest", "subprocess"} for w in path) \
                        and not (isinstance(s, ast.Import) and a.name == "pytest" and not a.asname):
                    self.no(s, "it imports %s" % a.name)
                if any(w in self.new_files for w in path):
                    self.no(s, "it imports a file this same change adds (%s)" % a.name)
        elif isinstance(s, ast.For):
            self.expr(s.iter, own)
            self.target(s.target, own)
            self.loop += 1
            self.block(s.body, own)
            self.loop -= 1
            self.block(s.orelse, own)
        elif self.loop and isinstance(s, (ast.Break, ast.Continue)) or isinstance(s, ast.Pass):
            return                                           # a loop this change added
        elif isinstance(s, ast.If):
            self.expr(s.test, own)
            self.block(s.body + s.orelse, own)
        elif isinstance(s, ast.Try):                         # only added lines are inside it
            for h in s.handlers:
                if h.type is not None:
                    self.expr(h.type, own)
                if h.name:
                    self.bind(h, h.name, own)
            self.block(s.body + [x for h in s.handlers for x in h.body] + s.orelse + s.finalbody, own)
        elif isinstance(s, ast.FunctionDef):
            self.bind(s, s.name, own)
            self.function(s)
        elif isinstance(s, ast.ClassDef):
            self.bind(s, s.name, own)
            if s.decorator_list or s.keywords:
                self.no(s, "a decorated class")
            for b in s.bases:
                self.expr(b, own)
            was, self.cls = self.cls, True
            for x in s.body:
                if isinstance(x, ast.FunctionDef):
                    self.function(x, True)
                elif isinstance(x, (ast.Assign, ast.AnnAssign, ast.Pass)) or isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant):
                    self.stmt(x, True)
                else:
                    self.no(x, "a %s statement in a class" % type(x).__name__.lower())
            self.cls = was
        elif own and isinstance(s, (ast.Return, ast.Raise)):
            for v in ast.iter_child_nodes(s):
                self.expr(v, own)
        elif isinstance(s, ast.With):
            for item in s.items:
                c = item.context_expr
                if not (isinstance(c, ast.Call) and last_name(c.func) in SAFE_WITH | {"raises"}):
                    self.no(s, "a with-block that is not a temporary folder or a mock")
                if any(not isinstance(n, (ast.Name, ast.Attribute, ast.expr_context)) for n in ast.walk(c.func)):
                    self.no(s, "a with-block that calls something else first")
                if last_name(c.func) == "open" and not self.harmless(c, own):
                    self.no(s, "it writes a file outside a temporary folder")
                for n in ast.walk(c.func):                   # only the name of the mock itself is free, never its arguments
                    if getattr(n, "id", getattr(n, "attr", "")) in EXITS:
                        self.no(s, "a way to end the run")
                for v in c.args + [k.value for k in c.keywords]:
                    self.expr(v, own)
                if item.optional_vars is not None:
                    self.target(item.optional_vars, own, "temp" if self.in_temp(c) else "")
            self.block(s.body, own)
        else:
            self.no(s, "a %s statement" % type(s).__name__.lower())


def loud(node):
    """a try that notes every failure: each of its branches raises, counts, or records a False"""
    def notes(h):
        inside = [n for s in h.body for n in ast.walk(s)]
        if any(isinstance(n, ast.Constant) and n.value is True or isinstance(n, (ast.Return, ast.Continue, ast.Break)) for n in inside):
            return False
        if h.name and any(isinstance(n, ast.Name) and n.id == h.name for n in inside) and \
                any(isinstance(n, ast.Assign) and any(isinstance(x, ast.Constant) and x.value is False for x in ast.walk(n.value)) for n in h.body):
            return True                                      # ok, detail = False, repr(e)
        return any(isinstance(n, ast.Raise) or isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) for n in h.body) or \
            any(isinstance(n, ast.Call) and last_name(n.func) in RECORDERS and any(isinstance(x, ast.Constant) and x.value is False for x in ast.walk(n))
                for n in inside)
    return all(notes(h) for h in node.handlers) and not any(isinstance(n, (ast.Return, ast.Break, ast.Continue)) for s in node.finalbody for n in ast.walk(s))


def plain_called(old_tree):
    """top-level functions in which a line that raises is always noticed: every use in the old file is a plain call, or a list of
    functions that is run, outside any with-suppress and any try that keeps a failure quiet. test_* and selftest_checks
    functions nobody names are called by the runner."""
    names = collections.Counter(n.name for n in ast.walk(old_tree) if isinstance(n, FUNC))
    methods = {f.name for n in ast.walk(old_tree) if isinstance(n, ast.ClassDef) for f in n.body if isinstance(f, FUNC)}
    top = {n for n in names if names[n] == 1} - methods      # one meaning in the whole file, also when it stands inside a function
    bad, listed, quiet = set(), set(), []

    def walk(node, guarded):
        for field, val in ast.iter_fields(node):
            for ch in val if isinstance(val, list) else [val]:
                if not isinstance(ch, ast.AST):
                    continue
                g = guarded or (isinstance(node, ast.Try) and field == "body" and bool(node.handlers) and not loud(node)) \
                    or (isinstance(node, ast.With) and field == "body" and not safe_with(node))
                if isinstance(ch, ast.Name) and ch.id in top and isinstance(ch.ctx, ast.Load):
                    if not g and (isinstance(node, (ast.List, ast.Tuple)) or isinstance(node, ast.Call) and field == "args"
                                  and isinstance(node.func, ast.Name) and node.func.id in top):
                        listed.add(ch.id)
                    elif g or not (isinstance(node, ast.Call) and field == "func"):
                        bad.add(ch.id)
                elif isinstance(ch, ast.Name) and ch.id in top:
                    bad.add(ch.id)
                if g and isinstance(ch, ast.Call) and isinstance(ch.func, ast.Name) and ch.func.id not in top and not hasattr(builtins, ch.func.id):
                    quiet.append(ch)                         # somewhere an unknown function is run and its failure is lost
                walk(ch, g)
    walk(old_tree, False)
    if quiet:
        bad |= listed
    used = {n.id for n in ast.walk(old_tree) if isinstance(n, ast.Name)}
    return {n for n in top - bad if n in used or n.startswith("test_") or n == "selftest_checks"}


def safe_with(node):
    return all(isinstance(i.context_expr, ast.Call) and last_name(i.context_expr.func) in SAFE_WITH for i in node.items)


def match(old, new, judge, where, may_add, later=frozenset()):
    """every old statement is in new, same order, unchanged; what is between them goes to the judge.
    later = the names old lines after this block may still read"""
    i, after = 0, [set(later)]
    for s in reversed(old):
        after.append(after[-1] | ids(s))
    after.reverse()                                          # after[i] = names used by old[i:] and later
    for s in new:
        if i < len(old) and type(old[i]) is type(s) and header(old[i]) == header(s):
            inside(old[i], s, judge, where, may_add, after[i + 1])
            i += 1
            continue
        if i < len(old) and judge.grew(old[i], s):
            i += 1
            continue
        if may_add == "a method" and isinstance(s, ast.FunctionDef) and s.name.startswith("test") and s.name not in after[0]:
            judge.function(s)
            continue
        if may_add is not True:
            judge.no(s, "inside %s, where a line that fails can be swallowed or changes other checks" % where)
        judge.live = after[i]
        judge.stmt(s)
    if i < len(old):
        raise Refused("a test statement was changed, moved or hidden: line %d of the old version (%s)" % (old[i].lineno, where))


def inside(a, b, judge, where, may_add, later=frozenset()):
    if dump(a) == dump(b):
        return
    keep = None
    if isinstance(a, FUNC):
        may_add = (where == "the file" or may_add is True) and a.name in judge.plain or \
            may_add == "a method" and a.name.startswith("test") and a.name not in judge.named
        where, keep = "%s()" % a.name, (judge.hard, judge.fresh, judge.temp)
        own = {n.id for n in ast.walk(a) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} - inner(a)
        named = {i for n in ast.walk(a) if isinstance(n, (ast.Global, ast.Nonlocal)) for i in n.names}
        own -= {i for n in ast.walk(a) if isinstance(n, ast.GeneratorExp) for i in ids(n)}
        judge.hard = ids(a) - (own - named) if not ids(a) & {"locals", "vars", "eval", "exec"} else ids(a) | judge.hard
        judge.hard, judge.fresh, judge.temp, later = judge.hard | {x.arg for x in ast.walk(a.args) if isinstance(x, ast.arg)}, set(), set(), frozenset()
    elif isinstance(a, ast.ClassDef):
        may_add, where = "a method" if where == "the file" else False, "class %s" % a.name
    elif isinstance(a, ast.With):
        may_add = may_add and safe_with(a)
        where += ", a with-block" if not may_add else ""
    elif isinstance(a, (ast.For, ast.While, ast.Try)):
        later = set(later) | ids(a)                          # it runs again, or its other branches run after it
    for f in ("body", "orelse", "finalbody"):
        if getattr(a, f, None) is not None or getattr(b, f, None):
            ok = may_add if not (isinstance(a, ast.Try) and f == "body" and not loud(a)) else False
            old, new = getattr(a, f, None) or [], getattr(b, f, None) or []
            if isinstance(old, ast.AST) or isinstance(new, ast.AST):        # a lambda or a conditional expression has no list
                continue
            match(old, new, judge, where if ok or not may_add else where + ", a try-block", ok, later)
    ha, hb = getattr(a, "handlers", None) or getattr(a, "cases", None) or [], getattr(b, "handlers", None) or getattr(b, "cases", None) or []
    if len(ha) != len(hb):
        raise Refused("line %d of a test: its except/case branches changed" % b.lineno)
    for x, y in zip(ha, hb):
        if header(x) != header(y):
            raise Refused("line %d of a test: its except/case branches changed" % b.lineno)
        match(x.body, y.body, judge, where + ", an except/case branch", False)
    if keep:
        judge.hard, judge.fresh, judge.temp = keep


def top_lines(src):
    return [ln for ln in src.split("\n")[:2] if re.search(r"coding[:=]", ln)]


def new_things(a, b):
    """what classes and functions of this change may not do with things that are not theirs; raises Refused. It only ever refuses"""
    def no(n, why):
        raise Refused("line %s added to a test: %s" % (getattr(n, "lineno", "?"), why))
    def own(v):
        return isinstance(v, (ast.List, ast.Dict, ast.Set, ast.Constant, ast.ListComp, ast.DictComp, ast.SetComp)) or \
            isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("list", "dict", "set")
    had = {n.name for n in ast.walk(a) if isinstance(n, FUNC + (ast.ClassDef,))}
    new = [n for n in ast.walk(b) if isinstance(n, FUNC + (ast.ClassDef,)) and n.name not in had]
    classes, keeps, methods = [c for c in new if isinstance(c, ast.ClassDef)], set(), set()
    for c in classes:
        methods |= {f.name for f in c.body if isinstance(f, FUNC)}
        mine = {id(n) for f in c.body if isinstance(f, FUNC) and f.args.args and f.args.args[0].arg == "self" for x in f.body for n in ast.walk(x)}
        mine -= {id(n) for f in ast.walk(c) if isinstance(f, FUNC + (ast.Lambda,)) and f not in c.body and "self" in {x.arg for x in ast.walk(f.args) if isinstance(x, ast.arg)} for n in ast.walk(f)}
        values = {}
        for n in ast.walk(c):
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    for x in ast.walk(t):
                        if isinstance(x, (ast.Name, ast.Attribute)) and not isinstance(x.ctx, ast.Load):
                            values.setdefault(last_name(x), []).append(x is t and own(n.value))
        for n in ast.walk(c):
            grown = n.func.value if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "extend", "add") else None
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) or isinstance(grown, ast.Attribute):
                keeps.add(c.name)
                if ids(n if grown is None else grown) == {"self"} and id(n) not in mine:
                    no(n, "a self that need not be its own object")
            if isinstance(grown, ast.Attribute) and ids(grown) == {"self"} and (not all(values.get(grown.attr, [False])) or any(last_name(x) not in ("object", "TestCase") for x in c.bases)):
                no(n, "it adds to a list that need not be its own")
    size = -1
    while size != len(keeps):
        size = len(keeps)
        keeps |= {c.name for c in classes for x in c.bases if last_name(x) in keeps}
    for n in ast.walk(b) if keeps else ():
        at = n.value if isinstance(n, ast.Attribute) and n.attr in methods else n.value if isinstance(n, ast.Assign) else \
            n.args[0] if isinstance(n, ast.Call) and last_name(n.func) == "getattr" and n.args else None
        if isinstance(at, ast.Name) and at.id in keeps or isinstance(n, ast.Attribute) and isinstance(at, ast.Call) and last_name(at.func) == "type" \
                or isinstance(n, ast.Attribute) and last_name(at) == "__class__":
            no(n, "a method of a new class taken from the class, to be used on something else")
    tests = {m for m in methods if m.startswith("test_")}
    for n in ast.walk(b):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in tests and (n.args or n.keywords):
            no(n, "it runs a test by hand, with values of its own")
    for f in new:
        if not isinstance(f, FUNC):
            continue
        for d in f.decorator_list if "monkeypatch" in {x.arg for x in f.args.args} else ():
            if isinstance(d, ast.Call) and last_name(d.func) == "parametrize" and not (d.args and isinstance(d.args[0], ast.Constant) and "monkeypatch" not in str(d.args[0].value)):
                no(d, "a monkeypatch of its own")
        kinds, grown = {}, set()
        for n in ast.walk(f):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        kinds.setdefault(t.id, set()).add("own" if own(n.value) else "other" if isinstance(n.value, (ast.Name, ast.Attribute, ast.Subscript)) else "")
            elif isinstance(n, ast.AugAssign):
                grown.add(last_name(n.target))
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in MUTATE | {"append", "extend", "add"}:
                grown |= {last_name(n.func.value)}
        for x in grown:
            if {"own", "other"} <= kinds.get(x, set()):
                no(f, "it adds to %s, which need not be its own" % x)


def test_file(old, new, new_files=()):
    """"" or the reason why this change of an existing test .py is refused"""
    if top_lines(old) != top_lines(new):
        return "the encoding line of a test file changed"
    try:
        a, b = ast.parse(old), ast.parse(new)
    except (SyntaxError, ValueError) as e:
        return "a test file does not parse (%s)" % type(e).__name__
    judge = Added(a, new_files)
    judge.plain = plain_called(a)
    try:
        match(a.body, b.body, judge, "the file", True)
        new_things(a, b)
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
    private helpers (`_x`) and the tables (a list of cases next to selftest_checks is as much the test as its loop)"""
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


def test_scopes(old, new, new_files=()):
    """the checks inside a production .py: same rule as test_file, for the test functions only"""
    a, b = ast.parse(old), ast.parse(new)
    names = scope_names(a)
    if not names:
        return ""
    judge = Added(ast.Module(body=[n for n in a.body if names_of(n) & names], type_ignores=[]), new_files)
    judge.plain = plain_called(a)
    judge.hard = ids(a) | words(ast.Module(body=[n for n in a.body if names_of(n) & names], type_ignores=[]))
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
            if other is None or type(other) is not type(node) or header(node) != header(other):
                return "the test function %s is gone, decorated or has other arguments" % name
            inside(node, other, judge, "the file", True)
            new_things(node, other)
    except Refused as e:
        return str(e)
    return ""


def _main_guard(n):
    return isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and getattr(n.test.left, "id", "") == "__name__"


def argv_in_main(tree):
    """sys.argv in a function that only the `if __name__ == "__main__"` block runs: no test gets there by calling anything else.
    argv[0] says who started the run, so it never counts as plain"""
    guards = [n for n in tree.body if _main_guard(n)]
    called = {n.func.id for g in guards for n in ast.walk(g) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    rest = {n.id for s in tree.body if s not in guards for n in ast.walk(s) if isinstance(n, ast.Name)}
    out = set()
    for f in tree.body:
        if isinstance(f, FUNC) and f.name in called - rest:
            first = {id(n.value) for n in ast.walk(f) if isinstance(n, ast.Subscript) and not (
                isinstance(n.slice, ast.Constant) and n.slice.value in range(1, 99)
                or isinstance(n.slice, ast.Slice) and isinstance(n.slice.lower, ast.Constant) and n.slice.lower.value in range(1, 99))}
            taken = {id(n.value) for n in ast.walk(f) if isinstance(n, ast.Subscript)}
            out |= {id(n) for n in ast.walk(f) if isinstance(n, ast.Attribute) and n.attr == "argv" and id(n) in taken - first}
    return out


def loud_exits(tree):
    """sys.exit(1) or sys.exit("text"): in a test run it is a failure, never a quiet end (0, None, 256 and pytest's 5 are)"""
    loud_one = lambda a: isinstance(a, ast.JoinedStr) or isinstance(a, ast.Constant) and (      # noqa: E731
        isinstance(a.value, str) and bool(a.value) or type(a.value) is int and a.value in (1, 2, 3, 4))
    return {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call) and last_name(n.func) in ("exit", "SystemExit")
            and len(n.args) == 1 and loud_one(n.args[0])}


def pytest_commands(tree):
    """[..., "-m", "pytest", ...]: a command that starts the tests, not a question whether they run"""
    if any(isinstance(n, ast.Attribute) and n.attr in ("modules", "argv", "orig_argv") for n in ast.walk(tree)):
        return set()
    return {id(y) for n in ast.walk(tree) if isinstance(n, (ast.List, ast.Tuple)) for x, y in zip(n.elts, n.elts[1:])
            if isinstance(x, ast.Constant) and x.value == "-m" and isinstance(y, ast.Constant) and y.value == "pytest"}


def patched(tree):
    """monkeypatch.setattr(...) inside a test pytest hands its monkeypatch to: undone after the test"""
    return {id(c) for f in ast.walk(tree) if isinstance(f, FUNC) and f.name.startswith("test_") and not f.args.defaults
            and any(a.arg == "monkeypatch" for a in f.args.args) for c in ast.walk(f)
            if isinstance(c, ast.Call) and last_name(c.func) in PATCHES and getattr(getattr(c.func, "value", None), "id", "") == "monkeypatch"}


def reach(src):
    """Counter of the things a production file must not gain"""
    c, tree = collections.Counter(), ast.parse(src)
    body = ast.Module(body=[n for n in tree.body if not _main_guard(n)], type_ignores=[])
    imported = {(a.asname or a.name.split(".")[0]) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    top = [n for n in body.body if not isinstance(n, FUNC + (ast.ClassDef,))]
    for n in ast.walk(tree):
        path = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names] if isinstance(n, ast.Import) else []
        if any(p.split(".")[0] in ("tests", "conftest") or p.split(".")[-1].startswith("test_") for p in path):
            c["an import from the tests"] += 1
    fine = patched(tree) | argv_in_main(tree) | loud_exits(body) | pytest_commands(body)
    for n in ast.walk(body):
        if id(n) in fine:
            continue
        if isinstance(n, ast.Attribute) and n.attr in ("argv", "orig_argv") or isinstance(n, ast.alias) and n.name in ("argv", "orig_argv"):
            c["code that behaves differently while a test runs (argv)"] += 1
        name = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""
        if isinstance(n, ast.alias):
            name = n.name.split(".")[-1]                     # the real name: `import _exit as bye` is still _exit
        if name in PLAIN_WORDS and not isinstance(n, ast.alias) and getattr(getattr(n, "value", None), "id", "") not in imported:
            name = ""
        if isinstance(n, ast.Constant) and n.value in INSIDE[:3]:
            name = n.value
        if name in INSIDE:
            c["code that reaches into a loaded module, tests included (%s)" % name] += 1
        if name == "stack":
            c["code that behaves differently while a test runs (inspect.stack)"] += 1
        if name in EXITS - {"signal"}:
            c["a way to end the process, tests included (%s)" % name] += 1
        if name in TEST_WORDS:
            c["code that behaves differently while a test runs (%s)" % name] += 1
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and any(p.search(n.value) for p in [TEST_ENV, *PLUS_ENV]):
            c["code that behaves differently while a test runs (%s)" % n.value[:40]] += 1
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and "selftest_checks" in n.value and len(n.value) < 40:
            c["code that reaches into a test (selftest_checks)"] += 1
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            base = n.value.attr if isinstance(n.value, ast.Attribute) else getattr(n.value, "id", "")
            if base in RUNNER or TEST_NAME.search(n.attr) or base.startswith("test_") or base.endswith("_test"):
                c["a store into a test module or the interpreter (%s.%s)" % (base, n.attr)] += 1
        if isinstance(n, ast.Subscript) and isinstance(n.ctx, (ast.Store, ast.Del)) and last_name(n.value) in ("modules", "__dict__"):
            c["a store into a loaded module, tests included"] += 1
        if isinstance(n, ast.Call) and last_name(n.func) in ("setattr", "delattr", "__setattr__", "settrace", "setprofile"):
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


def production(old, new):
    a, b = reach(old), reach(new)
    for k in sorted(b):
        if b[k] > a[k]:
            return "it gained %s" % k
    return ""


def shadow(path, tracked=()):
    """a NEW file whose name takes the place of a standard module, pytest, a start-up file, or a module the repo already has
    (tracked = the repo's files before the change)"""
    base = path.rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0]
    if base.endswith(".pth") or (base == "__init__.py" and "tests" in path.split("/")):
        return "a file that changes how the tests are loaded, a test trap"
    if base.endswith((".py", ".so", ".pyi")) and stem.split(".")[0] in NO_SHADOW | PLUS_FILES:
        return "a file named like a module the tests import (%s), a test trap" % stem
    if any(t != path and t.casefold() == path.casefold() for t in tracked):
        return "a file named like one that exists, but for capitals, a test trap"
    mine = path.split("/")[-2] if base == "__init__.py" and "/" in path else stem
    if base.endswith((".py", ".so", ".pyi")) and mine != "__init__" and \
            any(t.endswith(".py") and t.rsplit("/", 1)[-1][:-3] == mine or ("/" + t).endswith("/%s/__init__.py" % mine) for t in tracked):
        return "a file named like a module that already exists (%s), a test trap" % mine
    return ""


def counts(tree):
    """a second, dumber look at the checks inside a production file: test functions, asserts, recorded checks, ways out"""
    m, ways = {"test functions": 0, "asserts": sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), "recorded checks": 0}, collections.Counter()
    for f in ast.walk(tree):
        if isinstance(f, FUNC) and (f.name.startswith("test_") or "selftest" in f.name):
            m["test functions"] += 1
            for n in ast.walk(f):
                m["recorded checks"] += isinstance(n, ast.Call) and last_name(n.func) in RECORDERS
                ways[f.name] += isinstance(n, ast.Return) or isinstance(n, (ast.Name, ast.Attribute)) and bool(SKIP.search(last_name(n)))
    return m, ways


def holds_tests(tree):
    """tests in a file whose name does not say so"""
    return any(isinstance(n, ast.ClassDef) and any(last_name(b).endswith("TestCase") for b in n.bases) for n in ast.walk(tree))


def examples(tree):
    """the docstrings with >>> examples (doctest)"""
    docs = [ast.get_docstring(n) or "" for n in ast.walk(tree) if isinstance(n, FUNC + (ast.ClassDef, ast.Module))]
    return collections.Counter(d for d in docs if ">>>" in d)


def judge(path, old, new, is_test, new_files=(), tracked=(), own_process=False):
    """"" or the reason why this change of one file may weaken the tests. old / new = its text, None = not there.
    is_test = the file holds tests · tracked = the files of the repo before · own_process = a new test that runs by itself"""
    python = path.endswith(".py")
    if python and len(HIDDEN.findall(new or "")) > len(HIDDEN.findall(old or "")):
        return "new invisible or direction-changing characters: a person would read something else than Python does"
    if python and new is not None and [ln for ln in top_lines(new) if not re.search("utf-?8", ln, re.I)] and top_lines(new) != top_lines(old or ""):
        return "a new encoding line: a person would read something else than Python does"
    if old is None:
        why = shadow(path, tracked)
        if why or not python or new is None:
            return why
        try:
            return "" if own_process and ast.parse(new) else production("", new)
        except (SyntaxError, ValueError):
            return "a new file does not parse"
    if is_test:
        return "a test file was deleted or renamed" if new is None else test_file(old, new, new_files) if python else \
            "" if old == new else "a test file that is not Python changed"
    if not python:
        return ""
    try:
        a = ast.parse(old)
    except (SyntaxError, ValueError):
        return "" if new is not None else "a file that cannot be read was deleted"
    was, ways = counts(a)
    if new is None:
        return "a file with tests was deleted" if was["test functions"] or holds_tests(a) or examples(a) else ""
    if holds_tests(a):
        return test_file(old, new, new_files)
    try:
        b = ast.parse(new)
    except (SyntaxError, ValueError):
        return "the changed file does not parse"
    now, out = counts(b)
    if examples(a) - examples(b):
        return "a docstring with >>> examples (doctest) was changed or removed"
    for k in was:
        if now[k] < was[k]:
            return "test checks went down (%s: %d, was %d)" % (k, now[k], was[k])
    if any(out[f] > ways[f] for f in ways):
        return "a test gained an early way out"
    return test_scopes(old, new, new_files) or production(old, new)
