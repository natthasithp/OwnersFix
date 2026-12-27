"""What does the changed code do? Finds the area (money, sending, deletion, ...) a change of a Python file touches.

Only the pieces that really changed are looked at: a function, a method, a statement. Looked at is every name in it, the real
name behind an import alias, the texts in it, the class and the file it is in; then, in the same file, the functions that use
the changed one and the ones it uses. The old version counts as much as the new one: taking a check out of `pay()` is a
change of `pay()`.
"""
import ast
import collections
import copy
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


HARMLESS = {"importlib.metadata", "importlib.resources", "importlib.abc", "importlib.machinery", "shutil.which", "shutil.get_terminal_size"}


def called(tree):
    """names that are called, whatever they stand for: f in f(x), and the last word of a.b.f(x)"""
    return {getattr(n.func, "id", getattr(n.func, "attr", "")) for n in ast.walk(tree) if isinstance(n, ast.Call)}


def special(node, real, calls=frozenset(), parents=None):
    """(area, what) of a piece of code that a word alone cannot tell"""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in RUNS:
            return "running code", node.func.id
        if node.func.id in BY_NAME and len(node.args) > 1 and not isinstance(node.args[1], ast.Constant) and runs_it(node, calls, parents or {}):
            return "running code", node.func.id + " of a computed name"
    if isinstance(node, ast.keyword) and node.arg == "shell" and not (isinstance(node.value, ast.Constant) and not node.value.value):
        return "running code", "shell"
    if isinstance(node, ast.keyword) and node.arg == "verify" and isinstance(node.value, ast.Constant) and not node.value.value:
        return "access", "verify=False"
    if isinstance(node, ast.Attribute) and node.attr in ("system", "fork", "forkpty") and isinstance(node.value, ast.Name) and "os" in real.get(node.value.id, {node.value.id}):
        return "running code", "os." + node.attr
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "truncate" and all(
            isinstance(a, ast.Constant) and a.value == 0 for a in node.args) and not node.keywords:
        return "deletion", "truncate"
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if any((r, node.attr) in DELETES for r in real.get(node.value.id, {node.value.id})):
            return "deletion", "os." + node.attr
    if isinstance(node, ast.Name) and any(tuple(r.split(".")) in DELETES for r in real.get(node.id, ())):
        return "deletion", node.id
    return None


HANDS_ON = {"submit", "partial", "Thread", "Process", "Timer", "call_soon", "call_later", "apply", "apply_async", "map", "create_task", "run_in_executor", "register"}


def fixed(node):
    """a text, a number, or a list of them"""
    return isinstance(node, ast.Constant) or isinstance(node, (ast.Tuple, ast.List, ast.Set)) and all(fixed(e) for e in node.elts)


def decides(tree):
    """names something is decided by: compared, asked for true or false, written to a field, put before a function as a decorator.
    `if request.token != KEY` looks at the token itself, `if token.kind == "name"` only at a part of it."""
    out = set()

    def last(n):
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            last(n.operand)
        elif isinstance(n, ast.BoolOp):
            for v in n.values:
                last(v)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args and isinstance(n.args[0], ast.Constant):
            out.add(str(n.args[0].value))
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare) and not any(isinstance(c, ast.Constant) and c.value is None for c in n.comparators):
            for side in [n.left] + n.comparators:
                last(side)
                if isinstance(side, ast.Name) and not all(fixed(c) for c in [n.left] + n.comparators if c is not side):
                    out.add(side.id)                         # token in KNOWN; a parser asks for token == "("
        elif isinstance(n, (ast.If, ast.IfExp, ast.While, ast.Assert)):
            last(n.test)
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            out.add(n.attr)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("clear", "remove", "discard", "pop", "revoke"):
            last(n.func.value)
        for d in getattr(n, "decorator_list", []):
            d = d.func if isinstance(d, ast.Call) else d
            out.add(getattr(d, "id", getattr(d, "attr", "")))
    return out


def related(tree):
    """{class: every class of the file it inherits from, or that inherits from it}"""
    near = {n.name: {getattr(b, "id", "") for b in n.bases} for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    out = {}
    for name in near:
        seen, todo = set(), [name]
        while todo:
            at = todo.pop()
            if at not in seen and at in near:
                seen.add(at)
                todo += near[at]
        out.setdefault(name, set()).update(seen)
        for up in seen:
            out.setdefault(up, set()).add(name)
    return out


def runs_it(node, calls, parents):
    """is what getattr(x, computed) gives back called here? Reading a field by its name runs nothing."""
    up = parents.get(id(node))
    if isinstance(up, ast.Call):
        return up.func is node or getattr(up.func, "id", getattr(up.func, "attr", "")) in HANDS_ON
    if isinstance(up, (ast.Assign, ast.NamedExpr, ast.AnnAssign)):
        targets = up.targets if isinstance(up, ast.Assign) else [up.target]
        return any(isinstance(t, ast.Name) and t.id in calls for t in targets)
    return False


DECIDES = {"token", "tokens", "auth", "private", "verify", "signature"}


class Unit:
    """the smallest named piece of a file: a function, a method, or one statement"""

    def __init__(self, node, owner=""):
        self.node, self.owner = node, owner
        self.key = owner + ast.dump(node)
        if isinstance(node, FUNC + (ast.ClassDef,)):
            self.binds = {node.name}
        else:
            inner = {id(x) for g in ast.walk(node) if isinstance(g, ast.comprehension) for x in ast.walk(g.target)}
            self.binds = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and id(n) not in inner}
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
        self.related = related(tree)
        self.owners = {u.owner for u in self.units}
        self._direct, self._uses, self._users, self._binders = {}, {}, None, {}
        for u in self.units:
            for b in u.binds:
                self._binders.setdefault(u.owner + b, []).append(u)

    def direct(self, unit, twin=None):
        """(area, what gave it away) of this changed piece alone, or None. twin = the same function in the other version"""
        return self._judge(unit, "all", twin)

    def reached(self, unit, down):
        """the same for a piece that did not change itself, but uses the changed one or is used by it"""
        if (id(unit), down) not in self._direct:
            self._direct[id(unit), down] = self._judge(unit, "down" if down else "up")
        return self._direct[id(unit), down]

    def _judge(self, unit, how, twin=None):
        """how: all = every name of what changed, and what the rest of the function is called and calls; down = what it is called and
        calls; up = the same, but who may do what is told by the function's own name only: most code is handed an `auth` or a `token`"""
        c, node = self.config, unit.node
        func = isinstance(node, FUNC)
        parents = {id(k): n for n in ast.walk(node) for k in ast.iter_child_nodes(n)}
        calls = called(node)
        own = [p for p in unit.owner.split(".") if p] + ([node.name] if func or isinstance(node, ast.ClassDef) else sorted(unit.binds))
        same = {ast.dump(n) for n in ast.walk(twin.node) if isinstance(n, (ast.stmt, ast.expr))} if twin is not None else set()
        told, modules, texts, strong = [], set(), [], []
        fresh = set()                                        # what is new or different here
        if how == "all":
            stack = [node]
            while stack:
                n = stack.pop()
                if isinstance(n, ast.stmt) and n is not node and ast.dump(n) in same:
                    continue
                fresh.add(id(n))
                stack += ast.iter_child_nodes(n)
        words = list(own)
        for n in ast.walk(node):
            hit = special(n, self.alias, calls, parents)
            if hit and hit[0] in c.words:
                told.append(hit)
            is_call = isinstance(parents.get(id(n)), ast.Call) and parents[id(n)].func is n
            for k in ("id", "attr", "name", "arg", "asname", "module"):
                v = getattr(n, k, None)
                if not isinstance(v, str):
                    continue
                real = self.alias.get(v, set()) if k == "id" else {v} if isinstance(n, (ast.alias, ast.ImportFrom)) else set()
                if isinstance(n, ast.alias) and isinstance(parents.get(id(n)), ast.ImportFrom):
                    real = {"%s.%s" % (parents[id(n)].module or "", v)}
                up = parents.get(id(n))
                full = {x + "." + up.attr if isinstance(up, ast.Attribute) else x for x in real}
                modules |= {x.split(".")[0] for x in full if not any(x == h or x.startswith(h + ".") for h in HARMLESS)}
                parts = [p for x in full - HARMLESS for p in x.split(".")]
                if is_call or isinstance(n, (ast.alias, ast.ImportFrom)):
                    strong += [v] + parts
                elif id(n) in fresh:
                    words += [v] + parts
                elif k == "id" and real:
                    words += [] if how == "up" else parts
            t = fold_text(n)
            if t:
                texts.append(t)
                up = parents.get(id(n))
                if t.isidentifier() and isinstance(up, ast.Call) and (getattr(up.func, "id", "") in BY_NAME or id(n) in fresh):
                    strong.append(t)                         # getattr(mod, "charge"), last("invoice")
        meant = decides(node) if how != "down" else set()
        around = {w for v in words + strong for w in split(v)}
        for area in c.words.keys() | c.text.keys():
            if any(t[0] == area for t in told):
                return next(t for t in told if t[0] == area)
            names = own + sorted(meant) if how == "up" and area == "access" else words + strong
            for v in names:
                if how == "up" and v not in own and v not in meant and any(w in c.weak for w in split(v)):
                    continue                                 # a doubtful word says something only about the code it stands in
                hit = self.word(area, v, around, v in strong or v in own, v in meant, v in own)
                if hit:
                    return area, hit
            hit = c.modules.get(area, set()) & modules
            if hit:
                return area, sorted(hit)[0]
            for t in texts:
                for p in c.text.get(area, []):
                    m = p.search(t)
                    if m:
                        return area, " ".join(m.group(0).split())[:40]
        return None

    def word(self, area, name, around, is_call, meant=False, own=False):
        """the word of this area that the name holds, if it means what the area is about"""
        c, here = self.config, split(name)
        for w in sorted(c.words.get(area, set()) & here):
            company = c.weak.get(w)
            if company is None:
                return w
            if meant and w in DECIDES or own and w == "auth":
                return w
            others = c.words[area] - {w, w + "s", w.rstrip("s")}
            if here & (company | others) or "()" in company and is_call and name.casefold() == w or any(o in around for o in others if o not in c.weak):
                return w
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
                own = unit.owner if n.value.id in ("self", "cls") else n.value.id + "."
                out |= {own + n.attr} | {k + "." + n.attr for k in self.related.get(own[:-1], ())}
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
            for name in sorted(self.uses(at) if down else {at.owner + b for b in at.binds}):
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


def silent(tree):
    """the code without its docstrings: they do nothing, and their examples are looked at elsewhere"""
    tree = copy.deepcopy(tree)
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef) + FUNC) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            n.body = n.body[1:] or [ast.copy_location(ast.Pass(), n.body[0])]
    return tree


def area_of(old, new, config):
    """(area, reason) of a change of a Python file, or None. old and new are the parsed trees (an empty module for none)."""
    a, b = File(silent(old), config), File(silent(new), config)
    pieces = changed(a, b)
    twins = {}
    for f, u in pieces:
        if isinstance(u.node, FUNC):
            twins.setdefault(u.label, {}).setdefault(f is a, u)
    for f, u in pieces:
        hit = f.direct(u, twins.get(u.label, {}).get(f is not a) if isinstance(u.node, FUNC) else None)
        if hit:
            return hit[0], "%s: %s" % (u.label, hit[1])
    if config.follow:
        for f, u in pieces:
            for down in (False, True):
                for other, way in f.near(u, down):
                    hit = f.reached(other, down)
                    if hit:
                        return hit[0], "%s %s %s: %s" % (u.label, "uses" if down else "is used by", " > ".join(way), hit[1])
    return None


def path_area(path, config):
    """the area the file's own name or folder names"""
    names = set()
    for part in path.split("/"):
        for w in part.split("."):
            names |= split(w)
    for area, words in config.words.items():
        hit = sorted(w for w in words & names if w not in config.weak or names & (config.weak[w] | words - {w, w + "s", w.rstrip("s")}))
        if hit:
            return area, hit[0]
    return None
