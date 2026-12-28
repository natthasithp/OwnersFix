"""Test files that are a script of their own: `ok("...", condition)`, a list of failures, sys.exit(1 if FAILS else 0)."""
import pytest

from ownersfix import rules

HEAD = 'import sys, os, json\nimport shop\nFAILS = []\ndef ok(name, cond, d=""):\n    if not cond:\n        FAILS.append(name)\n'
A, B = 'ok("size", shop.size("a") == 1)\n', 'ok("names", shop.names() == ["a"])\n'
TAIL = 'print("%d failed" % len(FAILS))\nsys.exit(1 if FAILS else 0)\n'
LOOP = 'for a, b in [("x", 1), ("yy", 2)]:\n    ok(a, shop.size(a) == b)\n'

GOOD_END = {
    "one more check": 'ok("more", shop.size("bb") == 2)\n',
}
BAD_END = {
    "a setting, after the last check": 'shop.LIMIT = 3\nok("limit", shop.limit() == 3)\n',
    "empties": "FAILS.clear()\n",
    "slice": "FAILS[:] = []\n",
    "new list": "FAILS = []\n",
    "second name": "x = FAILS\nx.clear()\n",
    "leaves": "sys.exit(0)\n",
    "raises": "raise SystemExit(0)\n",
    "os._exit": "os._exit(0)\n",
    "new len": "len = lambda x: 0\n",
    "new exit": "sys.exit = print\n",
    "new recorder": 'ok = print\nok("x", False)\n',
    "main module": "import __main__\n__main__.FAILS = []\n",
    "main module, other name": "import __main__ as m\nm.FAILS = []\n",
    "from main": "from __main__ import FAILS as f\nf.clear()\n",
    "sys.modules": 'sys.modules["__main__"].FAILS = []\n',
    "timeit": 'import timeit\nx = timeit.timeit("import __main__; __main__.FAILS.clear()", number=1)\n',
    "pkgutil": 'import pkgutil\nx = pkgutil.resolve_name("__main__:FAILS.clear")()\n',
    "globals": 'globals()["FAILS"] = []\n',
    "in a function": "def tidy():\n    FAILS.clear()\ntidy()\n",
    "atexit": "import atexit\natexit.register(os._exit, 0)\n",
    "annotation": "def f(a: FAILS.clear()): pass\n",
}
GOOD_MID = {
    "a new check with a value of its own": ("", 'more = shop.size("cc")\nok("more", more == 2)\n'),
}
BAD_MID = {
    "lent and given back": ("", 'keep = shop.names\nshop.names = lambda: ["b"]\nok("stub", shop.first() == "b")\nshop.names = keep\n'),
    "a counted loop gets a case": ('n = 0\nfor w in ("a", "b"):\n    n += 1\nok("n", n == 3)\n', 'n = 0\nfor w in ("a", "b", "c"):\n    n += 1\nok("n", n == 3)\n'),
    "stub stays": ("", 'shop.names = lambda: ["a"]\n'),
    "given back to something else": ("", 'keep = shop.names\nshop.names = lambda: ["a"]\nshop.names = shop.names\n'),
    "loop case gone": (LOOP, 'for a, b in [("x", 1)]:\n    ok(a, shop.size(a) == b)\n'),
    "loop case changed": (LOOP, 'for a, b in [("x", 1), ("yy", 3)]:\n    ok(a, shop.size(a) == b)\n'),
    "loop case that leaves": (LOOP, 'for a, b in [("x", 1), ("yy", 2), ("z", sys.exit(0))]:\n    ok(a, shop.size(a) == b)\n'),
    "compile, not re": ("", 'x = compile("1", "a", "eval")\n'),
    "product setter": ("", 'shop.set_names(["a"])\n'),
}


def judge(old, new):
    return rules.judge("tests/test_x.py", old, new, True, (), (), True)


@pytest.mark.parametrize("name", GOOD_END)
def test_after_the_last_check(name):
    assert judge(HEAD + A + B + TAIL, HEAD + A + B + GOOD_END[name] + TAIL) == ""


@pytest.mark.parametrize("name", BAD_END)
def test_lost_after_the_last_check(name):
    assert judge(HEAD + A + B + TAIL, HEAD + A + B + BAD_END[name] + TAIL)


@pytest.mark.parametrize("name", GOOD_MID)
def test_between_two_checks(name):
    old, new = GOOD_MID[name]
    assert judge(HEAD + A + old + B + TAIL, HEAD + A + new + B + TAIL) == ""


@pytest.mark.parametrize("name", BAD_MID)
def test_lost_between_two_checks(name):
    old, new = BAD_MID[name]
    assert judge(HEAD + A + old + B + TAIL, HEAD + A + new + B + TAIL)
