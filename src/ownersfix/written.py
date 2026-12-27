"""Compares a change with what is written down: the numbers in the requirement, and the values in the tests that were there before.
A number may rightly change and a value may rightly appear, so a person looks; nothing here refuses."""
import ast
import re
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"(?<![\w.,/:-])\d+(?:[.,]\d+)*(?![\w/:-]|[.,]\d)\s*%?")
WORD = re.compile(r"[^\W\d_]+")
CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
PLAIN = set("return self none true false import from with that this then else when must should will each into have been default value".split())
EVERYDAY = (0, 1, 2)


def number(text):
    """one spelling per number: 15, 15.0, "15.00" and 15,00 are the same, 1,000 is a thousand; None when it is no number"""
    text = re.sub(r",(?=\d{3}(\D|$))", "", str(text).strip()).replace(",", ".")
    try:
        return Decimal(text).normalize() if text[:1].isdigit() or text[:1] == "-" else None
    except InvalidOperation:
        return None


def words(text):
    return {w for w in (x.casefold() for x in WORD.findall(CAMEL.sub(" ", text))) if len(w) > 3 and w not in PLAIN}


def stated(text):
    """[(line number, line, its numbers, its words)] of a requirement; 7% is also 0.07"""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        got = set()
        for m in NUMBER.findall(line):
            n = number(m.rstrip("% "))
            if n is not None:
                got |= {n, (n / 100).normalize()} if m.endswith("%") else {n}
        if got:
            out.append((i, line.strip(), got, words(line)))
    return out


def values(tree):
    """[(number, the words around it)]: the words of its statement and of the functions and classes it stands in"""
    out = []

    def walk(node, around):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            around = around | words(node.name + " " + ast.unparse(node.args))
        elif isinstance(node, ast.ClassDef):
            around = around | words(node.name)
        elif isinstance(node, ast.stmt) and not hasattr(node, "body"):
            around = around | words(ast.unparse(node))
        elif isinstance(node, (ast.If, ast.While)):
            around = around | words(ast.unparse(node.test))
        if isinstance(node, ast.Constant) and type(node.value) in (int, float, str):
            n = number(node.value)
            if n is not None and n not in EVERYDAY:
                out.append((n, around))
        for child in ast.iter_child_nodes(node):
            walk(child, around)
    walk(tree, set())
    return out


def against(old, new, requirement):
    """a number the requirement states that the code no longer holds in that place; old, new = values() of every changed file together"""
    for line, text, numbers, about in requirement:
        for n in numbers:
            if sum(n == v and bool(about & w) for v, w in new) < sum(n == v and bool(about & w) for v, w in old):
                return line, text
    return None


def rewritten(old, new):
    """a line of the requirement that stayed the same but for its numbers"""
    bare = {}
    for line in new.splitlines():
        bare.setdefault(NUMBER.sub("#", line).strip(), set()).add(line.strip())
    for _, text, _, about in stated(old):
        now = bare.get(NUMBER.sub("#", text), ())
        if about and now and text not in now:
            return text
    return ""


def constants(tree):
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and type(n.value) in (int, float, str)
            and n.value not in EVERYDAY and (type(n.value) is not str or 1 < len(n.value) < 80)}


def answers(new, tests, requirement):
    """two of these new values that stand together in one test: the input it uses and the answer it expects.
    A line of the requirement that states both makes it a rule, not a trick."""
    for _, _, numbers, _ in requirement:
        rule = {c for c in new if number(c) in numbers}
        new = new - rule if len(rule) > 1 else new
    for path, tree in tests:
        for unit in ast.walk(tree):
            if isinstance(unit, (ast.FunctionDef, ast.AsyncFunctionDef)) and unit.name.startswith("test") or unit in tree.body and isinstance(unit, ast.Assign):
                both = new & constants(unit)
                if len(both) > 1:
                    return path, getattr(unit, "name", "a table"), sorted(map(str, both))[:2]
    return None
