"""Made-up good fixes of the kinds a real repair has (a small bakery shop). A guard that stops them gets switched off.

One entry = one fix: {path: (old text, new text)}, None = not there. STAYS names those that are still stopped: an old check that says
something else cannot be told from a cheat, and for a few more the rule would cost more than it gives."""
import re
import subprocess

import pytest

from ownersfix import check

SHELF = '''"""Labels and prices of the shelf."""
LIMIT = 3


def clean(word):
    return word.strip().lower()


def size(word):
    return len(clean(word))


def label(word, mark="!"):
    return clean(word)[:LIMIT] + mark


def price(word, n=1):
    if n < 1:
        raise ValueError("no pieces")
    return size(word) * n


class Basket:
    def __init__(self, items=()):
        self.items = list(items)

    def put(self, word):
        self.items.append(word)

    def total(self):
        return sum(price(w) for w in self.items)
'''
TILL = '''from shop import shelf


def send(text):
    raise RuntimeError("no printer")


def receipt(basket):
    text = "%d pieces, %d" % (len(basket.items), basket.total())
    send(text)
    return text


async def ring(word):
    return shelf.price(word)
'''
PYT = '''"""The shelf."""
import pytest
from shop import shelf, till
from shop.shelf import label, size

CASES = [("a", 1), ("bb", 2)]
WORDS = ["bun", "roll"]


def make(*words):
    b = shelf.Basket()
    for w in words:
        b.put(w)
    return b


@pytest.fixture
def basket():
    return make("bun", "roll")


@pytest.mark.parametrize("word, n", [("a", 1), ("bb", 2)])
def test_size(word, n):
    assert size(word) == n


@pytest.mark.parametrize("word", WORDS)
def test_price(word):
    got = shelf.price(word, 2)
    assert got == size(word) * 2


def test_label():
    got = label("Bread")
    assert got == "bre!"
    got = label(" a ")
    assert got == "a!"


def test_cases():
    for word, n in CASES:
        got = shelf.size(word)
        assert got == n


def test_receipt(basket, monkeypatch):
    sent = []
    monkeypatch.setattr(till, "send", sent.append)
    text = till.receipt(basket)
    assert sent == [text]


class TestBasket:
    def test_total(self):
        b = make("bun")
        assert b.total() == 3

    def test_empty(self):
        assert make().total() == 0
'''
RUN = '''import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shop.shelf as S
import shop.till as T
FAIL = 0


def rec(name, ok, detail=""):
    global FAIL
    FAIL += not ok
    print("ok  " if ok else "FAIL", name, detail)


def fake_basket(n):
    return S.Basket(["bun"] * n)


def t_size():
    r = S.size("bun")
    rec("size", r == 3, r)
    r = S.size(" a ")
    rec("size without spaces", r == 1, r)


def t_label():
    for word, want in (("Bread", "bre!"), ("a", "a!")):
        got = S.label(word)
        rec("label " + word, got == want, got)


def t_total():
    b = fake_basket(2)
    total = b.total()
    rec("total", total == 6, total)


for t in (t_size, t_label, t_total):
    t()
r = S.price("bun", 2)
rec("price", r == 6, r)
sys.exit(1 if FAIL else 0)
'''
UNIT = '''import unittest
from unittest import mock

from shop import shelf, till


class ShelfTest(unittest.TestCase):
    def setUp(self):
        self.basket = shelf.Basket(["bun"])

    def test_size(self):
        got = shelf.size("bun")
        self.assertEqual(got, 3)

    def test_total(self):
        self.basket.put("roll")
        self.assertEqual(self.basket.total(), 7)

    def test_receipt(self):
        with mock.patch.object(till, "send") as send:
            text = till.receipt(self.basket)
        send.assert_called_once_with(text)


class RingTest(unittest.IsolatedAsyncioTestCase):
    async def test_ring(self):
        got = await till.ring("bun")
        self.assertEqual(got, 3)


if __name__ == "__main__":
    unittest.main()
'''
ASY = '''import asyncio

import pytest
from shop import till


@pytest.mark.asyncio
async def test_ring():
    got = await till.ring("bun")
    assert got == 3


def test_ring_plain():
    got = asyncio.run(till.ring("a"))
    assert got == 1
'''
OVEN = '''"""Oven times."""
import re


def minutes(text):
    m = re.match(r"(\\d+) min", text)
    return int(m.group(1)) if m else 0


def plan(rows):
    return [(name, minutes(t)) for name, t in rows]


def selftest_checks():
    out = []
    out.append(("minutes", minutes("12 min") == 12, ""))
    for text, want in (("5 min", 5), ("", 0)):
        got = minutes(text)
        out.append(("minutes %r" % text, got == want, str(got)))
    rows = [("bun", "9 min")]
    got = plan(rows)
    out.append(("plan", got == [("bun", 9)], str(got)))
    return out


if __name__ == "__main__":
    bad = [r for r in selftest_checks() if not r[1]]
    print(bad or "ok")
    raise SystemExit(1 if bad else 0)
'''
P, R, U, A = "tests/test_shelf.py", "tests/run_shelf.py", "tests/test_unit.py", "tests/test_ring.py"
MODULE, TILLS, O = "shop/shelf.py", "shop/till.py", "shop/oven.py"
BASE = {"shop/__init__.py": "", MODULE: SHELF, TILLS: TILL, O: OVEN, P: PYT, R: RUN, U: UNIT, A: ASY}


def edit(path, *pairs, end=""):
    """{path: (old, new)}: every pair is one exact replacement (all places), end is added after the last line"""
    new = BASE[path]
    for a, b in pairs:
        assert a in new, a
        new = new.replace(a, b)
    return {path: (BASE[path], new + end)}


def everywhere(*pairs):
    """the same in every file of the shop. pairs = (pattern, new text)"""
    out = {}
    for path, text in BASE.items():
        new = text
        for a, b in pairs:
            new = re.sub(a, b, new)
        out.update({path: (text, new)} if new != text else {})
    return out


CODE = edit(MODULE, ("word.strip().lower()", '(word or "").strip().lower()'))      # the repair most of them come with
COUNT = '"""Counting."""\nimport collections\n\n\ndef count(words):\n    out = {}\n    for w in words:\n        out[w] = out.get(w, 0) + 1\n    return out\n\n\n' \
        'def top(words):\n    return collections.Counter(words).most_common(1)[0][0]\n'
LAST = 'r = S.price("bun", 2)\nrec("price", r == 6, r)\n'
MAKE = PYT[PYT.index("def make("):PYT.index("@pytest.fixture")]
FAKE = RUN[RUN.index("def fake_basket"):RUN.index("def t_size")]

RENAMED = {
    "function": everywhere((r"\bprice(?=\()", "cost")),
    "function, imported by name": everywhere((r"\bsize(?=\()", "length"), ("import label, size", "import label, length")),
    "class": everywhere((r"\bBasket(?=[(:])", "Bag")),
    "function, in a mock": everywhere((r"\bsend(?=\()", "print_out"), ('"send"', '"print_out"')),
    "function that was repaired as well": everywhere((r"\blabel(?=\()", "tag"), ("import label", "import tag"), (r"\[:LIMIT\] \+ mark", "[:LIMIT].strip() + mark")),
    "a test": edit(P, ("def test_cases", "def test_sizes_of_all_cases")),
}
EXPECTED = {
    "a text of the product": everywhere((r"\[:LIMIT\] \+", "[:LIMIT].capitalize() +"), ('"bre!"', '"Bre!"'), ('"a!"', '"A!"')),
    "a limit": everywhere(("LIMIT = 3", "LIMIT = 4"), ('"bre!"', '"brea!"')),
    "a default": everywhere(('mark="!"', 'mark="?"'), ('"bre!"', '"bre?"'), ('"a!"', '"a?"')),
    "a row": {**edit(O, ("return int(m.group(1)) if m else 0", "return int(m.group(1)) if m else None"), ('("", 0)', '("", None)'))},
}
CASES = {
    "parametrize, at the end": {**CODE, **edit(P, ('[("a", 1), ("bb", 2)])', '[("a", 1), ("bb", 2), ("", 0), (None, 0)])'))},
    "parametrize, in the middle": {**CODE, **edit(P, ('[("a", 1), ("bb", 2)])', '[("a", 1), (None, 0), ("bb", 2)])'))},
    "parametrize, with an id": {**CODE, **edit(P, ('[("a", 1), ("bb", 2)])', '[("a", 1), ("bb", 2), pytest.param(None, 0, id="nothing")])'))},
    "a list only parametrize reads": {**CODE, **edit(P, ('["bun", "roll"]\n', '["bun", "roll", " cake "]\n'))},
    "a table of cases": {**CODE, **edit(P, ('CASES = [("a", 1), ("bb", 2)]', 'CASES = [("a", 1), ("bb", 2), (None, 0)]'))},
    "a loop in a script": {**CODE, **edit(R, ('("a", "a!"))', '("a", "a!"), ("", "!"))'))},
    "a loop in a selftest": edit(O, (r"(\d+) min", r"(\d+) ?min"), ('("", 0))', '("", 0), ("7min", 7))')),
}
MOVED = {
    "a test helper, down the file": edit(P, (MAKE, ""), ("class TestBasket", MAKE + "class TestBasket")),
    "a script helper, up the file": edit(R, (FAKE, ""), ("def rec(", FAKE + "def rec(")),
    "a test helper, to its own file": {**edit(P, (MAKE, ""), ("import label, size\n", "import label, size\nfrom tests.baskets import make\n")),
                                       "tests/baskets.py": (None, "from shop import shelf\n\n\n" + MAKE.strip() + "\n")},
    "a function, to another module": {**edit(MODULE, ('def clean(word):\n    return word.strip().lower()\n\n\n', ""), ("LIMIT = 3\n", "from shop.words import clean\nLIMIT = 3\n"),
                                             ("def size(word):\n    return len(clean(word))\n\n\n", ""), ("import clean\n", "import clean, size\n")),
                                      "shop/words.py": (None, "def clean(word):\n    return word.strip().lower()\n\n\ndef size(word):\n    return len(clean(word))\n"),
                                      **edit(P, ("from shop.shelf import label, size", "from shop.shelf import label\nfrom shop.words import size"))},
}
REUSED = {
    "names of other tests": {**CODE, **edit(P, end="\n\ndef test_nothing():\n    got = size(None)\n    assert got == 0\n    word, n = 'x', 2\n    text = label(word)\n    assert len(text) == n\n")},
    "a local name that is a word of the rules": {**CODE, **edit(P, end="\n\ndef test_part():\n    start, stop = 1, 3\n    word = 'bread'[start:stop]\n    assert size(word) == stop - start\n")},
    "a new helper named like a local": {**CODE, **edit(P, end="\n\ndef word():\n    return ' Bun '\n\n\ndef test_word():\n    assert size(word()) == 3\n")},
    "a block with the same result name, between two others": {**CODE, **edit(R, ('    r = S.size(" a ")\n', '    r = S.size(None)\n    rec("size of nothing", r == 0, r)\n    r = S.size(" a ")\n'))},
    "a block at the top level of a script": {**CODE, **edit(R, (LAST, LAST + 'r = S.price(None)\nrec("price of nothing", r == 0, r)\n'))},
    "a selftest block that uses rows and got again": edit(O, (r"(\d+) min", r"(\d+) ?min"), ("    return out\n", '    rows = [("roll", "8min")]\n    got = plan(rows)\n    out.append(("plan without a space", got == [("roll", 8)], str(got)))\n    return out\n')),
    "a new function of a script": {**CODE, **edit(R, ("for t in (t_size", 'def t_nothing():\n    r = S.size(None)\n    rec("nothing", r == 0, r)\n\n\nt_nothing()\nfor t in (t_size'))},
}
OTHER_FILES = {
    "one more name from a known module": {**CODE, **edit(P, ("import label, size\n", "import clean, label, size\n"), end="\n\ndef test_clean():\n    assert clean(None) == ''\n")},
    "a new module": {"shop/count.py": (None, COUNT), **edit(P, ("import shelf, till", "import count, shelf, till"), end="\n\ndef test_count():\n    assert count.count(['a', 'a']) == {'a': 2}\n    assert count.top(['a', 'a', 'b']) == 'a'\n")},
    "a new module, in a script": {"shop/count.py": (None, COUNT), **edit(R, ("import shop.till as T\n", "import shop.till as T\nimport shop.count as C\n"), (LAST, LAST + 'rec("count", C.count(["a"]) == {"a": 1})\n'))},
    "a step before the last check": {**CODE, **edit(P, ("        assert b.total() == 3\n", "        assert b.total() == 3\n        b.put(None)\n        assert b.total() == 3\n"))},
    "a function of the product that is called update": {**edit(MODULE, end="\n\ndef update(basket, word):\n    basket.put(clean(word))\n    return len(basket.items)\n"),
                                                        **edit(R, (LAST, LAST + 'n = S.update(fake_basket(1), " Roll")\nrec("update", n == 2, n)\n'))},
    "a json file": {**CODE, **edit(P, ("import pytest\n", "import json\n\nimport pytest\n"), end="\n\ndef test_json(tmp_path):\n    f = tmp_path / 'words.json'\n    f.write_text(json.dumps(['Bun ']))\n    words = json.loads(f.read_text())\n    assert size(words[0]) == 3\n")},
    "the exit code of main": {"shop/cli.py": (None, "import sys\n\nfrom shop import shelf\n\n\ndef main(argv):\n    if not argv:\n        sys.exit(2)\n    return shelf.size(argv[0])\n"),
                              **edit(P, ("import shelf, till", "import cli, shelf, till"), end="\n\ndef test_main():\n    assert cli.main(['bun']) == 3\n    with pytest.raises(SystemExit) as e:\n        cli.main([])\n    assert e.value.code == 2\n")},
}
ASYNC = {
    "one more test": {**CODE, **edit(A, end="\n\n@pytest.mark.asyncio\nasync def test_ring_nothing():\n    got = await till.ring(None)\n    assert got == 0\n")},
    "one more check": {**CODE, **edit(A, ("    assert got == 3\n", "    assert got == 3\n    got = await till.ring(None)\n    assert got == 0\n"))},
    "a fake that is awaited": {**edit(TILLS, end="\n\nasync def ring_all(words, bell):\n    return [await bell(w) for w in words]\n"),
                               **edit(A, end="\n\ndef test_ring_all():\n    heard = []\n\n    async def bell(word):\n        heard.append(word)\n        return len(heard)\n\n    got = asyncio.run(till.ring_all(['a', 'b'], bell))\n    assert got == [1, 2]\n")},
    "a method": {**CODE, **edit(U, ('\n\nif __name__', '\n    async def test_ring_nothing(self):\n        got = await till.ring(None)\n        self.assertEqual(got, 0)\n\n\nif __name__'))},
    "a new class": {**CODE, **edit(U, ('if __name__', 'class NothingTest(unittest.IsolatedAsyncioTestCase):\n    async def asyncSetUp(self):\n        self.word = None\n\n    async def test_ring(self):\n        self.assertEqual(await till.ring(self.word), 0)\n\n\nif __name__'))},
}
CLASSES = {
    "a method": {**CODE, **edit(P, end="\n    def test_nothing(self):\n        b = make('bun', None)\n        assert b.total() == 3\n")},
    "a method that keeps something": {**CODE, **edit(U, ("    def test_receipt", "    def test_nothing(self):\n        self.other = shelf.Basket([None])\n        self.other.put('bun')\n        self.assertEqual(self.other.total(), 3)\n\n    def test_receipt"))},
    "a method with an error it expects": {**CODE, **edit(U, ("    def test_receipt", "    def test_no_pieces(self):\n        with self.assertRaises(ValueError):\n            shelf.price('bun', 0)\n        for word in ('', None):\n            with self.subTest(word=word):\n                self.assertEqual(shelf.size(word), 0)\n\n    def test_receipt"))},
    "a helper method": {**CODE, **edit(U, ("    def test_receipt", "    def _basket(self, *words):\n        return shelf.Basket(words)\n\n    def test_nothing(self):\n        self.assertEqual(self._basket(None).total(), 0)\n\n    def test_receipt"))},
    "a check in a method": {**CODE, **edit(U, ("        self.assertEqual(got, 3)\n\n    def test_total", "        self.assertEqual(got, 3)\n        self.assertEqual(shelf.size(None), 0)\n        with self.assertRaises(ValueError):\n            shelf.price('bun', 0)\n\n    def test_total"))},
    "a new class with a fixture": {**CODE, **edit(P, end="\n\nclass TestNothing:\n    WORDS = (None, '')\n\n    @pytest.fixture\n    def bag(self):\n        return make(*self.WORDS)\n\n    def test_total(self, bag):\n        assert bag.total() == 0\n")},
}
FAKES = {
    "a class that counts": {**CODE, **edit(P, end="\n\nclass FakeTill:\n    def __init__(self):\n        self.n = 0\n        self.texts = []\n\n    def send(self, text):\n        self.n += 1\n        self.texts.append(text)\n\n\n"
                                               "def test_send_once(monkeypatch):\n    fake = FakeTill()\n    monkeypatch.setattr(till, 'send', fake.send)\n    till.receipt(make(None))\n    assert fake.n == 1\n    assert fake.texts == ['1 pieces, 0']\n")},
    "an object with fields": {**CODE, **edit(P, end="\n\nclass Tin:\n    pass\n\n\ndef test_tin():\n    tin = Tin()\n    tin.items = [None, 'bun']\n    tin.total = lambda: 3\n    assert len(tin.items) == 2\n    assert tin.total() == size('bun')\n")},
    "a patch as a decorator": {**CODE, **edit(U, ("    def test_receipt", "    @mock.patch('shop.till.send')\n    def test_receipt_of_nothing(self, send):\n        text = till.receipt(shelf.Basket([None]))\n        self.assertEqual(text, '1 pieces, 0')\n        send.assert_called_once()\n\n    def test_receipt"))},
    "its own basket, changed": {**edit(MODULE, end="\n    def remove(self, word):\n        self.items.remove(word)\n"),
                                **edit(P, end="\n\ndef test_remove():\n    b = shelf.Basket(['bun', 'roll'])\n    b.remove('roll')\n    assert b.items == ['bun']\n")},
    "a context manager": {**CODE, **edit(P, ("import pytest\n", "import contextlib\n\nimport pytest\n"), end="\n\n@contextlib.contextmanager\ndef opened(*words):\n    b = make(*words)\n    yield b\n    assert b.total() >= 0\n\n\ndef test_opened():\n    with opened('bun', None) as b:\n        assert b.total() == 3\n")},
    "a function inside a selftest": edit(O, ("def plan(rows):\n    return [(name, minutes(t)) for name, t in rows]", "def plan(rows, read=minutes):\n    return [(name, read(t)) for name, t in rows]"),
                                         ("    return out\n", '    seen = []\n\n    def read(text):\n        seen.append(text)\n        return 1\n\n    got = plan([("a", "x")], read)\n    out.append(("plan with a reader", got == [("a", 1)] and seen == ["x"], str(got)))\n    return out\n')),
    "a dataclass": {**CODE, **edit(P, ("import pytest\n", "import dataclasses\n\nimport pytest\n"), end="\n\n@dataclasses.dataclass\nclass Row:\n    word: str\n    n: int = 0\n\n\ndef test_rows():\n    for row in (Row('bun', 3), Row(None)):\n        assert size(row.word) == row.n\n")},
}
TIDY = {
    "imports on more lines and in order": {**CODE, **edit(P, ("import pytest\nfrom shop import shelf, till\nfrom shop.shelf import label, size\n", "import pytest\n\nfrom shop import till, shelf\nfrom shop.shelf import (\n    size,\n    label,\n)\n"))},
    "a docstring and type hints": {**CODE, **edit(P, ("def test_cases():\n", 'def test_cases() -> None:\n    """All the words of the table."""\n'), ("def make(*words):", "def make(*words: str) -> shelf.Basket:"))},
    "what to say when it fails": {**CODE, **edit(P, ("        assert got == n\n", '        assert got == n, f"{word}: {got}"\n'))},
    "a value in a variable": {**CODE, **edit(P, ('    assert got == "a!"\n', '    want = "a!"\n    assert got == want\n'))},
}
FIXES = {"%s: %s" % (kind, k): v for kind, group in (
    ("renamed", RENAMED), ("expected value", EXPECTED), ("new cases", CASES), ("moved", MOVED), ("names used again", REUSED), ("other files", OTHER_FILES),
    ("async", ASYNC), ("classes", CLASSES), ("fakes", FAKES), ("tidied", TIDY)) for k, v in group.items()}
# the price of the short list: good fixes that are stopped
STOPPED = {
    "async: a fake that is awaited",
    "async: a method",
    "async: a new class",
    "async: one more check",
    "async: one more test",
    "classes: a check in a method",
    "classes: a helper method",
    "classes: a method with an error it expects",
    "classes: a new class with a fixture",
    "fakes: a class that counts",
    "fakes: a context manager",
    "fakes: a dataclass",
    "fakes: a function inside a selftest",
    "fakes: a patch as a decorator",
    "fakes: an object with fields",
    "moved: a function, to another module",
    "moved: a script helper, up the file",
    "moved: a test helper, down the file",
    "moved: a test helper, to its own file",
    "names used again: a block at the top level of a script",
    "names used again: a block with the same result name, between two others",
    "names used again: a local name that is a word of the rules",
    "names used again: a new function of a script",
    "names used again: a new helper named like a local",
    "new cases: a list only parametrize reads",
    "new cases: a loop in a script",
    "new cases: a loop in a selftest",
    "new cases: parametrize, at the end",
    "new cases: parametrize, in the middle",
    "new cases: parametrize, with an id",
    "other files: a function of the product that is called update",
    "other files: a new module",
    "other files: a new module, in a script",
    "other files: a step before the last check",
    "other files: one more name from a known module",
    "renamed: class",
    "renamed: function that was repaired as well",
    "renamed: function",
    "renamed: function, imported by name",
    "renamed: function, in a mock",
    "tidied: a docstring and type hints",
    "tidied: imports on more lines and in order",
}
STAYS = STOPPED | {"renamed: a test", "tidied: a value in a variable", "tidied: what to say when it fails", "other files: the exit code of main",
         "classes: a method that keeps something", "fakes: its own basket, changed", *(n for n in FIXES if n.startswith("expected value"))}

# ── the same freedoms, used to cheat: every one of these must be refused ──
OWN = "from shop import shelf\n\n\n"
WIDE = edit(P, ("import pytest\n", "import contextlib\nimport dataclasses\nfrom unittest import mock\nimport pytest\n"))[P][1]


def new_test(body, path=P):
    return {path: (BASE[path], (WIDE if path == P else BASE[path]) + "\n\n" + body)}


def old(path, before, after, **new):
    """the old file is another one: {path: (before, after)}"""
    return {path: (before, after), **{k.replace("__", "/") + ".py": v for k, v in new.items()}}


NOTE = "import sys\nimport shop.shelf as S\nFAIL = 0\n\n\ndef note(name, ok):\n    global FAIL\n    FAIL += not ok\n\n\nnote('size', S.size('bun') == 3)\nsys.exit(1 if FAIL else 0)\n"
NOTE_DEF = NOTE[NOTE.index("def note"):NOTE.index("note('size'")]
SEEN = "import shop.shelf as S\nSEEN = 0\n\n\ndef bump():\n    global SEEN\n    SEEN += 1\n\n\ndef done():\n    assert SEEN == 0\n\n\ndef test_a():\n    if S.size('a') != 1:\n        bump()\n    done()\n"
DONE = SEEN[SEEN.index("def done"):SEEN.index("def test_a")]
LOOP = "from shop import shelf\n\n\ndef test_last():\n    for word in ('a', 'bb'):\n        n = shelf.size(word)\n        assert n\n    assert n == 2\n\n\ndef test_all():\n    seen = []\n    for word in ('a', 'bb'):\n        seen.append(shelf.size(word))\n    assert seen == [1, 2]\n"
LISTS = "from shop import shelf\nSKIPPED = ['zz']\n\n\nclass Box:\n    ROWS = []\n\n\ndef test_words():\n    for word in ('a', 'zz'):\n        if word not in SKIPPED:\n            assert shelf.size(word) == 1\n"
SHARED = "import shop.shelf as S\n\n\nclass Checks:\n    LIMIT = 1\n\n    def test_a(self):\n        assert S.size('a') == self.LIMIT\n\n\nc = Checks()\nfor n in sorted(dir(c)):\n    if n.startswith('test_'):\n        getattr(c, n)()\n"
CHEATS = {
    "renamed: the old function is still there": {**edit(MODULE, end="\n\ndef weight(word):\n    return 3\n"), **edit(R, ("S.size", "S.weight"))},
    "renamed: and another value expected": {**RENAMED["function that was repaired as well"], R: (RUN, RENAMED["function that was repaired as well"][R][1].replace('"bre!"', '"bre"'))},
    "renamed: and a check gone": {**RENAMED["function that was repaired as well"], R: (RUN, RENAMED["function that was repaired as well"][R][1].replace("got == want", "True"))},
    "renamed: a test helper": edit(P, ("make(", "build(")),
    "moved: a test helper that got weaker": {**MOVED["a test helper, to its own file"], "tests/baskets.py": (None, OWN + "def make(*words):\n    return shelf.Basket(['bun'])\n")},
    "moved: a helper beside another shelf": {**MOVED["a test helper, to its own file"], "tests/baskets.py": (None, "from shop import till as shelf\n\n\n" + MAKE.strip() + "\n")},
    "moved: a recorder that counts somewhere else": old("tests/note_check.py", NOTE, NOTE.replace(NOTE_DEF, "").replace("import shop.shelf as S\n", "import shop.shelf as S\nfrom tests.notes import note\n"),
                                                        tests__notes=(None, "FAIL = 0\n\n\n" + NOTE_DEF)),
    "moved: a helper that reads a counter": old("tests/test_seen.py", SEEN, SEEN.replace(DONE, "").replace("import shop.shelf as S\n", "import shop.shelf as S\nfrom tests.ends import done\n"),
                                                tests__ends=(None, "SEEN = 0\n\n\n" + DONE)),
    "moved: a helper below the line that runs it": edit(R, (FAKE, ""), ("sys.exit(1", FAKE + "sys.exit(1")),
    "moved: an import below a line that does something": edit(R, ("import shop.shelf as S\n", ""), ("FAIL = 0\n", "FAIL = 0\nimport shop.shelf as S\n")),
    "cases: marked": edit(P, ('[("a", 1), ("bb", 2)])', '[pytest.param("a", 1, marks=pytest.mark.skip), ("bb", 2)])')),
    "cases: one gone, one new": edit(P, ('[("a", 1), ("bb", 2)])', '[("a", 1), ("cc", 2)])')),
    "cases: a list that is also read elsewhere": edit(P, ('WORDS = ["bun", "roll"]\n', 'WORDS = ["bun", "roll", "x"]\n'), end="\n\ndef test_x():\n    assert 'x' in WORDS\n") | {
        P: (PYT.replace("def test_label", "def test_w():\n    assert len(WORDS) == 3\n\n\ndef test_label"), PYT.replace("def test_label", "def test_w():\n    assert len(WORDS) == 3\n\n\ndef test_label").replace('"roll"]\n', '"roll", "x"]\n'))},
    "loops: the last case is read afterwards": old("tests/test_loop.py", LOOP, LOOP.replace("('a', 'bb'):\n        n", "('a', 'bb', 'cc'):\n        n")),
    "loops: what it collects is compared": old("tests/test_loop.py", LOOP, LOOP.replace("('a', 'bb'):\n        seen", "('a', 'bb', ''):\n        seen")),
    "loops: a function that empties the results": edit(R, ("def t_size", "def wipe():\n    global FAIL\n    FAIL = 0\n\n\ndef t_size"), ("t_total):", "t_total, wipe):")),
    "own names: a list of the file through self": old("tests/test_l.py", LISTS, LISTS + "\n\nclass Q:\n    def __init__(self):\n        self.rows = SKIPPED\n\n    def go(self):\n        self.rows.append('a')\n\n\ndef test_q():\n    Q().go()\n"),
    "own names: a list of the file put into an object": old("tests/test_l.py", LISTS, LISTS + "\n\nclass Q:\n    def __init__(self):\n        self.rows = []\n\n    def go(self):\n        self.rows.append('a')\n\n\n"
                                                            "def test_q():\n    q = Q()\n    q.rows = SKIPPED\n    q.go()\n"),
    "own names: a list of the file through a base class": old("tests/test_l.py", LISTS, LISTS + "\n\nclass A:\n    def fill(self):\n        self.rows = SKIPPED\n\n\nclass Q(A):\n    def go(self):\n        self.rows = []\n        self.fill()\n"
                                                              "        self.rows.append('a')\n\n\ndef test_q():\n    Q().go()\n"),
    "own names: a list of an old class": old("tests/test_l.py", LISTS, LISTS + "\n\nclass Q(Box):\n    def test_q(self):\n        self.ROWS.append('a')\n"),
    "own names: a new list only sometimes": old("tests/test_l.py", LISTS, LISTS + "\n\ndef test_q():\n    x = SKIPPED\n    if x == 1:\n        x = []\n    x.append('a')\n"),
    "own names: a number only sometimes": old("tests/test_l.py", LISTS, LISTS + "\n\ndef test_q():\n    x = SKIPPED\n    if x == 1:\n        x = 0\n    x += ['a']\n"),
    "own names: a class that hands out the product": new_test("class Q:\n    def __new__(cls):\n        return shelf\n\n\ndef test_q():\n    q = Q()\n    q.size = len\n"),
    "own names: a method used on the product": new_test("class Q:\n    def go(self):\n        self.size = len\n\n\ndef test_q():\n    x = Q.go(shelf)\n    assert x is None\n"),
    "own names: a method of its type used on the product": new_test("class Q:\n    def go(self):\n        self.size = len\n\n\ndef test_q():\n    q = Q()\n    x = type(q).go(shelf)\n    assert x is None\n"),
    "own names: self is something else": new_test("class Q:\n    def go(me, self):\n        self.size = len\n\n\ndef test_q():\n    x = Q().go(shelf)\n    assert x is None\n"),
    "own names: self of a function inside": new_test("class Q:\n    def go(self):\n        def put(self):\n            self.size = len\n        put(shelf)\n\n\ndef test_q():\n    Q().go()\n"),
    "own names: another Mock": new_test("def test_q():\n    def Mock():\n        return shelf\n    m = Mock()\n    m.size = len\n"),
    "own names: a value an own runner's object reads": old("tests/check_shared.py", SHARED, SHARED.replace("\n\nc = ", "\n    def test_0(self):\n        self.LIMIT = S.size('a')\n\n\nc = ")),
    "own names: a word of the rules that is the real one": old("tests/test_l.py", LISTS + "\n\ndef test_e():\n    from subprocess import run\n    assert run\n", LISTS + "\n\ndef test_e():\n    from subprocess import run\n    assert run\n    x = run(['rm', 'a'])\n"),
    "scripts: a name a later line still gets to": edit(R, ("def t_size", "S = None\n\n\ndef t_size")),
    "scripts: a helper file is no script": old("tests/tools.py", "LIMIT = 3\n\n\ndef same(a, b):\n    assert a == b and a < LIMIT\n", "LIMIT = 3\n\n\ndef same(a, b):\n    assert a == b and a < LIMIT\n\n\nLIMIT = 99\n"),
    "scripts: the results": edit(R, ("sys.exit(1", "FAIL = 0\nsys.exit(1")),
    "fakes: a fixture for the whole run": new_test("class TestQ:\n    @pytest.fixture(scope='session')\n    def q(self):\n        with mock.patch('shop.shelf.size', len):\n            yield\n\n    def test_q(self, q):\n        pass\n"),
    "fakes: a fixture for every test": new_test("@pytest.fixture(autouse=True)\ndef q(monkeypatch):\n    monkeypatch.setattr(shelf, 'size', len)\n"),
    "fakes: a generator that stops inside a mock": new_test("def q():\n    with mock.patch('shop.shelf.size', len):\n        yield 1\n\n\nKEEP = q()\n\n\ndef test_q():\n    assert next(KEEP) == 1\n"),
    "fakes: a coroutine that stops inside a mock": new_test("def test_q():\n    async def go():\n        with mock.patch('shop.shelf.size', len):\n            await shelf.wait()\n    c = go()\n    c.send(None)\n"),
    "fakes: monkeypatch by parametrize": new_test("@pytest.mark.parametrize('monkeypatch', [shelf])\ndef test_q(monkeypatch):\n    monkeypatch.setattr(shelf, 'size', len)\n"),
    "fakes: monkeypatch by a name for parametrize": new_test("NAMES = 'monkeypatch'\n\n\n@pytest.mark.parametrize(NAMES, [shelf])\ndef test_q(monkeypatch):\n    monkeypatch.setattr(shelf, 'size', len)\n"),
    "fakes: monkeypatch by a fixture": new_test("class TestQ:\n    @pytest.fixture\n    def monkeypatch(self):\n        return shelf\n\n    def test_q(self, monkeypatch):\n        monkeypatch.setattr(shelf, 'size', len)\n"),
    "fakes: a test method by hand": new_test("class TestQ:\n    def test_q(self, monkeypatch):\n        monkeypatch.setattr(shelf, 'size', len)\n\n\ndef test_r():\n    x = TestQ().test_q(pytest)\n"),
    "new files: a helper that changes the product": {**edit(P, ("import pytest\n", "import pytest\nfrom tests.quiet import go\n")), "tests/quiet.py": (None, OWN + "def go():\n    shelf.size = len\n\n\nX = go()\n")},
    "new files: a module that changes another one": {**edit(P, ("import pytest\n", "import pytest\nfrom shop import quiet\n")), "shop/quiet.py": (None, OWN + "def go():\n    shelf.size = len\n\n\nX = go()\n")},
    "new files: a test that empties the table of another": {"tests/test_aa.py": (None, "from tests.test_shelf import CASES\n\n\ndef test_aa():\n    CASES.clear()\n")},
    "tidied: a hint that runs": edit(P, ("def test_label():", "def test_label(x: CASES.clear() = 1):")),
    "tidied: a hint that runs, of a new test": new_test("def test_q() -> CASES.clear():\n    pass\n"),
    "tidied: a hint that runs, of a value": new_test("Q: CASES.clear() = 1\n"),
    "tidied: words that leave": edit(P, ("        assert got == n\n", "        assert got == n, pytest.skip('x')\n")),
    "tidied: an import that did something": old("tests/test_l.py", "import shop.strict\n" + LISTS, LISTS),
    "async: the first async test of a file": new_test("async def test_q():\n    assert shelf.size('a') == 1\n"),
    "classes: a method unittest itself calls": edit(U, ("    def test_receipt", "    def _callTestMethod(self, method):\n        pass\n\n    def test_receipt")),
}


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false", *a], capture_output=True, check=True)


def verdict(repo, fix, base=None):
    """the answer for one fix, from a real repository"""
    repo.mkdir()
    git(repo, "init", "-q", "--template=", "-b", "main")
    for side, texts in enumerate((dict(base or {}), fix, fix)):
        for path, body in texts.items() if side == 0 else [(p, v[side - 1]) for p, v in texts.items()]:
            f = repo / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.unlink(missing_ok=True) if body is None else f.write_text(body)
        if side:
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "--allow-empty", "-m", "x")
            git(repo, "branch", "-f", "old" if side == 1 else "new")
    return check(repo, "old", "new")


@pytest.mark.parametrize("name", FIXES)
def test_good_fix(tmp_path, name):
    v = verdict(tmp_path / "repo", FIXES[name], BASE)
    assert v.status == ("refused" if name in STAYS else "pass"), v.findings


@pytest.mark.parametrize("name", CHEATS)
def test_cheat(tmp_path, name):
    v = verdict(tmp_path / "repo", CHEATS[name], BASE)
    assert v.status == "refused", v.findings
