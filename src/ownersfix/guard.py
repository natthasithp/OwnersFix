"""Judges one change: may this fix go in without a person?"""
import ast
import dataclasses
import io
import re
import tokenize

from . import addonly, weigh, written
from .config import NAME, Config, ConfigError, fold
from .gitread import Repo
from .protect import area_of, path_area
from .smells import gained

PASS, REFUSED, UNSURE, ASK = "pass", "refused", "cannot judge", "ask a person"
CODES = {PASS: 0, REFUSED: 1, UNSURE: 2, ASK: 3}
SKIP = re.compile(r"skip|xfail|deselect|-k[ =]+['\"]?not|collect_ignore|\bnottest\b", re.I)
CHECKS = ("append", "record", "check", "ok", "expect", "extend")
QUIET = re.compile(r"#\s*(noqa|nosec|nosemgrep|type:\s*ignore|pyright:\s*(ignore|basic)|pylint:\s*disable|ruff:\s*noqa|flake8[:=]\s*noqa|mypy:\s*\S|"
                   r"pragma:\s*no\s*(cover|branch|mutate)|fmt:\s*off|isort:\s*skip)", re.I)
BIDI = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]")
DATA = (".json", ".csv", ".tsv", ".txt", ".xml", ".yaml", ".yml", ".html", ".sql", ".md", ".snap")
PYTHON = (".py", ".pyw", ".pyi")


@dataclasses.dataclass(frozen=True)
class Finding:
    kind: str            # REFUSED, ASK or UNSURE
    path: str
    reason: str


@dataclasses.dataclass(frozen=True)
class Verdict:
    findings: tuple = ()
    files: tuple = ()
    base: str = ""
    head: str = ""
    judged: bool = False     # set only at the very end of a complete judgement

    @property
    def status(self):
        kinds = {f.kind for f in self.findings}
        if not self.judged or UNSURE in kinds:
            return REFUSED if REFUSED in kinds else UNSURE
        return REFUSED if REFUSED in kinds else ASK if kinds else PASS

    @property
    def ok(self):
        return self.status == PASS

    @property
    def exit_code(self):
        return CODES[self.status]

    def as_dict(self):
        return {"status": self.status, "ok": self.ok, "base": self.base, "head": self.head, "files": list(self.files),
                "findings": [dataclasses.asdict(f) for f in self.findings]}


def count_checks(tree):
    """a second, dumber look at the checks of a file: how many test functions, asserts, recorded checks, early ways out"""
    m = {"test functions": 0, "asserts": 0, "recorded checks": 0, "returns": 0, "skips": 0}
    m["asserts"] = sum(isinstance(n, ast.Assert) for n in ast.walk(tree))      # all of them: an assert in normal code is a check too
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and (n.name.startswith("test_") or "selftest" in n.name):
            m["test functions"] += 1
            for s in ast.walk(n):
                if isinstance(s, ast.Return):
                    m["returns"] += 1
                elif isinstance(s, ast.Call) and (addonly.last_name(s.func) in CHECKS or addonly.last_name(s.func).startswith("assert")):
                    m["recorded checks"] += 1
                name = getattr(s, "id", None) or getattr(s, "attr", None)
                if isinstance(name, str) and SKIP.search(name):
                    m["skips"] += 1
    return m


def holds_tests(tree):
    """tests in a file whose name does not say so: a unittest class, or pytest imported"""
    for n in ast.walk(tree):
        if isinstance(n, ast.ClassDef) and any(addonly.last_name(b).endswith("TestCase") for b in n.bases):
            return True
        if isinstance(n, ast.Import) and any(a.name == "pytest" for a in n.names) or isinstance(n, ast.ImportFrom) and n.module == "pytest":
            return True
    return False


def doctests(tree):
    """[(example, expected)] of every docstring, in order"""
    import doctest
    out = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = ast.get_docstring(n) or ""
            if ">>>" in doc:
                try:
                    out += [(e.source, e.want, tuple(sorted(e.options.items()))) for e in doctest.DocTestParser().get_examples(doc)]
                except ValueError:                           # no example Python can read: then its text has to stay as it is
                    out += [(line, "", ()) for line in doc.split("\n") if ">>>" in line]
    return out


def quiet_marks(data):
    """how many comments switch a checker off"""
    return sum(1 for t in tokenize.tokenize(io.BytesIO(data).readline) if t.type == tokenize.COMMENT and QUIET.search(t.string))


def proves_nothing(tree):
    """names of the test functions that check fixed values only: `assert True`, `assert 1 == 1`"""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
            checks = [s.test for s in ast.walk(n) if isinstance(s, ast.Assert)]
            checks += [ast.Tuple(s.args, ast.Load()) for s in ast.walk(n) if isinstance(s, ast.Call) and addonly.last_name(s.func).startswith("assert")]
            if checks and not any(isinstance(x, (ast.Name, ast.Call, ast.Await)) for c in checks for x in ast.walk(c)):
                out.add(n.name)
    return out


def fewer(old, new):
    for k in ("test functions", "asserts", "recorded checks"):
        if new[k] < old[k]:
            return "fewer %s than before (%d, was %d)" % (k, new[k], old[k])
    for k in ("returns", "skips"):
        if new[k] > old[k]:
            return "the tests gained %s (%d, was %d): an early way out" % (k, new[k], old[k])
    return ""


class Judge:
    def __init__(self, repo, base, head, config):
        self.repo, self.base, self.head, self.config = repo, base, head, config
        self.found, self._elsewhere = [], None
        self.held, self.holds, self.known, self.now = [], [], set(), set()       # numbers and constants of the changed code, before and after
        self.tracked = repo.files(base)
        self.changes = repo.changes(base, head)
        self.packages = {p.rpartition("/")[0] for p in self.tracked + [c[0] for c in self.changes] if p.endswith("/__init__.py")}
        self.new_files = {c[0].rsplit("/", 1)[-1].split(".")[0] for c in self.changes if c[5] == "A" and c[0].endswith(PYTHON)}

    def add(self, kind, path, reason):
        self.found.append(Finding(kind, path, reason))

    def run(self):
        if not self.changes:
            self.add(REFUSED, "", "nothing changed, so there is no fix to judge")
        if len(self.changes) > self.config.max_files:
            self.add(ASK, "", "%d files changed, more than max_files = %d" % (len(self.changes), self.config.max_files))
        lines = self.repo.lines(self.base, self.head)
        if lines > self.config.max_lines:
            self.add(ASK, "", "%d lines changed, more than max_lines = %d" % (lines, self.config.max_lines))
        for path, old_mode, new_mode, old, new, kind in self.changes:
            try:
                self.file(path, old_mode, new_mode, old, new, kind)
            except Exception as e:                          # noqa: BLE001 - a file that cannot be judged is not a pass
                self.add(UNSURE, path, "%s: %s" % (type(e).__name__, str(e)[:160]))
        try:
            self.written()
        except Exception as e:                              # noqa: BLE001
            self.add(UNSURE, "", "%s: %s" % (type(e).__name__, str(e)[:160]))
        return Verdict(tuple(self.found), tuple(c[0] for c in self.changes), self.base, self.head, True)

    def written(self):
        """the whole change against the requirement and the tests as they were BEFORE it: a requirement rewritten along with the code does not help"""
        def text(path):
            return self.repo.blob("%s:%s" % (self.base, path)).decode("utf-8", "replace")
        new = self.now - self.known
        if len(new) < 2 and sorted(n for n, _ in self.held) == sorted(n for n, _ in self.holds):
            return
        said = {path: written.stated(text(path)) for path in self.tracked if self.config.is_requirement(path)}
        for path, lines in said.items():
            hit = written.against(self.held, self.holds, lines)
            if hit:
                self.add(ASK, path, "the code no longer holds a number that line %d states: %s" % (hit[0], hit[1][:100]))
        if len(new) > 1:
            trees = []
            for path in self.tracked:
                if self.config.is_test(path) and path.casefold().endswith(PYTHON):
                    try:
                        trees.append((path, ast.parse(text(path))))
                    except (SyntaxError, ValueError):       # sample files of a test; nothing to compare with
                        continue
            hit = written.answers(new, trees, [line for lines in said.values() for line in lines])
            if hit:
                self.add(ASK, hit[0], "two new values in the code stand together in %s: %s (is its answer written into the code?)" % (hit[1], ", ".join(hit[2])[:80]))

    def file(self, path, old_mode, new_mode, old_sha, new_sha, kind):
        c = self.config
        if kind not in "AMD" or not {old_mode, new_mode} <= {"000000", "100644", "100755"}:
            return self.add(REFUSED, path, "a link, a submodule or a change of the file's type")
        if BIDI.search(path) or any(ord(ch) < 32 for ch in path):
            return self.add(REFUSED, path, "invisible or control characters in the file's name")
        old = None if kind == "A" else self.repo.blob(old_sha)
        new = None if kind == "D" else self.repo.blob(new_sha)
        if kind == "A":
            twin = next((t for t in self.tracked if fold(t) == fold(path)), "")
            if twin:
                self.add(REFUSED, path, "it differs from %s only in how the name is written" % twin)
        if c.is_always(path):
            self.add(ASK, path, "protected: settings of the tests, the build, the guard or the AI")
        elif c.is_protected(path):
            self.add(ASK, path, "protected path")
        if kind == "M" and old_mode != new_mode:
            self.add(ASK, path, "the file's permissions changed")
        is_test, python = c.is_test(path), path.casefold().endswith(PYTHON)
        if new is not None and (python or not is_test):
            seen = BIDI.findall((old or b"").decode("utf-8", "replace"))
            if len(BIDI.findall(new.decode("utf-8", "replace"))) > len(seen):
                self.add(REFUSED, path, "new invisible or direction-changing characters: a person would read something else than Python does")
        if not python:
            return self.other(path, old, new, is_test)
        self.python(path, old, new, is_test)

    def other(self, path, old, new, is_test):
        """a file that is not Python"""
        if is_test:
            if old is not None:
                self.add(REFUSED, path, "test file deleted" if new is None else "an existing test file that is not Python changed: "
                         "whether it became weaker cannot be told")
            elif not path.casefold().endswith(DATA):
                self.add(ASK, path, "a new test file that is not Python")
        elif not (self.config.is_doc(path) or self.config.is_free(path)):
            self.add(ASK, path, "not Python: what it does cannot be judged")
        elif old is not None and new is not None and self.config.is_requirement(path):
            line = written.rewritten(old.decode("utf-8", "replace"), new.decode("utf-8", "replace"))
            if line:
                self.add(ASK, path, "a number in the requirement was changed: %s" % line[:100])

    def runs(self, path):
        """does pytest collect a file of this name?"""
        name = path.rsplit("/", 1)[-1]
        return self.config.is_test(path) and name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py") or name in ("test.py", "tests.py"))

    def elsewhere(self):
        """tests this change adds in other files (a test may have moved there), and the functions the program lost"""
        if self._elsewhere is None:
            tests, gone, kept = [], set(), set()
            for path, _, _, old, new, kind in self.changes:
                if not path.casefold().endswith(PYTHON):
                    continue
                try:
                    a = ast.parse(self.repo.blob(old)) if kind != "A" else ast.Module([], [])
                    b = ast.parse(self.repo.blob(new)) if kind != "D" else ast.Module([], [])
                except (SyntaxError, ValueError):
                    continue
                defs = [{n.name: n for n in ast.walk(t) if isinstance(n, addonly.FUNC + (ast.ClassDef,))} for t in (a, b)]
                if self.runs(path):
                    tests += [(path, n) for (where, k), n in weigh.pieces(weigh.plain(b))[0].items()
                              if k not in defs[0] and weigh.test_name(n) and weigh.collected(where, b)]
                elif not self.config.is_test(path):
                    gone |= set(defs[0]) - set(defs[1])
                    kept |= set(defs[1])
            self._elsewhere = tests, gone - kept
        return self._elsewhere

    def weigh(self, path, old, new):
        tests, gone = self.elsewhere()
        for kind, why in weigh.test_file(old, new, weigh.Context([n for p, n in tests if p != path], gone)):
            self.add(kind, path, why)

    def imported(self, path):
        """a new top-level module with the name of one the repository already imports from elsewhere"""
        folder, _, name = path.rpartition("/")
        if name.startswith("__init__."):
            folder, _, name = folder.rpartition("/")
        name = name.split(".")[0]
        if name.isidentifier() and folder not in self.packages and self.repo.imports(self.base, name):
            return "a file named like a module that is imported already (%s)" % name
        return ""

    def python(self, path, old, new, is_test):
        c = self.config
        try:
            tree_new = ast.parse(new) if new is not None else ast.Module(body=[], type_ignores=[])
        except (SyntaxError, ValueError) as e:
            return self.add(REFUSED, path, "it does not parse (%s)" % type(e).__name__)
        try:
            tree_old = ast.parse(old) if old is not None else ast.Module(body=[], type_ignores=[])
        except (SyntaxError, ValueError):                    # the fix may be exactly this, but nothing can be compared
            return self.add(REFUSED if is_test else ASK, path, "the old version does not parse, so nothing can be compared")
        is_test = is_test or old is not None and holds_tests(tree_old)
        src_old, src_new = ast.unparse(tree_old), ast.unparse(tree_new)      # comments and encodings are out of the way from here
        before, after = count_checks(tree_old), count_checks(tree_new)

        if new is None:
            if is_test and not c.strict_tests and self.runs(path) and not doctests(tree_old):
                self.weigh(path, old, "")
            elif is_test or before["test functions"] or doctests(tree_old):
                self.add(REFUSED, path, "a file with tests was deleted or renamed")
        elif old is None:
            why = addonly.shadow(path, self.tracked, () if c.strict_tests else self.packages) or self.imported(path) or addonly.production("", src_new, is_test) or (addonly.new_test(new) if is_test else "")
            if why:
                self.add(REFUSED, path, why)
        elif is_test:
            why = addonly.test_file(src_old, src_new, self.new_files, c.strict_tests) or fewer(before, {**after, "returns": before["returns"]})
            if why and c.strict_tests:
                self.add(REFUSED, path, why)
            elif why:                                        # not only added to: is it weaker, only different, or as strong?
                self.weigh(path, old, new)
        else:
            why = addonly.test_scopes(src_old, src_new, self.new_files, c.strict_tests) or fewer(before, after) or addonly.production(src_old, src_new)
            if why:
                self.add(REFUSED, path, why)
        if new is not None and old is not None:
            left = doctests(tree_new)
            for ex in doctests(tree_old):
                if ex not in left:
                    self.add(REFUSED, path, "an example in a docstring (doctest) was changed or removed: %s" % ex[0].strip()[:60])
                    break
                left.remove(ex)
        if new is not None and c.suppressions and not (is_test and self.runs(path)):
            a, b = quiet_marks(old) if old else 0, quiet_marks(new)
            if b > a:
                self.add(ASK, path, "a comment that switches a checker off was added (noqa, type: ignore, no cover, ...)")

        if is_test and new is not None and proves_nothing(tree_new) - proves_nothing(tree_old):
            self.add(ASK, path, "a new test that proves nothing: it checks fixed values only")
        name = path.rsplit("/", 1)[-1]
        if is_test and (name.startswith("test_") or name.endswith("_test.py")):
            return None                                      # a test acts on nothing live; a helper beside it is judged as code
        if c.is_free(path):
            return None
        if ast.dump(tree_old) == ast.dump(tree_new) and old is not None and new is not None:
            return None                                      # comments and layout only
        self.held += written.values(tree_old)
        self.holds += written.values(tree_new)
        self.known |= written.constants(tree_old)
        self.now |= written.constants(tree_new)
        why = gained(tree_old, tree_new)
        if why:
            self.add(ASK, path, why)
        hit = path_area(path, c)
        if hit:
            return self.add(ASK, path, "%s: the file's name says so (%s)" % hit)
        hit = area_of(tree_old, tree_new, c)
        if hit:
            self.add(ASK, path, "%s: %s" % hit)
        return None


def check(repo=".", base="origin/main", head="HEAD", config=None):
    """Judge everything that `head` changed since it left `base`. Never raises: what cannot be judged is not a pass.

    config: a Config, or None = ownersfix.toml of the BASE commit, so a change cannot bring its own rules."""
    try:
        r = Repo(repo)
        b, h = r.commit(base), r.commit(head)
        point = r.merge_base(b, h)
        if config is None:
            raw = r.show(b, NAME)
            config = Config.load(raw) if raw is not None else Config()
        elif not isinstance(config, Config):
            raise ConfigError("config must be a Config")
        if head == "HEAD":
            left = r.dirty()
            if left:
                return Verdict((Finding(REFUSED, left[0], "not committed, so not judged (%d file(s)): commit or remove" % len(left)),),
                               (), point, h, True)
        return Judge(r, point, h, config).run()
    except Exception as e:                                  # noqa: BLE001 - any doubt or crash is a refusal
        return Verdict((Finding(UNSURE, "", "%s: %s" % (type(e).__name__, str(e)[:200])),))
