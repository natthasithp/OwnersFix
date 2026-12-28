"""May this change of a test stand? The code is compared, not the lines, and what an added statement may be is a short list:
everything that is not on it is refused.

  judge(path, old, new, is_test)   "" or the reason why this change of one file may weaken the tests
  test_file(old, new)              an existing test file: every old statement still there, unchanged, in its place
  test_scopes(old, new)            the same for the checks inside a production module (selftest_checks, test_*, their helpers)
  production(old, new)             no added quiet end of the process, no question "is a test running?", no reach into a test
  Follow(texts, is_test, tracked)  what the whole change renamed or moved, so that the tests may call it by its new name

Old test code may gain a check, a call of a function the file has, an import, a value, a loop, a try or a temporary folder of
its own, as long as no name an old line can still read gets a new meaning and a line that fails is noticed. Lists of cases may
grow. Imports, helpers, docstrings and type hints may be tidied. This cannot prove that a fix is right; it closes the ways to turn a red test green without fixing anything.
"""
import ast
import builtins
import collections
import contextlib
import difflib
import re
import symtable
import sys
import unittest

FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
TRY = (ast.Try, getattr(ast, "TryStar", ast.Try))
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
             "redirect_stderr", "subTest"}
RAISES = {"raises", "warns", "assertRaises", "assertRaisesRegex"}         # the only blocks that expect a failure of what is in them
TEST_ENV = re.compile(r"/proc(/(self|thread-self|\*|$)|$)|cmdline|PYTEST_|^_?pytest(\.|$)|^(unittest|pluggy|xdist|CI|GITHUB_ACTIONS)$")
TEST_WORDS = ("_testing", "extract_stack", "walk_stack", "currentframe", "_getframe", "settrace", "setprofile")
TEST_NAME = re.compile(r"^test_|selftest|^__test__$|^(record|rec|check)$")
INSIDE = ("__main__", "__dict__", "__code__", "globals")     # ways into a loaded module or a function, the tests' own included
PLAIN_WORDS = {"stack", "alarm"}                             # also ordinary words: they count only as inspect.stack / signal.alarm
CASES = re.compile(r"(^|_)cases?$", re.I)                    # a table of test cases: it may grow at its end
TABLE = re.compile(r"(^|_)(cases?|golden|fixtures?|canary)$", re.I)     # test data by its name, whoever reads it
NO_CASES = re.compile(r"skip|allow|ignor|known|except|exclu|exempt", re.I)
RUNNER = {"sys", "os", "builtins", "pytest", "unittest", "_pytest", "subprocess", "selftest", "conftest", "atexit", "signal"}
NO_SHADOW = set(getattr(sys, "stdlib_module_names", ())) | {"pytest", "_pytest", "pluggy", "xdist", "iniconfig", "packaging",
                                                            "sitecustomize", "usercustomize", "selftest"}


AT = "ownersfix_at__"                                     # see Follow: the one spelling of a function that moved or got a new name
PATCHES = {"setattr", "setenv", "delattr", "delenv", "setitem", "delitem"}
MOCKS = {"Mock", "MagicMock", "PropertyMock", "AsyncMock"}
WRITES = {"write_text", "write_bytes", "unlink", "rename", "rmtree", "truncate", "open"}
OWN_LISTS = {"update", "pop", "popitem", "setdefault", "insert", "clear", "remove", "discard", "sort", "reverse"}
CALLS = {"update", "remove", "insert", "start", "stop", "run", "open", "call", "write", "rename"}       # what a function of the product may be called
OWN_DECORATORS = {"staticmethod", "classmethod", "property"}
DECORATORS = re.compile(r"((contextlib\.)?(async)?contextmanager|(dataclasses\.)?dataclass|((unittest\.)?mock\.)?patch(\.object|\.dict)?|pytest\.mark\.(?!only|focus)\w+)")
FIXTURES = re.compile(r"\b(monkeypatch|tmp_path)\b")         # what the rules trust because pytest makes it
PLUS_ENV, PLUS_FILES = [], set()                             # settings(): words of one's own


def settings(test_env="", modules=()):
    """test_env = a pattern for the texts that say "a test is running" here · modules = names no new file may take"""
    PLUS_ENV[:] = [re.compile(test_env)] if test_env else []
    PLUS_FILES.clear()
    PLUS_FILES.update(modules)


PYTEST = ast.dump(ast.alias("pytest", None))
PARAMETRIZE = ast.dump(ast.parse("pytest.mark.parametrize", mode="eval").body)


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


def reads(tree, top=True):
    """the names that the functions and classes in a piece of code read from outside; top = also what its own lines read"""
    def look(t, inside):
        out = {y.get_name() for y in t.get_symbols() if (y.is_global() if inside else top and y.is_referenced())}
        return out.union(*(look(c, True) for c in t.get_children()))
    return look(symtable.symtable(ast.unparse(tree), "x", "exec"), False)


def bound(tree):
    """how often each plain name is bound, wherever that is"""
    c = collections.Counter()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            c[n.id] += 1
        elif isinstance(n, ast.arg):
            c[n.arg] += 1
        elif isinstance(n, FUNC + (ast.ClassDef, ast.ExceptHandler)) and n.name:
            c[n.name] += 1
        elif isinstance(n, ast.alias):
            c[n.asname or n.name.split(".")[0]] += 1
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            c.update(n.names)
    return c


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


def dynamic(tree):
    """code that can read any name without writing it"""
    return any(isinstance(n, ast.Name) and n.id in ("eval", "exec", "locals", "globals") or isinstance(n, ast.Call) and getattr(n.func, "id", "") == "vars" and not n.args
               for n in ast.walk(tree))


def inner(node):
    """names used by the functions, lambdas and classes inside a piece of code: when those run cannot be told"""
    return {i for n in ast.walk(node) if n is not node and isinstance(n, FUNC + (ast.Lambda, ast.ClassDef, ast.GeneratorExp)) for i in ids(n)}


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

    def __init__(self, old_tree, new_files=(), tracked=()):
        self.new_files = set(new_files)
        self.packages = {t[:-3].replace("/", ".") for t in tracked if t.endswith(".py")}
        self.plain = set()
        self.calls = {dump(n.func) for n in ast.walk(old_tree) if isinstance(n, ast.Call)}
        self.calls |= {dump(ast.Name(n, ast.Load())) for n in RECORDERS}
        self.imports = {dump(s) for s in old_tree.body if isinstance(s, (ast.Import, ast.ImportFrom))}
        self.tally = tallies(old_tree)
        self.named = {n.attr for n in ast.walk(old_tree) if isinstance(n, ast.Attribute)}
        self.words = words(old_tree)
        self.results = results(old_tree)
        self.defs = {}
        for n in ast.walk(old_tree):
            if isinstance(n, FUNC):
                self.defs.setdefault(n.name, []).append(n)
        self.aio = any(isinstance(n, ast.AsyncFunctionDef) and n.name.startswith("test") for n in ast.walk(old_tree))
        params = {n for f in ast.walk(old_tree) if isinstance(f, FUNC) for d in f.decorator_list if isinstance(d, ast.Call) and dump(d.func) == PARAMETRIZE for n in d.args[:1]}
        texts = {n.value for n in ast.walk(old_tree) if n not in params and isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier()}
        self.known = {i for s in old_tree.body for i in bound(s)}
        self.known |= {i for n in ast.walk(old_tree) if isinstance(n, (ast.Import, ast.ImportFrom)) or isinstance(n, ast.Assign) and any(
            isinstance(x, ast.Attribute) and x.attr in MUTATE | REACH for x in ast.walk(n.value)) for i in bound(n)}
        self.star = "*" in self.known
        self.hard = (inner(old_tree) if self.star or dynamic(old_tree) else reads(old_tree, False)) | self.tally | texts
        self.handed = {a.arg for n in ast.walk(old_tree) if isinstance(n, FUNC) and (n.decorator_list or n.name.lower().startswith("test"))
                      for a in ast.walk(n.args) if isinstance(a, ast.arg)}      # what pytest hands to a test, by its name
        self.modules, self.classes = set(), {}               # names that are surely a module of the repo · classes of this file, with their methods
        times = bound(old_tree)
        for s in old_tree.body:                              # in the file itself: never bound anew
            if isinstance(s, (ast.Import, ast.ImportFrom)):
                self.hard |= ids(s)
                self.modules |= {i for i in self.module(s) if times[i] == 1}
            elif isinstance(s, FUNC + (ast.ClassDef,)):
                self.hard.add(s.name)
                if isinstance(s, ast.ClassDef) and times[s.name] == 1:
                    self.a_class(s)
        self.live, self.fresh, self.temp, self.made, self.good, self.loop, self.cls, self.me = set(), set(), set(), set(), set(), 0, 0, ""
        self.count, self.counted, self.patch, self.deep = set(), set(), False, 0       # numbers and texts of its own; pytest's monkeypatch is here
        self.steady = True                                   # every line of this block runs, or none after it does
        self.tied, self.ever = set(), set()                  # names that may stand for something old · names that were an object of its own
        self.local, self.raising, self.patching, self.lists = False, 0, 0, set()
        self.mixed = set(self.known)                         # names that also had another value
        self.runs, self.asyncs = False, set()                # in a test that pytest runs · the async ones of this change
        self.asks = any(isinstance(n, ast.Call) and last_name(n.func) in ("getattr", "hasattr") and not isinstance(n.args[-1 if len(n.args) < 2 else 1], ast.Constant) for n in ast.walk(old_tree) if getattr(n, "args", None))
        self.notes = set()                                   # where a selftest keeps its results
        self.patched = False                                 # something that is no module was mocked
        self.kept = set()                                    # self.x of new classes that may be changed
        self.added = set()                                   # functions and classes of this change
        self.types = {i for s in old_tree.body if isinstance(s, ast.ImportFrom) for i in ids(s)}

    @contextlib.contextmanager
    def scope(self, **new):
        """what is learned inside a block, a function or a class is forgotten after it: it may not have run"""
        keep = dict(vars(self))
        vars(self).update({k: type(v)(v) for k, v in keep.items() if k in ("fresh", "temp", "made", "count", "modules", "classes")}, **new)
        yield
        vars(self).update(keep)

    def module(self, s):
        """the name an import gives to a module of the repo: its functions may be called whatever they are called"""
        for a in s.names:
            path = ".".join(x for x in (getattr(s, "module", ""), a.name) if x)
            if path.split(".")[0] in NO_SHADOW | RUNNER or "." in a.name and not a.asname:
                continue
            if re.search(r"(^|\.)_?(tests?|conftest)([._]|$)", path):
                continue                                     # it may keep the results
            if isinstance(s, ast.Import) or not s.level and any(("." + p).endswith("." + path) for p in self.packages):
                yield a.asname or a.name

    def a_class(self, s):
        """a class whose call surely makes a new object"""
        methods = {f.name for f in s.body if isinstance(f, FUNC) and not any(getattr(d, "id", "") in OWN_DECORATORS for d in f.decorator_list)}
        odd = any(isinstance(f, FUNC) and f.decorator_list or isinstance(f, (ast.Assign, ast.AnnAssign)) and any(isinstance(n, (ast.Call, ast.Attribute)) for n in ast.walk(f)) for f in s.body)
        if not odd and not {"__new__", "__setattr__", "__dict__", "__class__"} & (self.words | methods) and all(isinstance(b, ast.Name) and (b.id in self.classes or hasattr(builtins, b.id)) for b in s.bases) \
                and not s.keywords and all(last_name(getattr(d, "func", d)) == "dataclass" for d in s.decorator_list):
            self.classes[s.name] = methods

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
        kind = "fresh" (a new list, dict or object: it may be changed later) · "made" (a new object that holds old ones) · "temp" (a path in a new
        temporary folder)"""
        if not own and (name in self.hard or name in self.handed and not self.local and not isinstance(node, FUNC + (ast.ClassDef,)) or name in self.live or not self.local and (RESERVED.search(name) or hasattr(builtins, name))):
            self.no(node, "it gives a new meaning to the name %s" % name)
        if name in {"monkeypatch", "tmp_path", "self", self.me} or name in MOCKS and getattr(node, "module", "") not in ("mock", "unittest.mock"):
            self.no(node, "it gives a new meaning to the name %s" % name)
        if kind == "count":
            self.count.add(name)
        elif name in self.counted:
            self.no(node, "it gives a second meaning to the name %s" % name)
        elif not kind:
            self.mixed.add(name)
        if name in self.ever and kind not in ("fresh", "made", "temp"):
            self.no(node, "it gives a second meaning to the name %s" % name)
        self.ever |= {name} if kind in ("fresh", "made", "temp") else set()
        for k, names in (("fresh", self.fresh), ("temp", self.temp), ("made", self.made), ("", self.modules), ("", self.classes)):
            if k and k == kind:
                names.add(name)
            elif name in names:
                self.no(node, "it gives a second meaning to the name %s" % name)

    def target(self, node, own=False, kind=""):
        base = getattr(node, "value", None)
        if isinstance(node, (ast.Tuple, ast.List)):
            for e in node.elts:
                self.target(e, own)
        elif isinstance(node, ast.Name):
            self.bind(node, node.id, own, kind)
        elif isinstance(node, ast.Subscript) and isinstance(base, ast.Name) and base.id in self.fresh:
            self.expr(node.slice)
        elif not (isinstance(node, ast.Attribute) and not node.attr.startswith("__") and isinstance(base, ast.Name)
                  and (base.id == self.me and (self.cls == 3 or self.cls == 2 and node.attr not in self.words) or base.id in self.made and (kind or node.attr not in self.kept))
                  or isinstance(node, ast.Attribute) and node.attr in ("return_value", "side_effect") and self.root(base) in self.made):
            self.no(node, "it writes into an existing object")

    @staticmethod
    def root(node):
        """the name before the dots"""
        while isinstance(node, ast.Attribute):
            node = node.value
        return getattr(node, "id", "")

    def kind(self, v):
        if isinstance(v, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
            return "fresh"
        if isinstance(v, ast.Call):
            name, base = last_name(v.func), getattr(v.func, "value", None)
            if isinstance(v.func, ast.Name) and (name in ("list", "dict", "set")):
                return "fresh"
            if isinstance(v.func, ast.Name) and name in self.classes:
                return "made"
            if name in MOCKS:
                return "made"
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

    def tie(self, s):
        """a name that gets a value made from something old may be that thing itself"""
        value = ids(getattr(s, "value", None) or getattr(s, "iter", None) or ast.Pass())
        if value & (self.tied | (self.live | self.hard) - self.modules - set(self.classes) - set(self.defs) - self.types):
            self.tied |= {i for t in getattr(s, "targets", None) or [s.target] for i in ids(t)}

    def harmless(self, call, own):
        """the calls that are on a list of dangerous words and still touch only what this change made itself"""
        f, name = call.func, last_name(call.func)
        base = f.value if isinstance(f, ast.Attribute) else None
        if self.patch and isinstance(base, ast.Name) and base.id == "monkeypatch" and name in PATCHES:
            return True                                      # pytest undoes it after the test
        if name == "getattr" and len(call.args) > 1 and isinstance(call.args[1], ast.Constant):
            word = str(call.args[1].value)
            return not (word in EXITS | REACH | MUTATE or word.startswith(("__", "test")))
        if isinstance(base, ast.Name) and (base.id in self.fresh and name in OWN_LISTS or base.id == "asyncio" and name == "run"):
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

    def mine(self, v):
        """self.x of a new class, and x never holds anything but a list, a dict, a number or a text of its own"""
        return isinstance(v, ast.Attribute) and self.me and getattr(v.value, "id", "") == self.me and v.attr in self.good

    def expr(self, node, own=False):
        """an expression: no exit, no reaching into other modules, no emptying"""
        fine = {id(n) for n in ast.walk(node) if own and isinstance(n, ast.Attribute) and n.attr == "__init__" and dump(n.value) == dump(ast.Call(ast.Name("super", ast.Load()), [], []))}
        fine |= {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call) and (self.harmless(n, own) or isinstance(n.func, ast.Attribute)
                and getattr(n.func.value, "id", "") in self.modules and n.func.attr in CALLS)}      # P.update(...) is a function of the product
        ran = {id(n.args[0].func) for n in ast.walk(node) if isinstance(n, ast.Call) and dump(n.func) == dump(ast.parse("asyncio.run", mode="eval").body) and n.args and isinstance(n.args[0], ast.Call)}
        asked = {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Attribute)} | {id(a) for n in ast.walk(node) if isinstance(n, ast.Call) and last_name(
            n.func) in PATCHES | {"object", "dict", "multiple", "getattr", "hasattr", "reload"} for a in n.args[:1]}
        bare = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call) and not n.args and not n.keywords}
        for n in ast.walk(node):
            if id(n) in fine or isinstance(n, ast.Attribute) and ast.unparse(n) == "re.compile":
                continue
            if isinstance(n, ast.Call) and (last_name(n.func) in PATCHES | {"patch"} or isinstance(n.func, ast.Attribute) and n.func.attr in ("object", "dict", "multiple")) and n.args and not (
                    isinstance(n.args[0], ast.Constant) and not self.added & set(str(n.args[0].value).split(".")) or self.root(n.args[0]) in self.modules | NO_SHADOW | self.types - self.added):
                self.patched = True                          # an object may then hold a list that is not its own
                if self.kept:
                    self.no(n, "a mock in an object of its own")
            if isinstance(n, ast.Name) and n.id in self.modules and id(n) not in asked:
                self.no(n, "it hands on the module %s" % n.id)
            if isinstance(n, ast.Call) and last_name(n.func) == "type" and len(n.args) > 1:
                self.no(n, "a class made at run time")
            if isinstance(n, (ast.Lambda, ast.comprehension)) and ids(n.args if isinstance(n, ast.Lambda) else n.target) & (
                    self.fresh | self.temp | self.made | self.modules | set(self.classes) | {"self", "cls"}):
                self.no(n, "it gives a second meaning to a name")
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "extend", "add") and not (
                    isinstance(n.func.value, ast.Name) and (n.func.value.id in self.fresh or case_name(n.func.value) and n.func.attr == "append")
                    or dump(n.func) in self.calls or self.mine(n.func.value)):
                self.no(n, "it adds to a list that is not its own")
            if last_name(n).startswith("test_") and isinstance(n.ctx, ast.Load) and id(n) not in bare:
                self.no(n, "it runs a test by hand, with values of its own")
            if last_name(n) in self.asyncs and id(n) not in ran:
                self.no(n, "it holds an async test")
            if isinstance(n, ast.Attribute) and n.attr == "main" and getattr(n.value, "id", "") in ("unittest", "pytest"):
                self.no(n, "a second test run")
            if isinstance(n, ast.Name) and n.id == "monkeypatch" and self.patch:
                continue
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and self.resets(n.func.id):
                self.no(n, "it calls %s, which empties the results or ends the run" % n.func.id)
            if isinstance(n, ast.Attribute) and (n.attr in self.classes.get(getattr(n.value, "id", ""), ()) or last_name(getattr(n.value, "func", None)) == "type"):
                self.no(n, "it takes a method out of its class (%s)" % n.attr)
            if isinstance(n, ast.Yield) and self.patching or (isinstance(n, ast.Await) or getattr(n, "is_async", 0)) and self.patching and not self.runs:
                self.no(n, "it can stop in the middle of a mock, which then stays")
            if isinstance(n, (ast.NamedExpr, ast.YieldFrom)) or not own and isinstance(n, ast.Yield):
                self.no(n, "a %s expression" % type(n).__name__)
            name = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else ""
            if not name or isinstance(n, ast.Name) and name not in EXITS | self.known | {"monkeypatch", "patch", "patched"} and not (
                    name.startswith("__") or hasattr(builtins, name) or self.star):
                continue                                     # a plain name of its own that only sounds like one of these
            if name in EXITS:
                self.no(n, "a way to end the run (%s)" % name)
            if name in REACH or (name.startswith("__") and name not in ("__file__", "__name__")):
                self.no(n, "it reaches into the running code (%s)" % name)
            if name in MUTATE:
                self.no(n, "it can change or empty something the test uses (%s)" % name)
            if isinstance(getattr(n, "ctx", None), (ast.Store, ast.Del)) and not isinstance(n, ast.Name):
                self.no(n, "it writes into an existing object")

    def grow(self, a, b, later=frozenset()):
        """b is a with new cases: they are judged and taken out of b, so that the rest of it can be compared as always"""
        if isinstance(a, FUNC):
            for x, y in zip(a.decorator_list, b.decorator_list):
                if isinstance(x, ast.Call) and isinstance(y, ast.Call) and dump(x.func) == PARAMETRIZE and len(x.args) == len(y.args) == 2:
                    y.args[1] = self.more(x.args[1], y.args[1], True)
        elif isinstance(a, ast.Assign) and len(a.targets) == 1 and isinstance(a.targets[0], ast.Name):
            if case_name(a.targets[0]) or a.targets[0].id in self.lists:
                b.value = self.more(a.value, b.value, a.targets[0].id in self.lists)
        elif isinstance(a, ast.For) and not a.orelse and not set(bound(a)) & (later | self.hard):
            extra = [e for e in getattr(b.iter, "elts", [])[len(getattr(a.iter, "elts", [])):]]
            if self.only_checks(a, all(isinstance(e, ast.Name) and e.id in self.added for e in extra)):
                b.iter = self.more(a.iter, b.iter)

    def more(self, a, b, anywhere=False):
        """[...] with the old cases unchanged and in order, and new ones of the same shape after them (anywhere = also between them)"""
        if not isinstance(a, (ast.List, ast.Tuple)) or type(a) is not type(b) or not a.elts:
            return b
        old, new = [dump(e) for e in a.elts], [dump(e) for e in b.elts]
        extra, i = [], 0
        for e, d in zip(b.elts, new):
            if i < len(old) and d == old[i]:
                i += 1
            else:
                extra.append(e)
        if i < len(old) or not anywhere and (new[:i] != old or any(shape(e) != shape(a.elts[-1]) for e in extra)):
            return b
        for e in extra:
            if not (isinstance(e, ast.Name) and e.id in self.added):
                self.expr(e)
        return a

    def only_checks(self, loop, runs):
        """a loop that checks each case and keeps nothing for the lines after it. runs = the new cases are functions of this change, for a loop that calls them"""
        def fine(s):
            f = s.value.func if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) else None
            if isinstance(s, (ast.If, ast.For, ast.With)):
                return all(fine(x) for x in s.body + getattr(s, "orelse", [])) and (not isinstance(s, ast.With) or safe_with(s))
            return isinstance(s, ast.Assert) or isinstance(s, ast.Assign) and all(isinstance(n, (ast.Name, ast.Tuple, ast.expr_context)) for t in s.targets for n in ast.walk(t)) or \
                f is not None and runs or isinstance(f, ast.Name) and f.id in RECORDERS or isinstance(f, ast.Attribute) and (
                    ids(f) == {"self"} and f.attr.startswith("assert")
                    or f.attr == "append" and getattr(f.value, "id", "") in self.notes and isinstance(s.value.args[0], ast.Tuple) and any(isinstance(e, ast.Compare) for e in s.value.args[0].elts))
        return all(fine(s) for s in loop.body) and not isinstance(loop.body[-1], ast.Assign)

    def block(self, stmts, own):
        with self.scope():
            for s in stmts:
                self.stmt(s, own)

    def decorated(self, s, member=False):
        for d in s.decorator_list:
            f = d.func if isinstance(d, ast.Call) else d
            name = ast.unparse(f)
            if member and name in OWN_DECORATORS:
                continue
            if not (DECORATORS.fullmatch(name) or member and self.cls > 1 and name == "pytest.fixture" and isinstance(d, ast.Name | ast.Attribute)) or SKIP.search(name) or "usefixtures" in name:
                self.no(s, "a decorated function or class")
            if dump(f) == PARAMETRIZE and any(isinstance(n, ast.Name) for v in [*d.args[:1], *(k.value for k in d.keywords if k.arg != "argvalues")] for n in ast.walk(v)):
                self.no(s, "parametrize with names that are not written out")
            for v in d.args + [k.value for k in d.keywords] if isinstance(d, ast.Call) else []:
                self.expr(v, True)
                if any(isinstance(n, ast.Constant) and FIXTURES.search(str(n.value)) for n in ast.walk(v)):
                    self.no(s, "it takes the place of one of pytest's own fixtures")

    def function(self, s, member=False):
        """a brand-new function: its names are its own, so they cannot hide anything"""
        self.asyncs |= {s.name} if isinstance(s, ast.AsyncFunctionDef) and s.name.startswith("test") else set()
        self.decorated(s, member)
        marks = {ast.unparse(getattr(d, "func", d)) for d in s.decorator_list}
        if FIXTURES.search(s.name):
            self.no(s, "it takes the place of one of pytest's own fixtures")
        if isinstance(s, ast.AsyncFunctionDef) and s.name.startswith("test") and not self.deep and not self.aio and not any(re.search("asyncio|anyio|trio", m) for m in marks):
            self.no(s, "an async test in a file that has none: nothing may ever run it")
        for d in [*s.args.defaults, *s.args.kw_defaults, s.returns, *(a.annotation for a in ast.walk(s.args) if isinstance(a, ast.arg))]:
            if d:
                self.expr(d)
        args = [a.arg for a in s.args.posonlyargs + s.args.args]
        given = {a.arg for a in ast.walk(s.args) if isinstance(a, ast.arg)}
        runs = (s.name.startswith("test_") or "pytest.fixture" in marks) and not self.deep and not s.args.defaults and not s.args.kwonlyargs      # pytest hands it its fixtures
        me = args[0] if member and args[:1] == ["cls" if "classmethod" in marks else "self"] and "staticmethod" not in marks else "" if given & {self.me} else self.me
        if given & MOCKS:
            self.no(s, "it gives a new meaning to a mock")
        lost = given | self.mixed
        with self.scope(fresh=self.fresh - lost, temp=self.temp - lost, made=self.made - lost, loop=0, count=set(), counted=set(), ever=set(), mixed=set(given), deep=self.deep + 1,
                        local=True,
                        modules=self.modules - given, classes={k: v for k, v in self.classes.items() if k not in given},
                        me=me, runs=s.name.startswith("test") and not self.deep, patching=0, patch=runs if "monkeypatch" in given else self.patch, raising=0):
            if runs and "tmp_path" in given:
                self.temp.add("tmp_path")
            self.block(s.body, True)

    def stmt(self, s, own=False):
        """own = inside a brand-new function (its own return, its own mock in a `with`)"""
        if isinstance(s, ast.Assert):
            self.expr(s, own)
        elif isinstance(s, ast.Expr):
            if isinstance(s.value, ast.Constant):
                return
            call = s.value.value if isinstance(s.value, ast.Await) else s.value
            if own and isinstance(call, ast.Yield):
                return self.expr(call, own)
            if not isinstance(call, ast.Call):
                self.no(s, "a bare expression")
            f = call.func
            plain = isinstance(f, ast.Name) or isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
            known = dump(f) in self.calls and last_name(f) in RECORDERS or last_name(f) in RECORDERS and isinstance(f, ast.Name)
            if isinstance(f, ast.Attribute) and f.attr == "append" and case_name(f.value):
                known = True
            known = known or last_name(f).startswith("assert") or isinstance(f, ast.Name) and (f.id in self.defs or self.raising) \
                or self.raising and self.root(f) not in self.tied | (self.live | self.hard) - self.modules \
                or last_name(f) == "exec_module" and len(call.args) == 1 and isinstance(call.args[0], ast.Name) \
                or self.local and not ids(s.value) & (self.hard | self.live | self.tied)          # on an object of this test that no old line reads after it
            if not own and not (plain and known) and not self.harmless(call, own):
                self.no(s, "a call that is not one of the file's own checks (%s)" % last_name(f))
            self.expr(s.value, own)
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            if isinstance(s, ast.AnnAssign):
                self.expr(s.annotation)
            if s.value is not None:
                self.expr(s.value, own)
            self.tie(s)
            for t in s.targets if isinstance(s, ast.Assign) else [s.target]:
                if isinstance(t, ast.Tuple) and isinstance(s.value, ast.Tuple) and len(t.elts) == len(s.value.elts) and not any(isinstance(e, ast.Starred) for e in t.elts + s.value.elts):
                    for x, kind in zip(t.elts, [self.kind(v) for v in s.value.elts]):
                        self.target(x, own, kind)            # till, safe = Box(5), Box()
                    continue
                self.target(t, own, self.kind(s.value) if s.value is not None else "")
        elif own and isinstance(s, ast.AugAssign) and (self.mine(s.target) or isinstance(s.target, ast.Name) and s.target.id in (self.count - self.mixed) | self.fresh):
            self.expr(s.value, own)                          # never a list of the file under a second name
            self.counted |= ids(s.target) - {"self"}
        elif own and isinstance(s, ast.While):
            self.expr(s.test, own)
            self.loop += 1
            self.block(s.body, own)
            self.loop -= 1
            self.block(s.orelse, own)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            if getattr(s, "module", "") == AT:
                label = s.names[0].name                      # see Follow
                return None if label in self.known else self.bind(s, label.rpartition("__")[2], own)
            repo = set(self.module(s))
            for a in s.names:
                if a.name == "*":
                    self.no(s, "a star import")
                if (own or dump(ast.ImportFrom(s.module, [a], s.level) if isinstance(s, ast.ImportFrom) else ast.Import([a])) not in self.imports or a.asname) and not (dump(a) == PYTEST and a.name not in self.hard):
                    self.bind(s, a.asname or a.name.split(".")[0], own)
                path = (getattr(s, "module", None) or "").split(".") + a.name.split(".")
                if a.name in (REACH | MUTATE) - {"patch"} - MOCKS and not (a.name == "call" and getattr(s, "module", "") == "unittest.mock"):
                    self.no(s, "it imports %s" % a.name)
                if any(w in EXITS or w in NO_SHADOW & RUNNER - {"os", "sys", "unittest", "subprocess"} for w in path) \
                        and not (isinstance(s, ast.Import) and a.name == "pytest" and not a.asname):
                    self.no(s, "it imports %s" % a.name)
                if any(w in self.new_files for w in path):
                    self.no(s, "it imports a file of this same change that is not plain (%s)" % a.name)
            self.modules |= repo
        elif isinstance(s, (ast.AsyncFor, ast.AsyncWith)) and self.patching and not self.runs:
            self.no(s, "it can stop in the middle of a mock, which then stays")
        elif isinstance(s, (ast.For, ast.AsyncFor)):
            self.expr(s.iter, own)
            self.tie(s)
            self.target(s.target, own)
            self.loop += 1
            self.block(s.body, own)
            self.loop -= 1
            self.block(s.orelse, own)
        elif self.loop and isinstance(s, (ast.Break, ast.Continue)) or isinstance(s, ast.Pass):
            return                                           # a loop this change added
        elif isinstance(s, ast.If):
            self.expr(s.test, own)
            self.block(s.body, own)
            self.block(s.orelse, own)
        elif isinstance(s, ast.Try):                         # only added lines are inside it
            for h in s.handlers:
                if h.type is not None and not (own and dump(h.type) == dump(ast.Name("SystemExit", ast.Load()))):
                    self.expr(h.type, own)
                if h.name:
                    self.bind(h, h.name, own)
            self.raising += bool(s.handlers)
            self.block(s.body, own)
            self.raising -= bool(s.handlers)
            for b in [*(h.body for h in s.handlers), s.orelse, s.finalbody]:
                self.block(b, own)
        elif isinstance(s, FUNC):
            self.bind(s, s.name, own)
            self.function(s)
            self.defs.setdefault(s.name, [])
            self.added.add(s.name)
        elif isinstance(s, ast.ClassDef):
            self.bind(s, s.name, own)
            self.decorated(s)
            if s.keywords:
                self.no(s, "a class with a metaclass")
            for b in s.bases:
                self.expr(b, own)
            held, all_ = {}, [n for n in ast.walk(s) if isinstance(n, ast.Attribute) and getattr(n.value, "id", "") in ("self", "cls") and isinstance(n.ctx, ast.Store)]
            for n in ast.walk(s):                            # self.x = [] everywhere it gets a value, or x = 0 in the class
                for t in n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AnnAssign, ast.AugAssign)) and n.value is not None else []:
                    if t in all_ or n in s.body and isinstance(t, ast.Name):
                        held.setdefault(last_name(t), []).append(isinstance(n, ast.AugAssign) or self.kind(n.value) in (("fresh", "count") if t in all_ else ("count",)))
            own_class = not s.decorator_list and all("TestCase" in ast.unparse(b) or getattr(b, "id", "") in set(self.classes) - self.added for b in s.bases) and not self.patched
            if s.bases and self.kept & {k for x in s.body for k in bound(x)}:
                self.no(s, "a class that changes what another one keeps")
            good = {k for k, v in held.items() if all(v) and sum(n.attr == k for n in all_) + sum(k in bound(x) for x in s.body) == len(v)}
            self.kept |= good if own_class else set()
            old_base = any(ids(b) & self.known - self.modules and "TestCase" not in ast.unparse(b) for b in s.bases)
            aio = self.aio or any(last_name(b) == "IsolatedAsyncioTestCase" for b in s.bases)
            good = set() if not own_class else good - self.words if old_base else good
            with self.scope(cls=2 if old_base else 3, me="", good=good, aio=aio):
                for x in s.body:
                    if isinstance(x, FUNC):
                        self.function(x, True)
                    elif isinstance(x, (ast.Assign, ast.AnnAssign, ast.Pass)) or isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant):
                        self.block([x], True)
                    else:
                        self.no(x, "a %s statement in a class" % type(x).__name__.lower())
            self.a_class(s)
            self.added.add(s.name)
        elif own and isinstance(s, (ast.Return, ast.Raise)):
            for v in ast.iter_child_nodes(s):
                self.expr(v, own)
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            for item in s.items:
                c = item.context_expr
                name = last_name(getattr(c, "func", None))
                if name in SAFE_WITH | RAISES:
                    if any(not isinstance(n, (ast.Name, ast.Attribute, ast.expr_context)) for n in ast.walk(c.func)):
                        self.no(s, "a with-block that calls something else first")
                    if name == "open" and not self.harmless(c, own):
                        self.no(s, "it writes a file outside a temporary folder")
                    if ids(c.func) & EXITS:                  # only the name of the mock itself is free, never its arguments
                        self.no(s, "a way to end the run")
                    for v in c.args + [k.value for k in c.keywords]:
                        if not (own and name in RAISES and getattr(v, "id", "") == "SystemExit" or name == "object" and getattr(v, "id", "") in self.modules and v is c.args[0]):
                            self.expr(v, own)
                elif own:                                    # nothing old is inside it
                    self.expr(c, own)
                else:
                    self.no(s, "a with-block that is not a temporary folder or a mock")
                if item.optional_vars is not None:
                    self.target(item.optional_vars, own, "temp" if self.in_temp(c) else "")
                self.raising += name in RAISES
            patching = any(last_name(getattr(i.context_expr, "func", None)) not in SAFE_WITH - {"patch", "object", "dict", "patched"} for i in s.items) 
            self.patching += patching
            self.block(s.body, own)
            self.patching -= patching
            self.raising -= sum(last_name(getattr(i.context_expr, "func", None)) in RAISES for i in s.items)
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
        given = {n for t in s.targets for n in ([t] if isinstance(t, ast.Name) else getattr(t, "elts", [t]))} if isinstance(s, ast.Assign) and judge.steady else set()
        gone = {n.id for n in given} if all(isinstance(n, ast.Name) for n in given) else set()
        after.append(after[-1] - gone | ids(s.value) if gone else after[-1] | ids(s))
    after.reverse()                                          # after[i] = names old[i:] and later may still read as they are now
    everything = {n for s in old for n in ids(s)}
    for s in new:
        if i < len(old) and type(old[i]) is type(s):
            if header(old[i]) != header(s):
                judge.live = after[i + 1]
                judge.grow(old[i], s, after[i + 1])
            if header(old[i]) == header(s):
                inside(old[i], s, judge, where, may_add, after[i + 1])
                i += 1
                continue
        if may_add == "a method" and isinstance(s, FUNC) and s.name not in everything | judge.words and (
                s.name.startswith("test") or judge.cls and not judge.asks and not hasattr(unittest.IsolatedAsyncioTestCase, s.name) and not RESERVED.search(s.name)):
            judge.function(s, True)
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
    new = {}
    if isinstance(a, FUNC):
        may_add = (where == "the file" or may_add is True) and a.name in judge.plain or \
            may_add == "a method" and a.name.startswith("test") and a.name not in judge.named
        where, later = "%s()" % a.name, frozenset()
        own = {n.id for n in ast.walk(a) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} - inner(a)
        named = {i for n in ast.walk(a) if isinstance(n, (ast.Global, ast.Nonlocal)) for i in n.names}
        hard = ids(a) - (own - named) if not dynamic(a) else ids(a) | judge.hard
        new = {"steady": True, "tied": set(), "ever": set(), "hard": hard | {x.arg for x in ast.walk(a.args) if isinstance(x, ast.arg)}, "fresh": set(), "temp": set(), "made": set(), "local": True,
               "mixed": set(bound(a)), "lists": set(), "notes": own - named if "selftest" in a.name else set(), "cls": 0, "me": "", "modules": judge.modules - set(bound(a)), "classes": {k: v for k, v in judge.classes.items() if k not in bound(a)}}
    elif isinstance(a, ast.ClassDef):
        may_add, where = "a method" if where == "the file" else False, "class %s" % a.name
        new = {"cls": int(all(ast.unparse(x) in ("object", "TestCase", "unittest.TestCase", "unittest.IsolatedAsyncioTestCase") for x in a.bases)),
               "aio": judge.aio or any(last_name(x) == "IsolatedAsyncioTestCase" for x in a.bases)}
    elif isinstance(a, (ast.With, ast.AsyncWith)):
        may_add = may_add and safe_with(a)
        where += ", a with-block" if not may_add else ""
    elif isinstance(a, (ast.For, ast.AsyncFor, ast.While) + TRY):
        later = set(later) | ids(a)                          # it runs again, or its other branches run after it
        new = {"steady": False}
    with judge.scope(**new):
        for f in ("body", "orelse", "finalbody"):
            if getattr(a, f, None) is not None or getattr(b, f, None):
                ok = may_add if not (isinstance(a, TRY) and f == "body" and not loud(a)) else False
                old, now = getattr(a, f, None) or [], getattr(b, f, None) or []
                if isinstance(old, ast.AST) or isinstance(now, ast.AST):    # a lambda or a conditional expression has no list
                    continue
                with judge.scope():
                    match(old, now, judge, where if ok or not may_add else where + ", a try-block", ok, later)
        ha, hb = getattr(a, "handlers", None) or getattr(a, "cases", None) or [], getattr(b, "handlers", None) or getattr(b, "cases", None) or []
        if [header(x) for x in ha] != [header(x) for x in hb]:
            raise Refused("line %d of a test: its except/case branches changed" % b.lineno)
        for x, y in zip(ha, hb):
            match(x.body, y.body, judge, where + ", an except/case branch", False)


class Tidy(ast.NodeTransformer):
    """what a formatter, a type checker or a kind word changes, and no test ever notices"""
    calls = (ast.Call, ast.Await, ast.Yield, ast.YieldFrom, ast.NamedExpr, ast.Lambda)

    def generic_visit(self, node):
        super().generic_visit(node)
        if getattr(node, "body", None) == []:
            node.body = [ast.copy_location(ast.Pass(), node)]
        return node

    def quiet(self, node):
        return node is not None and not any(isinstance(n, self.calls) for n in ast.walk(node))

    def visit_Import(self, node):                            # one name per line
        return [ast.copy_location(ast.Import([a]), node) for a in node.names]

    def visit_ImportFrom(self, node):
        return [ast.copy_location(ast.ImportFrom(node.module, [a], node.level), node) for a in node.names]

    def visit_Expr(self, node):
        text = getattr(node.value, "value", None)
        return None if isinstance(node.value, ast.Constant) and not (isinstance(text, str) and ">>>" in text) else self.generic_visit(node)

    def visit_Assert(self, node):
        seen = {id(n) for v in getattr(node.msg, "values", []) if isinstance(v, ast.FormattedValue) and not v.format_spec and isinstance(v.value, ast.Name)
                and v.value.id in ids(node.test) for n in ast.walk(v)}
        sure = not any(isinstance(n, (ast.comprehension, ast.Lambda, ast.BoolOp, ast.IfExp)) for n in ast.walk(node.test))       # each name in it has a value
        if isinstance(node.msg, ast.Constant) or sure and isinstance(node.msg, ast.JoinedStr) and all(isinstance(v, ast.Constant) or id(v) in seen for v in node.msg.values):
            node.msg = None
        return self.generic_visit(node)

    def visit_FunctionDef(self, node):
        if all(ast.unparse(d).startswith("pytest.") for d in node.decorator_list):
            node.returns = None if self.quiet(node.returns) else node.returns
            for a in ast.walk(node.args):
                if isinstance(a, ast.arg) and self.quiet(a.annotation):
                    a.annotation = None
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef


def parse(text):
    tree = ast.parse(text)
    return tree if {"__doc__", "__annotations__", "get_type_hints", "signature"} & words(tree) else Tidy().visit(tree)


def still(old, new):
    """the top level of two versions without the imports and helpers that only moved, and not across a line that does something"""
    def places(body):
        n, out = 0, {}
        for s in body:
            if not isinstance(s, (ast.Import, ast.ImportFrom, ast.ClassDef) + FUNC):
                n += 1
            elif isinstance(s, (ast.Import, ast.ImportFrom)) or isinstance(s, ast.FunctionDef) and not s.decorator_list and not s.name.startswith("test") \
                    and not s.args.defaults and not any(s.args.kw_defaults):
                out.setdefault(dump(s), []).append(n)
        return out
    read, left = {n.id for n in ast.walk(old) if isinstance(n, ast.Name)} | getattr(old, "took", set()), words(new)
    unused = lambda s: not re.search("test", getattr(s, "module", None) or ".test") and (s.names[0].asname or s.names[0].name) in read - left      # noqa: E731 - it went with the helper that used it
    steps = [[header(s) for s in t.body if not isinstance(s, (ast.Import, ast.ImportFrom, ast.ClassDef) + FUNC)] for t in (old, new)]
    a, b, times = places(old.body), places(new.body), [bound(t) for t in (old, new)]
    same = {d for d in a if len(a[d]) == 1 and d in b and len(b[d]) == 1 and (
        steps[0][:a[d][0]] == steps[1][:b[d][0]] or repr(AT) in d and steps[0][:b[d][0]] == steps[1][:b[d][0]] and b[d] < a[d])}
    out = []
    for t in (old, new):
        out.append([s for s in t.body if not (t is old and isinstance(s, (ast.Import, ast.ImportFrom)) and unused(s)) and (dump(s) not in same or any(c[i] != 1 for c in times for i in names_of(s) | {a.asname or a.name.split(".")[0] for a in getattr(s, "names", [])}))])
    return out


def top_lines(src):
    return [ln for ln in src.split("\n")[:2] if re.search(r"coding[:=]", ln)]


def both(path, old, new, follow):
    """the two versions as they are compared"""
    trees = parse(old), parse(new)
    if AT in old + new:
        raise ValueError(AT)
    if follow and follow.pairs:
        trees = [follow.one_spelling(path, t) for t in trees]
    return trees


def test_file(old, new, new_files=(), tracked=(), path="", follow=None):
    """"" or the reason why this change of an existing test .py is refused"""
    if top_lines(old) != top_lines(new):
        return "the encoding line of a test file changed"
    try:
        a, b = both(path, old, new, follow)
    except (SyntaxError, ValueError) as e:
        return "a test file does not parse (%s)" % type(e).__name__
    judge = Added(a, new_files, tracked)
    judge.plain, judge.lists = plain_called(a), only_cases(a)
    try:
        match(*still(a, b), judge, "the file", True)
    except Refused as e:
        return str(e)
    return ""


def only_cases(tree):
    """the lists of a file that nothing but parametrize reads: one more entry is one more test"""
    read = collections.Counter(n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))
    given = collections.Counter(getattr(d.args[1], "id", "") for f in ast.walk(tree) if isinstance(f, FUNC) for d in f.decorator_list
                                if isinstance(d, ast.Call) and dump(d.func) == PARAMETRIZE and len(d.args) == 2)
    return {n for n in given if n and given[n] == read[n] and not NO_CASES.search(n) and bound(tree)[n] == 1}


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
            for x, y in zip(was, now):
                if type(x) is type(y):
                    judge.grow(x, y)
            same = [dump(x) for x in was] == [dump(y) for y in now]
        except Refused as e:
            return str(e)
        if not same:
            return "the test table %s changed (only a list of cases may grow, at its end)" % name
        out_a, out_b = (sum(name in words(n) for n in t.body if not names_of(n) & names) for t in (a, b))
        extra = {n.name for n in b.body if isinstance(n, FUNC + (ast.ClassDef,)) and name in words(n)} - names
        if out_b > out_a or extra - {n.name for n in a.body if isinstance(n, FUNC + (ast.ClassDef,)) and name in words(n)}:
            return "the test table %s is used in a new place, outside the old test code" % name
    return ""


def test_scopes(old, new, new_files=(), tracked=(), path="", follow=None):
    """the checks inside a production .py: same rule as test_file, for the test functions only"""
    a, b = both(path, old, new, follow)
    names = scope_names(a)
    if not names:
        return ""
    judge = Added(ast.Module(body=[n for n in a.body if names_of(n) & names], type_ignores=[]), new_files, tracked)
    judge.plain = plain_called(a)
    judge.known |= set(bound(a))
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
            later = {n for g in ast.walk(f) if f in tree.body and g is not f and isinstance(g, FUNC) for n in ast.walk(g)}       # they leave that function, not the test
            for n in ast.walk(f):
                m["recorded checks"] += isinstance(n, ast.Call) and last_name(n.func) in RECORDERS
                ways[f.name] += isinstance(n, ast.Return) and n not in later or isinstance(n, (ast.Name, ast.Attribute)) and bool(SKIP.search(last_name(n)))
    return m, ways


def holds_tests(tree):
    """tests in a file whose name does not say so"""
    return any(isinstance(n, ast.ClassDef) and any(last_name(b).endswith("TestCase") for b in n.bases) for n in ast.walk(tree))


def examples(tree):
    """the docstrings with >>> examples (doctest)"""
    docs = [ast.get_docstring(n) or "" for n in ast.walk(tree) if isinstance(n, FUNC + (ast.ClassDef, ast.Module))]
    return collections.Counter(d for d in docs if ">>>" in d)


def plain_file(text, is_test):
    """a new file that an old test file may import: it changes nothing that is not its own."""
    try:
        tree = parse(text)
        judge = Added(ast.parse(""))
        judge.local = not is_test                            # main() and selftest_checks() mean something only among the tests
        judge.block(tree.body, False)                        # nothing that could not stand in the test file itself
        return is_test or not production("", text) and not any(isinstance(s, ast.Expr) for s in tree.body)
    except (Refused, SyntaxError, ValueError):
        return False


class Follow:
    """functions this change renamed or moved without changing them, so that the tests may follow. texts = {path: (old, new)} of the whole change"""

    def __init__(self, texts, is_test, tracked=()):
        self.pairs, self.renamed, trees = {}, set(), {}
        self.files = {p[:-3] for p in {*tracked, *(p for p, t in texts.items() if t[1] is not None)} if p.endswith(".py")}
        for p, pair in texts.items():
            try:
                if p.endswith(".py"):
                    trees[p] = [parse(t or "") for t in pair]
            except (SyntaxError, ValueError):
                pass                                         # judged, and refused, on its own
        self.not_plain = {p.rsplit("/", 1)[-1][:-3] for p, (old, new) in texts.items() if old is None and p.endswith(".py") and not plain_file(new, is_test(p))}
        posing = {a.asname for p, t in trees.items() if not is_test(p) for n in ast.walk(t[1]) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        tops = {p: [self.top(t) for t in pair] for p, pair in trees.items()}
        for p, (old, new) in tops.items():
            tests = {n for n in old if n.lower().startswith("test") or RESERVED.search(n) or is_test(p) and any(getattr(d, "decorator_list", None) for d in old[n])}
            tests |= scope_names(trees[p][0]) if not is_test(p) else set()
            before, after = words(trees[p][0]), words(trees[p][1])
            left = bound(trees[p][1])
            gone = {n: d[0] for n, d in old.items() if n not in tests | posing and len(d) == 1 and isinstance(d[0], FUNC + (ast.ClassDef,)) and not {"*", "__getattr__"} & set(left)}
            fresh = {n: d[0] for n, d in new.items() if n not in before and not RESERVED.search(n) and not n.lower().startswith("test") and len(d) == 1 and isinstance(d[0], FUNC + (ast.ClassDef,))}
            alike = sorted(((difflib.SequenceMatcher(None, ast.unparse(gone[n]), ast.unparse(fresh[m])).ratio(), n, m) for n in gone for m in fresh
                            if type(gone[n]) is type(fresh[m]) and n not in left and n not in after), reverse=True) if not is_test(p) and len(gone) * len(fresh) < 400 else []
            for ratio, n, m in alike:                        # a function of the product: it is gone under its old name, so the new one is what the tests can ask
                if ratio > 0.5 and (p[:-3], n) not in self.pairs and (p[:-3], m) not in self.renamed:
                    self.pairs[p[:-3], n] = p[:-3], m
                    self.renamed |= {(p[:-3], n), (p[:-3], m)}
            for q, (was, now) in tops.items():
                for n in gone if q != p and is_test(p) == is_test(q) and q.rsplit("/", 1)[-1][:-3] not in self.not_plain else ():
                    back = [s for s in new.get(n, []) if isinstance(s, ast.ImportFrom) and not s.names[0].asname and self.home(p, s.module or "", s.level) == q[:-3]]
                    if n not in was and left[n] == len(back) < 2 and len(now.get(n, [])) == 1 and isinstance(now[n][0], FUNC + (ast.ClassDef,)) and (
                            not is_test(p) or self.same(old, now, n, bound(trees[p][0]), set())):       # a helper of the tests: unchanged
                        self.pairs[p[:-3], n] = q[:-3], n
        self.about = {*self.pairs, *self.pairs.values()}

    @staticmethod
    def top(tree):
        """{name: the top-level statements that bind it}"""
        out = {}
        for s in tree.body:
            for n in bound(s) if not isinstance(s, FUNC + (ast.ClassDef,)) else [s.name]:
                out.setdefault(n, []).append(s)
        return out

    def same(self, a, b, name, times, seen):
        """does a name mean the same in the file it left and in the one it came to, with all that it uses? times = how often the old file binds each"""
        x, y = a.get(name, []), b.get(name, [])
        if name in seen or not x and not y:
            return name in seen or hasattr(builtins, name)
        seen.add(name)                                       # one that differs ends it all, so each is looked at once
        if len(x) != 1 or len(y) != 1:
            return False
        if dump(x[0]) != dump(y[0]) or getattr(x[0], "level", 0) or any(isinstance(n, (ast.Global, ast.AugAssign)) for n in ast.walk(x[0])):
            return False
        if isinstance(x[0], ast.Assign):                     # two copies of a counter or a list are not the same one
            return times[name] == 1 and all(isinstance(n, (ast.Name, ast.Constant, ast.Tuple, ast.expr_context)) for n in ast.walk(x[0].value))
        return isinstance(x[0], (ast.Import, ast.ImportFrom)) or times[name] == 1 and all(self.same(a, b, n, times, seen) for n in reads(x[0]))

    def home(self, path, module, level=0):
        """the one file of the repo a dotted name means"""
        if level:
            f = "/".join([*path.split("/")[:-level], *module.split(".")] if module else path.split("/")[:-level])
            return f if f in self.files else ""
        if module.split(".")[0] in NO_SHADOW:
            return ""
        got = [f for f in self.files if ("/" + f).endswith("/" + module.replace(".", "/"))]
        return got[0] if len(got) == 1 else ""

    def label(self, ref):
        path, name = self.pairs.get(ref, ref)
        return AT + re.sub(r"[\W_]", lambda m: "_%x_" % ord(m[0]), path) + "__" + name

    def one_spelling(self, path, tree):
        """every use of such a function under one name, the same before and after"""
        me, names, mods, times, tree.took = path[:-3], {}, {}, bound(tree), set()
        for m, n in self.about:
            if m == me and times[n] == 1:
                names[n] = m, n
        for n in ast.walk(tree):
            if isinstance(n, (ast.Import, ast.ImportFrom)) and times[n.names[0].asname or n.names[0].name] == 1:
                a, level = n.names[0], getattr(n, "level", 0)
                inside = isinstance(n, ast.ImportFrom)
                file = self.home(path, (n.module or "") if inside else a.name, level)
                if inside and (file, a.name) in self.about:
                    if not a.asname:
                        names[a.name] = file, a.name
                elif inside:
                    mods[a.name if not a.asname else a.asname] = self.home(path, ".".join(x for x in (n.module, a.name) if x), level)
                elif a.asname or "." not in a.name:
                    mods[a.asname or a.name] = file
        follow = self

        class One(ast.NodeTransformer):
            def visit_Name(self, node):
                return ast.copy_location(ast.Name(follow.label(names[node.id]), node.ctx), node) if node.id in names else node

            def visit_Attribute(self, node):
                ref = mods.get(getattr(node.value, "id", "")), node.attr
                return ast.copy_location(ast.Name(follow.label(ref), node.ctx), node) if ref in follow.about else self.generic_visit(node)

            def visit_ImportFrom(self, node):
                ref = names.get(node.names[0].asname or node.names[0].name)
                return ast.copy_location(ast.ImportFrom(AT, [ast.alias(follow.label(ref))], 0), node) if ref else node

            def visit_Call(self, node):                      # patch("shop.till.send") · patch.object(till, "send")
                text = getattr(node.args[0], "value", None) if node.args and last_name(node.func) in ("patch", "setattr") else None
                module, _, name = text.rpartition(".") if isinstance(text, str) else ("", "", "")
                if module and (follow.home(path, module), name) in follow.renamed:
                    node.args[0] = ast.copy_location(ast.Constant(follow.label((follow.home(path, module), name))), node)
                ref = [mods.get(getattr(node.args[0], "id", "")), getattr(node.args[1], "value", None)] if len(node.args) > 1 else [None, None]
                if isinstance(ref[1], str) and tuple(ref) in follow.renamed:
                    node.args[1] = ast.copy_location(ast.Constant(follow.label(tuple(ref))), node)
                return self.generic_visit(node)

            def visit_FunctionDef(self, node):               # a helper of the tests that has its own file now
                ref = me, node.name
                if ref in follow.pairs and ref not in follow.renamed and node in tree.body:
                    tree.took |= ids(node)
                    return ast.copy_location(ast.ImportFrom(AT, [ast.alias(follow.label(ref))], 0), node)
                return self.generic_visit(node)

            visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef
        return One().visit(tree)


def judge(path, old, new, is_test, new_files=(), tracked=(), own_process=False, follow=None):
    """"" or the reason why this change of one file may weaken the tests. old / new = its text, None = not there.
    follow = a Follow over the whole change, None = tests may not follow a renamed function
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
            return "" if own_process and ast.parse(new) or is_test and plain_file(new, True) else production("", new)
        except (SyntaxError, ValueError):
            return "a new file does not parse"
    if is_test:
        return "a test file was deleted or renamed" if new is None else test_file(old, new, new_files, tracked, path, follow) if python else \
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
        return test_file(old, new, new_files, tracked, path, follow)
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
    return test_scopes(old, new, new_files, tracked, path, follow) or production(old, new)
