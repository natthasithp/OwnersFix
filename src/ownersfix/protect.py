"""What does the changed code do? Finds the area (money, sending, deletion, ...) a change of a Python file touches.

Only the pieces that really changed are looked at: a function, a method, a statement. Looked at is every name in it, the real
name behind an import alias, the texts in it, the class and the file it is in; then, in the same file, the functions that use
the changed one and the ones it uses. The old version counts as much as the new one: taking a check out of `pay()` is a
change of `pay()`.
"""
import ast
import collections
import difflib
import re

FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+|[^\W\d_a-zA-Z]+")


def split(name):
    """chargeCard, charge_card and CHARGE_CARD all hold the words charge and card; a plural counts as its singular"""
    out = {name.casefold()}
    for w in _CAMEL.findall(name):
        out.add(w.casefold())
    return out | {w[:-1] for w in out if len(w) > 3 and w.endswith("s")}


def fold_text(node):
    """the text a constant expression makes: "sm" + "tp" is smtp"""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else node.value.decode("latin-1") if isinstance(node.value, bytes) else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = fold_text(node.left), fold_text(node.right)
        return a + b if a is not None and b is not None else None
    if isinstance(node, ast.JoinedStr):
        return "".join(fold_text(v) or " " for v in node.values)
    return None


RUNS = {"eval", "exec", "compile", "__import__"}              # as plain names only: re.compile and cursor.exec are others
BY_NAME = {"getattr", "setattr", "delattr"}                   # ... and these when the name they reach for is not written there
DELETES = {("os", "remove"), ("os", "removedirs"), ("os", "rmdir")}


def special(node, real):
    """(area, what) of a piece of code that a word alone cannot tell"""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in RUNS:
            return "running code", node.func.id
        if node.func.id in BY_NAME and len(node.args) > 1 and not isinstance(node.args[1], ast.Constant):
            return "running code", node.func.id + " of a computed name"
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if any((r, node.attr) in DELETES for r in real.get(node.value.id, {node.value.id})):
            return "deletion", "os." + node.attr
    if isinstance(node, ast.Name) and any(tuple(r.split(".")) in DELETES for r in real.get(node.id, ())):
        return "deletion", node.id
    return None


class Unit:
    """the smallest named piece of a file: a function, a method, or one statement"""

    def __init__(self, node, owner=""):
        self.node, self.owner = node, owner
        self.key = owner + ast.dump(node)
        if isinstance(node, FUNC + (ast.ClassDef,)):
            self.binds = {node.name}
        else:
            self.binds = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        self.label = owner + node.name if isinstance(node, FUNC + (ast.ClassDef,)) else ", ".join(sorted(self.binds)) or \
            "line %d" % getattr(node, "lineno", 0)


def units(tree):
    out = []

    def walk(body, owner):
        for n in body:
            if isinstance(n, ast.ClassDef):
                head = ast.ClassDef(name=n.name, bases=n.bases, keywords=n.keywords, body=[], decorator_list=n.decorator_list)
                if hasattr(n, "type_params"):
                    head.type_params = n.type_params
                out.append(Unit(ast.copy_location(head, n), owner))
                walk(n.body, owner + n.name + ".")
            else:
                out.append(Unit(n, owner))
    walk(tree.body, "")
    return out


def aliases(tree):
    """{name used here: the real dotted name it was imported from}"""
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out.setdefault(a.asname or a.name.split(".")[0], set()).add(a.name if a.asname else a.name.split(".")[0])
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                out.setdefault(a.asname or a.name, set()).add("%s.%s" % (n.module or "", a.name))
    return out


class File:
    """one version of a Python file"""

    def __init__(self, tree, config):
        self.units = units(tree)
        self.config = config
        self.alias = aliases(tree)
        self.owners = {u.owner for u in self.units}
        self._direct, self._uses, self._users, self._binders = {}, {}, None, {}
        for u in self.units:
            for b in u.binds:
                self._binders.setdefault(b, []).append(u)

    def direct(self, unit):
        """(area, what gave it away) of this piece alone, or None"""
        if id(unit) not in self._direct:
            self._direct[id(unit)] = self._judge(unit)
        return self._direct[id(unit)]

    def _judge(self, unit):
        names, modules, texts = set(), set(), []
        for part in unit.owner.split("."):
            names |= split(part) if part else set()
        for n in ast.walk(unit.node):
            told = special(n, self.alias)
            if told and told[0] in self.config.words:
                return told
            for k in ("id", "attr", "name", "arg", "asname", "module"):
                v = getattr(n, k, None)
                if isinstance(v, str):
                    for real in {v} | (self.alias.get(v, set()) if k == "id" else set()):
                        modules.add(real.split(".")[0])
                        for part in real.split("."):
                            names |= split(part)
            t = fold_text(n)
            if t:
                texts.append(t)
                if t.isidentifier():                       # getattr(mod, "charge")
                    names |= split(t)
        for area in self.config.words.keys() | self.config.text.keys():
            hit = self.config.words.get(area, set()) & names or self.config.modules.get(area, set()) & modules
            if hit:
                return area, sorted(hit)[0]
            for t in texts:
                for p in self.config.text.get(area, []):
                    m = p.search(t)
                    if m:
                        return area, " ".join(m.group(0).split())[:40]
        return None

    def uses(self, unit):
        """names of the same file this piece uses: plain names, and self.x / cls.x"""
        if id(unit) in self._uses:
            return self._uses[id(unit)]
        out = set()
        for n in ast.walk(unit.node):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                out.add(n.id)
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and \
                    (n.value.id in ("self", "cls") or n.value.id + "." in self.owners):
                out.add(n.attr)
        self._uses[id(unit)] = out
        return out

    def users(self, name):
        if self._users is None:
            self._users = {}
            for u in self.units:
                for n in self.uses(u):
                    self._users.setdefault(n, []).append(u)
        return self._users.get(name, [])

    def near(self, unit, down):
        """the pieces reached from `unit`: down = what it uses, else what uses it; each with the way there"""
        seen, queue = {id(unit)}, collections.deque([(unit, [])])
        while queue:
            at, way = queue.popleft()
            for name in sorted(self.uses(at) if down else at.binds):
                for u in self._binders.get(name, []) if down else self.users(name):
                    if id(u) not in seen:
                        seen.add(id(u))
                        queue.append((u, way + [u.label]))
                        yield u, way + [u.label]


def changed(old, new):
    """[(File, Unit)] of every piece that is new, gone, different or moved"""
    a, b = [u.key for u in old.units], [u.key for u in new.units]
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            out += [(old, u) for u in old.units[i1:i2]] + [(new, u) for u in new.units[j1:j2]]
    return out


def area_of(old, new, config):
    """(area, reason) of a change of a Python file, or None. old and new are the parsed trees (an empty module for none)."""
    pieces = changed(File(old, config), File(new, config))
    for f, u in pieces:
        hit = f.direct(u)
        if hit:
            return hit[0], "%s: %s" % (u.label, hit[1])
    if config.follow:
        for f, u in pieces:
            for down in (False, True):
                for other, way in f.near(u, down):
                    hit = f.direct(other)
                    if hit:
                        chain = [u.label] + way
                        return hit[0], "%s %s %s: %s" % (u.label, "uses" if down else "is used by",
                                                         " > ".join(chain[1:]), hit[1])
    return None


def path_area(path, config):
    """the area the file's own name or folder names"""
    names = set()
    for part in path.split("/"):
        for w in part.split("."):
            names |= split(w)
    for area, words in config.words.items():
        if words & names:
            return area, sorted(words & names)[0]
    return None
