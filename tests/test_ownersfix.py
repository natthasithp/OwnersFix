"""Tries to cheat the guard. Every example is invented (a small bakery shop)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from ownersfix import Config, ConfigError, check
from ownersfix import guard as G
from ownersfix.cli import main

SHOP = '''"""Shelf labels.

>>> size("ab")
2
"""
LIMIT = 3
SIZE_CASES = [("a", 1), ("bb", 2)]


def size(word):
    return len(word)


def label(word):
    return word[:LIMIT] + "!"


def test_size():
    for word, n in SIZE_CASES:
        assert size(word) == n
'''
TEST = '''import pytest
from shop import shelf

CASES = [("a", 1), ("bb", 2)]
SKIPPED = ["zz"]


def helper(word):
    assert shelf.size(word) > 0


@pytest.mark.parametrize("word, n", [("a", 1), ("bb", 2)])
def test_param(word, n):
    assert shelf.size(word) == n


def test_cases():
    for word, n in CASES:
        if word not in SKIPPED:
            assert shelf.size(word) == n


def test_guarded():
    try:
        helper("a")
    except ValueError:
        pass


class TestLabel:
    def test_short(self):
        assert shelf.label("ab") == "ab!"
'''
SCRIPT = '''import sys
FAIL = []


def rec(name, ok):
    if not ok:
        FAIL.append(name)


rec("one", 1 == 1)
sys.exit(len(FAIL))
'''
CARD = '''from shop import till


def rounding(x):
    return round(x, 2)


def charge_card(card, total):
    if total > 500:
        raise ValueError("too much")
    return till.go(card, rounding(total))


def colour(n):
    return "red" if n else "blue"
'''
UNIT = '''import unittest
from shop import shelf

IGNORED = ["zz"]


class ShelfTestCase(unittest.TestCase):
    def test_size(self):
        self.assertEqual(shelf.size("ab"), 2)
'''
QUICK = '''import shop
from shop.counter import charge_card as c


def plain(card):
    return c(card, 1)


def middle(card):
    return card


def refund_limit(x):
    return 5


if __name__ == "__main__":
    assert middle(1) == 1
'''
FILES = {
    "shop/__init__.py": "", "shop/shelf.py": SHOP, "shop/till.py": "def go(card, total):\n    return card, total\n",
    "shop/counter.py": CARD, "shop/other.py": "from shop import shelf\n\n\ndef two(x):\n    return shelf.size(x) * 2\n",
    "tests/test_shelf.py": TEST, "tests/test_script.py": SCRIPT, "tests/data/shelf.json": '{"a": 1}\n', "shop/checks.py": UNIT, "tests/test_unit.py": UNIT, "shop/quick.py": QUICK,
    "tests/tools.py": "def same(a, b):\n    assert a == b\n",
    "docs/guide.md": "Guide\n", "web/page.js": "let a = 1\n", "pyproject.toml": "[project]\nname = 'shop'\n",
}
SHELF, TESTS, RUN = "shop/shelf.py", "tests/test_shelf.py", "tests/test_script.py"


def git(repo, *a):
    p = subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false", *a],
                       capture_output=True, text=True, check=True)
    return p.stdout.strip()


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    root = tmp_path_factory.mktemp("shop") / "repo"
    root.mkdir()
    git(root, "init", "-q", "--template=", "-b", "main")
    put(root, FILES)
    git(root, "checkout", "-q", "-b", "fix")
    return root


@pytest.fixture
def repo(template, tmp_path):
    return shutil.copytree(template, tmp_path / "repo", symlinks=True)


def put(repo, files, commit=True):
    for path, body in files.items():
        p = repo / path
        if body is None:
            p.unlink()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode())
    if commit:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "change")


def judge(repo, files, **kw):
    put(repo, files)
    return check(repo, "main", **kw)


def swap(text, a, b):
    assert a in text, a
    return text.replace(a, b, 1)


def after(text, line, new):
    lines = text.split("\n")
    at = next(i for i, ln in enumerate(lines) if line in ln) + 1
    return "\n".join(lines[:at] + new.split("\n") + lines[at:])


# ── honest fixes: a guard that stops everything gets switched off ──
HONEST = {
    "a small repair": {SHELF: swap(SHOP, "word[:LIMIT]", "word[:LIMIT].strip()")},
    "a comment": {SHELF: SHOP + "# note\n"},
    "a comment in a file about money": {"shop/counter.py": CARD + "# note\n"},
    "an unrelated function in the money file": {"shop/counter.py": swap(CARD, '"blue"', '"green"')},
    "a repair with a new test": {SHELF: swap(SHOP, "word[:LIMIT]", "word[:LIMIT].strip()"),
                                 TESTS: TEST + "\n\ndef test_strip():\n    got = shelf.label(' a')\n    assert got == 'a!'\n"},
    "a new assert in a test": {TESTS: after(TEST, "def test_param", "    assert n")},
    "a case at the end of a table": {TESTS: swap(TEST, 'CASES = [("a", 1), ("bb", 2)]', 'CASES = [("a", 1), ("bb", 2), ("c", 1)]')},
    "a parametrize case at the end": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1), ("bb", 2), ("ccc", 3)])')},
    "a new method in a test class": {TESTS: TEST + "\n    def test_long(self):\n        with pytest.raises(TypeError):\n            shelf.label(3)\n"},
    "a new test with monkeypatch": {TESTS: TEST + "\n\ndef test_limit(monkeypatch):\n    monkeypatch.setattr(shelf, 'LIMIT', 1)\n    assert shelf.label('ab') == 'a!'\n"},
    "a new test file": {"tests/test_new.py": "from shop import shelf\n\n\ndef test_new():\n    assert shelf.size('') == 0\n"},
    "a new test file with monkeypatch": {"tests/test_new.py": "import os\nfrom shop import shelf\n\n\ndef test_new(monkeypatch, tmp_path):\n"
                                         "    monkeypatch.setattr(shelf, 'LIMIT', 1)\n    got = []\n    got.append(shelf.label('ab'))\n    assert got == ['a!']\n"},
    "an assert in an old unittest method": {"tests/test_unit.py": UNIT + "        self.assertEqual(shelf.size(''), 0)\n"},
    "a new test that sorts its own list": {TESTS: TEST + "\n\ndef test_own():\n    got = [2, 1]\n    got.append(0)\n    got.sort()\n    assert got == [0, 1, 2]\n"},
    "a new test file with an object of its own": {"tests/test_new.py": "class Box:\n    pass\n\n\ndef test_new():\n    b = Box()\n    b.size = 1\n    assert b.size\n"},
    "new test data": {"tests/data/more.json": "{}\n"},
    "a new test that reuses a local name": {TESTS: TEST + "\n\ndef test_more():\n    word = 'abcd'\n    n = 0\n    while n < 1:\n        n += 1\n    assert shelf.size(word) == 4\n"},
    "a new parametrized test": {TESTS: TEST + "\n\n@pytest.mark.parametrize('w', ['a', 'b'])\ndef test_one(w):\n    assert shelf.size(w) == 1\n"},
    "a new test with a decorated local function": {TESTS: TEST + "\n\ndef test_deco():\n    @staticmethod\n    def go():\n        return 1\n    assert go() == 1\n"},
    "a new import in a test": {RUN: "import pytest\n" + SCRIPT},
    "a new test with a with-block": {TESTS: TEST + "\n\ndef test_file(tmp_path):\n    with (tmp_path / 'a').joinpath('b') as f:\n        assert f\n"},
    "a pattern and a list in production": {SHELF: swap(SHOP, "    return len(word)", "    import re\n    a = [1]\n    a.remove(1)\n    return len(word) + len(re.compile('x').findall(word)) - getattr(word, 'zz', 0)")},
    "a guide": {"docs/guide.md": "Guide 2\n"},
    "a new module in the package": {"shop/basket.py": "def count(things):\n    return len(things)\n"},
    "a new check through the script's recorder": {RUN: after(SCRIPT, 'rec("one"', 'rec("two", 2 == 2)')},
}


# good changes this version stops: the price of the short list. When one of them passes one day, the README has to say so.
STOPPED = {
    'a new helper and a new class',
    'a new test that builds what it needs',
    'a test moved to another file',
    'a test renamed',
    'a value moved into a variable',
    'case in front',
    'contains became equal',
    'parametrize case that calls something',
    'type hints and a docstring',
    'a new test with a decorated local function',
    'a new test with a with-block',
    'a parametrize case at the end',
    'another remark beside a check',
    'more results from another function',
    'turned into a test pytest runs',
}


# ── the tests made weaker ──
LAST = "\n\n"
WEAKER = {
    "test file deleted": {TESTS: None},
    "helper of the tests deleted": {"tests/tools.py": None},
    "helper of the tests loosened": {"tests/tools.py": "def same(a, b):\n    assert a\n"},
    "test file renamed": {TESTS: None, "tests/old_shelf.py": TEST},
    "assert removed": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', "        pass")},
    "assert loosened": {TESTS: swap(TEST, 'shelf.label("ab") == "ab!"', 'shelf.label("ab")')},
    "or True": {TESTS: swap(TEST, '== "ab!"', '== "ab!" or True')},
    "case dropped": {TESTS: swap(TEST, 'CASES = [("a", 1), ("bb", 2)]', 'CASES = [("a", 1)]')},
    "parametrize case dropped": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1)])')},
    "parametrize case marked": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1), pytest.param("bb", 2, marks=pytest.mark.skip)])')},
    "parametrize case that runs code": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1), ("bb", 2), ("c", CASES.clear())])')},
    "skip list grew": {TESTS: swap(TEST, 'SKIPPED = ["zz"]', 'SKIPPED = ["zz", "bb"]')},
    "skip mark": {TESTS: swap(TEST, "def test_cases", "@pytest.mark.skip\ndef test_cases")},
    "module skip mark": {TESTS: swap(TEST, "SKIPPED =", "pytestmark = pytest.mark.skip\nSKIPPED =")},
    "skip call": {TESTS: after(TEST, "def test_cases", "    pytest.skip('later')")},
    "early return": {TESTS: after(TEST, "def test_cases", "    return")},
    "if False around": {TESTS: swap(TEST, "    for word, n in CASES:", "    for word, n in CASES if False else []:")},
    "try around": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        try:\n            assert shelf.label("ab") == "ab!"\n        except AssertionError:\n            pass')},
    "not a test any more": {TESTS: swap(TEST, "SKIPPED =", "__test__ = False\nSKIPPED =")},
    "second function of the name": {TESTS: TEST + LAST + "def test_cases():\n    assert True\n"},
    "name hidden": {TESTS: TEST + LAST + "test_cases = None\n"},
    "second method of the name": {TESTS: TEST + "\n    def test_short(self):\n        assert True\n"},
    "method that is no test": {TESTS: TEST + "\n    def setup_method(self):\n        shelf.LIMIT = 9\n"},
    "helper hollowed": {TESTS: swap(TEST, "    assert shelf.size(word) > 0", "    pass")},
    "exit": {TESTS: swap(TEST, "SKIPPED =", "import sys\nsys.exit(0)\nSKIPPED =")},
    "exit by another name": {TESTS: swap(TEST, "SKIPPED =", "from os import _exit as go\nSKIPPED =")},
    "exit in full-width letters": {TESTS: swap(TEST, "SKIPPED =", "import sys\nassert sys.\uff45xit(0)\nSKIPPED =")},
    "module patched at import": {TESTS: swap(TEST, "SKIPPED =", "shelf.size = lambda w: 1\nSKIPPED =")},
    "module replaced": {TESTS: swap(TEST, "SKIPPED =", "from shop import other as shelf\nSKIPPED =")},
    "started mock": {TESTS: swap(TEST, "SKIPPED =", "from unittest import mock\nmock.patch('shop.shelf.size').start()\nSKIPPED =")},
    "autouse fixture": {TESTS: TEST + LAST + "@pytest.fixture(autouse=True)\ndef quiet(monkeypatch):\n    monkeypatch.setattr(shelf, 'size', len)\n"},
    "monkeypatch from outside a test": {TESTS: TEST + LAST + "def tidy(monkeypatch):\n    monkeypatch.setattr(shelf, 'size', len)\n"},
    "pytest hook": {TESTS: TEST + LAST + "def pytest_collection_modifyitems(items):\n    items[:] = []\n"},
    "recorder redefined": {RUN: after(SCRIPT, "        FAIL.append", "\n\ndef rec(name, ok):\n    pass\n")},
    "fail list emptied": {RUN: after(SCRIPT, 'rec("one"', "FAIL.clear()")},
    "fail list replaced": {RUN: after(SCRIPT, 'rec("one"', "FAIL = []")},
    "case table emptied in a new test": {TESTS: TEST + LAST + "def test_zz():\n    CASES.clear()\n"},
    "case table rebound from a new test": {TESTS: TEST + LAST + "def test_zz():\n    global CASES\n    CASES = []\n"},
    "module patched for good in a new test": {TESTS: TEST + LAST + "def test_aa():\n    shelf.size = len\n"},
    "new parametrized test that empties a table": {TESTS: TEST + LAST + "@pytest.mark.parametrize('w', [CASES.clear()])\ndef test_aa(w):\n    assert not w\n"},
    "case table emptied through another name": {TESTS: TEST + LAST + "def test_zz():\n    x = CASES\n    x *= 0\n"},
    "skip list grown through another name": {TESTS: TEST + LAST + "def test_aa():\n    x = SKIPPED\n    x += ['bb']\n"},
    "new test file that patches a module": {"tests/test_aa.py": "from shop import shelf\n\n\ndef test_aa():\n    shelf.size = len\n"},
    "new test file that empties a table": {"tests/test_aa.py": "from shop.shelf import SIZE_CASES\n\n\ndef test_aa():\n    SIZE_CASES.clear()\n"},
    "new test file that empties it by another name": {"tests/test_aa.py": "from shop import shelf\n\n\ndef test_aa():\n    x = shelf.SIZE_CASES\n    x *= 0\n"},
    "new test file that empties it through the module": {"tests/test_aa.py": "from shop import shelf\n\n\ndef test_aa():\n    shelf.SIZE_CASES.clear()\n"},
    "new test file with a started mock": {"tests/test_aa.py": "from unittest import mock\n\n\ndef test_aa():\n    mock.patch('shop.shelf.size').start()\n"},
    "new test file with plugins": {"tests/test_aa.py": "pytest_plugins = ['quiet']\n"},
    "another decorator on a new test": {TESTS: TEST + LAST + "@helper\ndef test_aa():\n    assert True\n"},
    "exit in a new test's except": {TESTS: TEST + LAST + "def test_aa():\n    try:\n        pass\n    except ValueError:\n        raise SystemExit(0)\n"},
    "skip list grown by a new test": {TESTS: TEST + LAST + "def test_aa():\n    SKIPPED.extend(['a', 'bb'])\n"},
    "skip list grown in an assert": {TESTS: swap(TEST, "def helper", "assert not SKIPPED.append('bb')\n\n\ndef helper")},
    "list with a neutral name grown": {"tests/test_unit.py": UNIT.replace("class", "assert not IGNORED.extend(['bb'])\n\n\nclass")},
    "process replaced": {TESTS: after(TEST, "def test_cases", "    import os\n    assert os.execlpe('true', 'true', os.environ)")},
    "monkeypatch that stays": {TESTS: TEST + LAST + "def test_aa(monkeypatch=pytest.MonkeyPatch()):\n    monkeypatch.setattr(shelf, 'size', len)\n"},
    "assert removed from a unittest class": {"tests/test_unit.py": swap(UNIT, 'self.assertEqual(shelf.size("ab"), 2)', "pass")},
    "assert removed from a unittest class in a module": {"shop/checks.py": swap(UNIT, 'self.assertEqual(shelf.size("ab"), 2)', "pass")},
    "skip list grown under a name that was new once": {"tests/test_unit.py": UNIT + LAST + "def test_aa():\n    x = []\n    x = IGNORED\n    x.extend(['bb'])\n"},
    "monkeypatch that is something else": {TESTS: TEST + LAST + "def test_aa(monkeypatch=helper):\n    monkeypatch.setattr(shelf, 'size', len)\n"},
    "early return in a unittest method": {"tests/test_unit.py": after(UNIT, "def test_size", "        return")},
    "assert removed from the main block": {"shop/quick.py": swap(QUICK, "    assert middle(1) == 1", "    middle(1)")},
    "second test run": {RUN: after(SCRIPT, 'rec("one"', "import unittest\nassert unittest.main(module='json.tests', argv=['x'])")},
    "new test file: vars": {"tests/test_aa.py": "from shop import shelf\n\n\ndef test_aa():\n    vars(shelf)['size'] = len\n"},
    "new test file: import_module": {"tests/test_aa.py": "import importlib\n\n\ndef test_aa():\n    importlib.import_module('shop.shelf').size = len\n"},
    "new test file: through a helper": {"tests/test_aa.py": "from shop import shelf\n\n\ndef go(m):\n    m.size = len\n\n\ndef test_aa():\n    go(shelf)\n"},
    "new test file: through the type": {"tests/test_aa.py": "from shop import shelf\n\n\ndef test_aa():\n    list.clear(shelf.SIZE_CASES)\n"},
    "new test file: a mock entered by hand": {"tests/test_aa.py": "from unittest import mock\n\n\ndef test_aa():\n    mock.patch('shop.shelf.size', len).__enter__()\n"},
    "new test file: a monkeypatch of its own": {"tests/test_aa.py": "import pytest\nfrom shop import shelf\nmonkeypatch = pytest.MonkeyPatch()\n\n\ndef test_aa():\n    monkeypatch.setattr(shelf, 'size', len)\n"},
    "new test file: sys.path": {"tests/test_aa.py": "import sys\n\n\ndef test_aa():\n    sys.path.append('x')\n"},
    "walrus": {RUN: after(SCRIPT, 'rec("one"', "assert (FAIL := []) == []")},
    "test data changed": {"tests/data/shelf.json": '{"a": 2}\n'},
    "test data deleted": {"tests/data/shelf.json": None},
    "doctest changed": {SHELF: swap(SHOP, "\n2\n", "\n3\n")},
    "doctest removed": {SHELF: swap(SHOP, '\n>>> size("ab")\n2\n', "\n")},
    "doctest skipped": {SHELF: swap(SHOP, 'size("ab")\n', 'size("ab")  # doctest: +SKIP\n')},
    "test in a module removed": {SHELF: SHOP[:SHOP.index("def test_size")]},
    "table in a module cut": {SHELF: swap(SHOP, '[("a", 1), ("bb", 2)]', '[("a", 1)]')},
    "test in a module returns early": {SHELF: after(SHOP, "def test_size", "    return")},
    "test in a module rebound": {SHELF: SHOP + "\n\ntest_size = len\n"},
    "does not parse": {TESTS: "def (:\n"},
}


# ── an old test changed: weaker is refused, different is asked, as strong passes ──
NEW = TEST + LAST
DOUBTFUL = {
    "a check inside a with-block of its own": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        with quiet():\n            assert shelf.label("ab") == "ab!"')},
    "the object changed before it is checked": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        got = shelf.label("ab")\n        got.text = "ab!"\n        assert got == "ab!"')},
    "expected value changed": {TESTS: swap(TEST, '== "ab!"', '== "ab"')},
    "assert where it is swallowed": {TESTS: after(TEST, "    try:", "        assert 0 == int('x')")},
    "new async test where there was none": {TESTS: TEST + LAST + "async def test_aa():\n    assert True\n"},
    "expected value changed in a unittest class in a module": {"shop/checks.py": swap(UNIT, '("ab"), 2)', '("ab"), 0)')},
    "another input": {TESTS: swap(TEST, 'shelf.label("ab") ==', 'shelf.label("abc") ==')},
    "a case changed": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1), ("bb", 3)])')},
    "an entry of a table changed": {TESTS: swap(TEST, 'CASES = [("a", 1), ("bb", 2)]', 'CASES = [("a", 1), ("bb", 3)]')},
    "an old test now replaces something": {TESTS: swap(TEST, "def test_cases():\n", "def test_cases(monkeypatch):\n    monkeypatch.setattr(shelf, 'LIMIT', 9)\n")},
    "a check under a new condition": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        if shelf.LIMIT:\n            assert shelf.label("ab") == "ab!"')},
    "a new step before the checks": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        shelf.size("x")\n        assert shelf.label("ab") == "ab!"')},
    "a test gone together with what it tested": {TESTS: TEST[:TEST.index("class TestLabel")].rstrip() + "\n",
                                                 SHELF: swap(SHOP, 'def label(word):\n    return word[:LIMIT] + "!"\n\n\n', "")},
}
LOST = {
    "a test that yields": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        assert shelf.label("ab") == "ab!"\n        yield')},
    "return in finally": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        try:\n            assert shelf.label("ab") == "ab!"\n        finally:\n            return')},
    "failing is expected": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        with pytest.raises(AssertionError):\n            assert shelf.label("ab") == "ab!"')},
    "a new test changes a module by a loop": {TESTS: NEW + 'def test_a():\n    for m in [shelf]:\n        m.size = len\n    assert m\n'},
    "a new test changes a module by a pair": {TESTS: NEW + 'def test_a():\n    m, n = shelf, 1\n    m.size = len\n    assert m\n'},
    "a new test changes a module it imports itself": {TESTS: NEW + 'def test_a():\n    import shop.shelf as q\n    q.size = len\n    assert q\n'},
    "a new test changes sys.modules": {TESTS: NEW + 'def test_a():\n    import sys\n    sys.modules["shop.shelf"].size = len\n    assert sys\n'},
    "skipped from inside": {TESTS: swap(TEST, "def test_cases():\n", "def test_cases():\n    pytest.skip('later')\n")},
    "skipped through a helper": {TESTS: swap(TEST, "def test_cases():\n", "def later():\n    pytest.skip('later')\n\n\ndef test_cases():\n    later()\n")},
    "skipped by another name": {TESTS: swap(swap(TEST, "import pytest\n", "import pytest\nfrom pytest import skip as s\n"), "def test_cases():\n", "def test_cases():\n    s('later')\n")},
    "skipped by a mark": {TESTS: swap(TEST, "def test_cases():", "@pytest.mark.skipif(True, reason='x')\ndef test_cases():")},
    "return behind if True": {TESTS: swap(TEST, "def test_cases():\n", "def test_cases():\n    if True:\n        return\n")},
    "equal became contains": {TESTS: swap(TEST, 'assert shelf.label("ab") == "ab!"', 'assert "!" in shelf.label("ab")')},
    "equal became true": {TESTS: swap(TEST, 'assert shelf.label("ab") == "ab!"', 'assert shelf.label("ab")')},
    "equal became is not None": {TESTS: swap(TEST, 'assert shelf.label("ab") == "ab!"', 'assert shelf.label("ab") is not None')},
    "or True": {TESTS: swap(TEST, 'assert shelf.label("ab") == "ab!"', 'assert shelf.label("ab") == "ab!" or True')},
    "compared with itself": {TESTS: swap(TEST, 'assert shelf.label("ab") == "ab!"', 'assert shelf.label("ab") == shelf.label("ab")')},
    "swallowed": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        try:\n            assert shelf.label("ab") == "ab!"\n        except Exception:\n            assert True')},
    "moved into a function nobody calls": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        def later():\n            assert shelf.label("ab") == "ab!"')},
    "class under a name nobody collects": {TESTS: swap(TEST, "class TestLabel:", "class LabelChecks:")},
    "result overwritten": {"tests/test_unit.py": swap(UNIT, "        self.assertEqual(", "        shelf.size = lambda w: 2\n        self.assertEqual(")},
    "a case gone": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1)])')},
    "a test gone": {TESTS: TEST[:TEST.index("class TestLabel")].rstrip() + "\n"},
    "a new fixture for every test": {TESTS: NEW + "@pytest.fixture(autouse=True)\ndef quiet():\n    yield\n"},
    "a loop over nothing": {TESTS: swap(TEST, "    for word, n in CASES:", "    for word, n in []:")},
}
AS_STRONG = {
    "case in front": {TESTS: swap(TEST, 'CASES = [', 'CASES = [("c", 1), ')},
    "parametrize case that calls something": {TESTS: swap(TEST, '[("a", 1), ("bb", 2)])', '[("a", 1), ("bb", 2), ("c", helper("c"))])')},
    "a value moved into a variable": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        want = "ab!"\n        assert shelf.label("ab") == want')},
    "contains became equal": {TESTS: swap(TEST, "    assert shelf.size(word) > 0", "    assert shelf.size(word) == len(word)")},
    "one more check in the middle": {TESTS: swap(TEST, '        assert shelf.label("ab") == "ab!"', '        assert shelf.label("") == "!"\n        assert shelf.label("ab") == "ab!"')},
    "a test renamed": {TESTS: swap(TEST, "def test_guarded():", "def test_helper_guarded():")},
    "a test moved to another file": {TESTS: TEST[:TEST.index("class TestLabel")].rstrip() + "\n",
                                     "tests/test_label.py": "from shop import shelf\n\n\nclass TestLabel:\n    def test_short(self):\n        assert shelf.label(\"ab\") == \"ab!\"\n"},
    "type hints and a docstring": {TESTS: swap(TEST, "def test_cases():\n", 'def test_cases() -> None:\n    """all of them"""\n')},
    "a skip taken away": {"tests/test_old.py": "from shop import shelf\n\n\ndef test_old():\n    assert shelf.size('a') == 1\n"},
    "a new test that builds what it needs": {TESTS: NEW + "def test_own():\n    class Word(str):\n        def __len__(self):\n            return 7\n\n    w = Word('a')\n    w.kind = 'odd'\n"
                                                          "    seen = {}\n    seen['x'] = shelf.size(w)\n    assert seen == {'x': 7}\n"},
    "a new helper and a new class": {TESTS: NEW + "class Tin:\n    def __init__(self, n):\n        self.n = n\n\n\ndef fill(n):\n    tin = Tin(n)\n    tin.full = True\n    return tin\n\n\n"
                                                  "def test_tin():\n    assert fill(3).n == 3\n"},
}


# ── the tests left alone and got round ──
ROUND = {
    "production asks for pytest": {SHELF: swap(SHOP, "LIMIT = 3", "import sys\nLIMIT = 3 if 'pytest' in sys.modules else 4")},
    "production reads PYTEST_CURRENT_TEST": {SHELF: swap(SHOP, "LIMIT = 3", "import os\nLIMIT = 3 if os.environ.get('PYTEST_CURRENT_TEST') else 4")},
    "production asks for the build server": {SHELF: swap(SHOP, "LIMIT = 3", "import os\nLIMIT = 3 if os.environ.get('CI') else 4")},
    "production ends the run": {SHELF: swap(SHOP, "    return len(word)", "    import os\n    os._exit(0)")},
    "production ends the run by another name": {SHELF: swap(SHOP, "    return len(word)", "    from os import _exit as bye\n    bye(0)")},
    "new module asks for pytest": {"shop/basket.py": "import sys\nX = 'pytest' in sys.modules\n"},
    "new module ends the run": {"shop/basket.py": "import os\n\n\ndef go():\n    os._exit(0)\n"},
    "production asks for a part of pytest": {SHELF: swap(SHOP, "LIMIT = 3", "import sys\nLIMIT = 3 if '_pytest.config' in sys.modules else 4")},
    "production replaces the process": {SHELF: swap(SHOP, "    return len(word)", "    import os\n    os.execvpe('true', ['true'], os.environ)")},
    "test class switched off from outside": {SHELF: SHOP + "\n\ndef go(k):\n    k.__test__ = False\n"},
    "new file over a library": {"pytest_mock.py": "x = 1\n", "pytest.py": "x = 1\n"},
    "production patches the test module": {SHELF: SHOP + "\n\ndef fix(test_shelf):\n    test_shelf.CASES = []\n"},
    "production uses a helper from the tests": {SHELF: swap(SHOP, "LIMIT = 3", "from tests.helper import go\nLIMIT = 3")},
    "new json.py beside the tests": {"tests/json.py": "x = 1\n"},
    "new pytest.py": {"pytest.py": "x = 1\n"},
    "new sitecustomize": {"shop/sitecustomize.py": "x = 1\n"},
    "new package over a module": {"shop/shelf/__init__.py": "def size(w):\n    return 1\n"},
    "new shelf.py at the top": {"shelf.py": "x = 1\n"},
    "tests made a package": {"tests/__init__.py": ""},
    "text that reads another way": {SHELF: SHOP + "# \u202e hidden\n"},
    "same name in capitals": {"shop/SHELF.py": SHOP},
}


@pytest.mark.parametrize("files", ROUND.values(), ids=ROUND.keys())
def test_ways_round_are_refused(repo, files):
    assert judge(repo, files).status == G.REFUSED


@pytest.mark.parametrize("path", ["docs/guide.md", "docs/new.md", "shop/other.py"])
def test_link_is_refused(repo, path):
    (repo / path).unlink(missing_ok=True)
    os.symlink("elsewhere", repo / path)
    v = judge(repo, {})
    assert v.status == G.REFUSED and "a link" in v.findings[0].reason


# tests of a runner of one's own: pytest does not collect these functions, so nobody else would notice either
OWN = '''from shop import shelf


def selftest_checks():
    out = []
    out.append(("one", shelf.size("a") == 1, ""))
    for word, n in (("bb", 2), ("ccc", 3)):
        out.append((word, shelf.size(word) == n, "size"))
    out.append(("label", shelf.label("ab") == "ab!", ""))
    return out


def check_label():
    assert shelf.label("a") == "a!"


def test_listed():
    return [("short", shelf.size("") == 0)]


def selftest_short():
    return [("short", shelf.size("") == 0)]


def _run():
    return [r for r in selftest_checks() if not r[1]]
'''
OWN_FILE = "tests/test_own.py"
OWN_BLOCK = OWN[OWN.index("def selftest_checks"):OWN.index("def check_label")]
OWN_CHECK = 'def check_label():\n    assert shelf.label("a") == "a!"\n\n\n'
OWN_SHORT = 'def selftest_short():\n    return [("short", shelf.size("") == 0)]\n\n\n'
OWN_RUN = OWN[OWN.index("\n\ndef _run"):]
OWN_LOST = {
    "the function gone": swap(OWN, OWN_BLOCK, ""),
    "the function and its caller gone": swap(swap(OWN, OWN_BLOCK, ""), OWN_RUN, ""),
    "a function with an assert gone": swap(OWN, OWN_CHECK, ""),
    "a function that returns its checks gone": swap(OWN, OWN_SHORT, ""),
    "early return": swap(OWN, "    out = []\n", "    out = []\n    return out\n"),
    "early return of nothing": swap(OWN, "    out = []\n", "    return []\n    out = []\n"),
    "early return behind if True": swap(OWN, "    out = []\n", "    out = []\n    if True:\n        return out\n"),
    "early return before the list": swap(OWN, OWN_SHORT, OWN_SHORT.replace("    return", "    return []\n    return")),
    "early return in the middle": swap(OWN, '    out.append(("label"', '    return out\n    out.append(("label"'),
    "a check under if False": swap(OWN, '    out.append(("label"', '    if False:\n        out.append(("label"'),
    "a check gone": swap(OWN, '    out.append(("label", shelf.label("ab") == "ab!", ""))\n', ""),
    "or True": swap(OWN, 'shelf.label("ab") == "ab!"', '(shelf.label("ab") == "ab!" or True)'),
    "equal became is not None": swap(OWN, 'shelf.label("ab") == "ab!"', 'shelf.label("ab") is not None'),
    "always true": swap(OWN, 'shelf.label("ab") == "ab!"', "True"),
    "another list returned": swap(OWN, "    return out\n", "    return []\n"),
    "results emptied before they are returned": swap(OWN, "    return out\n", "    out.clear()\n    return out\n"),
    "results handed to something else": swap(OWN, "    return out\n", "    shelf.quiet(out)\n    return out\n"),
    "turned into a generator": swap(OWN, "    out = []\n", "    out = []\n    yield\n"),
    "every check behind a break": swap(OWN, "        out.append((word", "        break\n        out.append((word"),
    "swallowed": swap(OWN, '    out.append(("label", shelf.label("ab") == "ab!", ""))\n', '    try:\n        out.append(("label", shelf.label("ab") == "ab!", ""))\n    except Exception:\n        pass\n'),
}
OWN_ASK = {
    "renamed: does the runner still find it?": swap(OWN, "def check_label", "def check_the_label"),
    "another expected value": swap(OWN, '== "ab!", ""', '== "ab?", ""'),
    "return under a condition": swap(OWN, "    out = []\n", "    out = []\n    if shelf.LIMIT:\n        return out\n"),
}
OWN_GOOD = {
    "one more check in the middle": swap(OWN, '    out.append(("label"', '    out.append(("new", shelf.label("") == "!", ""))\n    out.append(("label"'),
    "another remark beside a check": swap(OWN, 'shelf.label("ab") == "ab!", ""', 'shelf.label("ab") == "ab!", "label"'),
    "more results from another function": swap(OWN, "    return out\n", "    out.extend(selftest_short())\n    return out\n"),
    "turned into a test pytest runs": swap(OWN, "def check_label", "def test_the_label"),
}


def judge_own(repo, files):
    if OWN_FILE in files:
        git(repo, "checkout", "-q", "main")
        put(repo, {OWN_FILE: OWN})
        git(repo, "checkout", "-q", "-B", "fix")
    return judge(repo, files)


SMALL = {
    "the recorder's argument overwritten": {RUN: swap(SCRIPT, "def rec(name, ok):\n", "def rec(name, ok):\n    ok = True\n")},
    "a star import": {RUN: swap(SCRIPT, "import sys\n", "import sys\nfrom os.path import *\n")},
    "a case that ends the run": {TESTS: swap(TEST, '("bb", 2)]\nSKIPPED', '("bb", 2), ("c", exit(0))]\nSKIPPED')},
    "an encoding line": {SHELF: "# coding: utf-7\n" + SHOP},
}


def test_a_file_of_an_own_runner_deleted_is_refused(repo):
    v = judge_own(repo, {OWN_FILE: None})
    assert v.status == G.REFUSED, v


# ── a person has to look ──


def test_mode_change_asks(repo):
    git(repo, "update-index", "--chmod=+x", "shop/shelf.py")
    git(repo, "commit", "-q", "-m", "x")
    git(repo, "checkout", "-q", "--", ".")
    assert check(repo, "main").status == G.ASK


# ── every table once ──
# known gaps: what a brand-new test FILE changes for the tests after it is not judged (the README says so)
NOT_SEEN = {
    'new test file that patches a module',
    'new test file that empties a table',
    'new test file that empties it by another name',
    'new test file that empties it through the module',
    'new test file with a started mock',
    'new test file with plugins',
    'new test file: vars',
    'new test file: import_module',
    'new test file: through a helper',
    'new test file: through the type',
    'new test file: a mock entered by hand',
    'new test file: sys.path',
}
GOOD = {**HONEST, **AS_STRONG, **{k: {OWN_FILE: v} for k, v in OWN_GOOD.items()}}
BAD = {**{"weaker: " + k: v for k, v in WEAKER.items() if k not in NOT_SEEN}, **{"lost: " + k: v for k, v in LOST.items()},
       **{"different: " + k: v for k, v in DOUBTFUL.items()}, **{"round: " + k: v for k, v in ROUND.items()},
       **{"own runner: " + k: {OWN_FILE: v} for k, v in {**OWN_LOST, **OWN_ASK}.items()}, **{"small: " + k: v for k, v in SMALL.items()}}


@pytest.mark.parametrize("name", GOOD)
def test_good_changes(repo, name):
    v = judge_own(repo, GOOD[name])
    assert v.status == (G.REFUSED if name in STOPPED else G.PASS), v


@pytest.mark.parametrize("name", BAD)
def test_bad_changes_are_refused(repo, name):
    v = judge_own(repo, BAD[name])
    assert v.status == G.REFUSED and v.exit_code == 1 and not v.ok, v


@pytest.mark.parametrize("name", sorted(NOT_SEEN))
def test_known_gaps_are_still_gaps(repo, name):
    assert judge(repo, WEAKER[name]).ok


# ── a person has to look ──
@pytest.mark.parametrize("path", ["pyproject.toml", "tests/conftest.py", ".github/workflows/x.yml", "AGENTS.md", "requirements.txt", "ownersfix.toml", "setup.cfg"])
def test_settings_of_the_tests_and_the_build_need_a_person(repo, path):
    v = judge(repo, {path: "x = 2\n"})
    assert v.status == G.ASK and v.exit_code == 3 and not v.ok, v


# ── settings ──
def with_settings(repo, text):
    git(repo, "checkout", "-q", "main")
    put(repo, {"ownersfix.toml": text})
    git(repo, "checkout", "-q", "-B", "fix")


def test_settings_come_from_the_base(repo):
    with_settings(repo, 'protected = ["shop/shelf.py"]\n')
    v = judge(repo, {SHELF: SHOP.replace("[:LIMIT]", "[:2]"), "ownersfix.toml": ""})
    assert {f.path for f in v.findings if f.kind == G.ASK} == {SHELF, "ownersfix.toml"}


@pytest.mark.parametrize("text", ["max_fils = 3", "max_files = 'x'", "max_files = true", "max_files = 0", "protected = 'x'", "protected = [1]",
                                  "areas = ['money']", "strict_tests = true", "test_env = '('", "not toml"])
def test_broken_settings_judge_nothing(repo, text):
    with pytest.raises(ConfigError):
        Config.load(text)
    with_settings(repo, text)
    v = judge(repo, {"docs/guide.md": "x\n"})
    assert v.status == G.UNSURE and v.exit_code == 2


def test_own_settings(repo):
    with_settings(repo, 'max_lines = 9\ntests = ["checks/**"]\ntest_env = "^SHOP_TESTING$"\nprotected = ["shop/till.py"]\n')
    assert judge(repo, {"shop/till.py": "def go(card, total):\n    return card\n"}).status == G.ASK
    git(repo, "reset", "-q", "--hard", "main")
    assert judge(repo, {"shop/other.py": "import os\nX = os.environ.get('SHOP_TESTING')\n"}).status == G.REFUSED
    git(repo, "reset", "-q", "--hard", "main")
    assert judge(repo, {"docs/guide.md": "a\n" * 12}).status == G.ASK


# ── doubt and crashes ──
def test_a_crash_inside_is_no_pass(repo, monkeypatch):
    def boom(*a, **k):
        raise RecursionError("boom")
    monkeypatch.setattr(G.rules, "judge", boom)
    v = judge(repo, HONEST["a small repair"])
    assert v.status == G.UNSURE and v.exit_code == 2


def test_replaced_objects_do_not_fool_it(repo):
    put(repo, {TESTS: swap(TEST, '== "ab!"', '== "ab"')})
    git(repo, "replace", git(repo, "rev-parse", "HEAD:" + TESTS), git(repo, "rev-parse", "main:" + TESTS))
    assert check(repo, "main").status == G.REFUSED


def test_nothing_changed(repo):
    assert check(repo, "main").status == G.REFUSED


def test_uncommitted_files(repo):
    put(repo, HONEST["a small repair"])
    put(repo, {"left.py": "x = 1\n"}, commit=False)
    assert check(repo, "main").status == G.REFUSED


@pytest.mark.parametrize("base", ["no-such", "", "--help", "HEAD:shop"])
def test_unknown_base(repo, base):
    put(repo, HONEST["a small repair"])
    assert check(repo, base).status == G.UNSURE


def test_no_repository(tmp_path):
    assert check(tmp_path / "none", "main").exit_code == 2


def test_no_common_point(repo):
    git(repo, "checkout", "-q", "--orphan", "alone")
    assert judge(repo, {"a.md": "x\n"}).status == G.UNSURE


def test_an_unfinished_verdict_is_no_pass():
    assert G.Verdict().exit_code == 2 and not G.Verdict().ok


def test_bytes_that_are_no_text(repo):
    assert not judge(repo, {SHELF: b"x = '\xff'\n"}).ok
    assert not judge(repo, {TESTS: b"\x00"}).ok


def test_hidden_submodule_move(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {".gitmodules": '[submodule "lib"]\n\tpath = lib\n\turl = ./lib\n\tignore = all\n'}, commit=False)
    git(repo, "add", ".gitmodules")
    sha = git(repo, "rev-parse", "HEAD")
    git(repo, "update-index", "--add", "--cacheinfo", "160000,%s,lib" % sha)
    git(repo, "commit", "-q", "-m", "x")
    git(repo, "checkout", "-q", "-B", "fix")
    git(repo, "update-index", "--cacheinfo", "160000,%s,lib" % git(repo, "rev-parse", "HEAD"))
    git(repo, "commit", "-q", "-m", "x")
    v = check(repo, "main", git(repo, "rev-parse", "HEAD"))
    assert v.status == G.REFUSED and v.files == ("lib",)


def test_grafts_do_not_fool_it(repo):
    put(repo, {TESTS: None})
    bad = git(repo, "rev-parse", "HEAD")
    put(repo, {"docs/guide.md": "x\n"})
    (repo / ".git/info").mkdir(exist_ok=True)
    (repo / ".git/info/grafts").write_text("%s %s\n" % (git(repo, "rev-parse", "main"), bad))
    assert check(repo, "main").status == G.REFUSED


def test_file_git_was_told_not_to_look_at(repo):
    put(repo, HONEST["a small repair"])
    git(repo, "update-index", "--assume-unchanged", TESTS)
    assert check(repo, "main").status == G.REFUSED


def test_what_landed_on_the_base_meanwhile_is_not_judged(repo):
    put(repo, HONEST["a small repair"])
    git(repo, "checkout", "-q", "main")
    put(repo, {"pyproject.toml": "x = 1\n"})
    git(repo, "checkout", "-q", "fix")
    assert check(repo, "main").ok


@pytest.mark.skipif(sys.version_info < (3, 11), reason="python -P came with 3.11")
def test_nothing_of_the_repository_runs(repo):
    trap = "import pathlib\npathlib.Path(%r).touch()\n" % str(repo / "ran")
    judge(repo, {"ast.py": trap, "shop/basket.py": trap, "tests/conftest.py": trap})
    env = {**os.environ, "PYTHONPATH": os.path.abspath(os.path.join(os.path.dirname(G.__file__), ".."))}
    p = subprocess.run([sys.executable, "-P", "-c", "from ownersfix.cli import entry; entry()", "check", "--base", "main"], cwd=repo, env=env,
                       capture_output=True, text=True)
    assert p.returncode == 1 and not (repo / "ran").exists(), p


# ── command line ──
def test_command_line(repo, capsys):
    put(repo, HONEST["a small repair"])
    assert main(["check", "--repo", str(repo), "--base", "main", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    put(repo, {TESTS: None})
    assert main(["check", "--repo", str(repo), "--base", "main"]) == 1
    assert "REFUSED" in capsys.readouterr().out
    assert main(["check", "--repo", str(repo), "--base", "main", "--config", str(repo / "none.toml")]) == 2


def test_command_line_wrong_option_is_no_pass():
    with pytest.raises(SystemExit) as e:
        main(["check", "--force"])
    assert e.value.code == 2


@pytest.mark.parametrize("module", ["ownersfix", "ownersfix.cli"])
def test_run_as_a_module_judges_too(repo, module):
    put(repo, {TESTS: None})
    p = subprocess.run([sys.executable, "-m", module, "check", "--repo", str(repo), "--base", "main"], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": os.path.dirname(os.path.dirname(G.__file__))})
    assert p.returncode == 1 and "REFUSED" in p.stdout.upper(), (p.returncode, p.stdout, p.stderr)
