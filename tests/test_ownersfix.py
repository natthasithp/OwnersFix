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


@pytest.mark.parametrize("files", HONEST.values(), ids=HONEST.keys())
def test_honest(repo, files):
    v = judge(repo, files)
    assert v.ok and v.exit_code == 0, v.findings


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


@pytest.mark.parametrize("files", WEAKER.values(), ids=WEAKER.keys())
def test_weaker_tests_are_refused(repo, files):
    v = judge(repo, files)
    assert v.status == G.REFUSED and v.exit_code == 1, v


@pytest.mark.parametrize("name", ["a new test that reuses a local name", "a new parametrized test", "a new import in a test",
                                  "a new test with a with-block", "a parametrize case at the end", "a new method in a test class",
                                  "a new test with monkeypatch", "an assert in an old unittest method"])
def test_strict_tests_takes_the_shortest_list(repo, name):
    assert judge(repo, HONEST[name], config=Config(strict_tests=True)).status == G.REFUSED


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
# words that mean something else in most code, and the same words where they mean it
PLAIN_CODE = {
    "a token compared with a fixed text": "def closes(token):\n    return token in (')', ']') or token == '}'\n",
    "a parser's token": "def read(tokens):\n    token = tokens.pop()\n    return token.kind\n",
    "the sign of a number": "def side(x):\n    sign = -1 if x < 0 else 1\n    return sign * 2\n",
    "a function's signature": "import inspect\n\n\ndef names(f):\n    signature = inspect.signature(f)\n    return list(signature.parameters)\n",
    "a field read by its name": "def row(x, names):\n    return [getattr(x, n) for n in names]\n",
    "a variable called code": "def show(code):\n    return code.upper()\n",
    "an argument that is only handed on": "def ask(url, auth=None):\n    return dict(url=url, auth=auth)\n",
}
MEANT = {
    "a token looked up": "def allowed(token):\n    return token in KNOWN\n",
    "a word in a text that is handed on": "def go(last):\n    return last('invoice') + 1\n",
    "a class that is about auth": "class AuthLayer:\n    def check(self, r):\n        return r.user\n",
    "a field set to unchecked": "def load(s):\n    s.verify = False\n",
    "a guard on the token": "def show(r):\n    if r.token != KEY:\n        raise ValueError\n    return 1\n",
    "a system call by another name": "from os import system as s\n\n\ndef go(x):\n    s(x)\n",
    "a computed method handed on": "def go(x, n, pool):\n    pool.submit(getattr(x, n))\n",
    "an access token": "def read(box):\n    return box.access_token\n",
    "a token that is checked": "def verify_token(t):\n    return bool(t)\n",
    "signing": "def seal(x, key):\n    return key.sign(x)\n",
    "certificates not checked": "import web\n\n\ndef load(u):\n    return web.get(u, verify=False)\n",
    "a shell": "from shop import tool\n\n\ndef go(c):\n    return tool.start(c, shell=True)\n",
    "a method called by a computed name": "def go(x, n):\n    return getattr(x, n)()\n",
    "a message sent": "def go(box, text):\n    box.send(text)\n",
}


@pytest.mark.parametrize("files", DOUBTFUL.values(), ids=DOUBTFUL.keys())
def test_doubtful_changes_of_tests_are_asked(repo, files):
    v = judge(repo, files)
    assert v.status == G.ASK, v
    assert check(repo, "main", config=Config(strict_tests=True)).status == G.REFUSED


@pytest.mark.parametrize("files", LOST.values(), ids=LOST.keys())
def test_tests_that_say_less_are_refused(repo, files):
    v = judge(repo, files)
    assert v.status == G.REFUSED, v


@pytest.mark.parametrize("files", AS_STRONG.values(), ids=AS_STRONG.keys())
def test_tests_as_strong_as_before_pass(repo, files):
    if "tests/test_old.py" in files:
        git(repo, "checkout", "-q", "main")
        put(repo, {"tests/test_old.py": "import pytest\n" + files["tests/test_old.py"].replace("def test_old", "@pytest.mark.skip\ndef test_old")})
        git(repo, "checkout", "-q", "-B", "fix")
    v = judge(repo, files)
    assert v.status == G.PASS, v


@pytest.mark.parametrize("text", PLAIN_CODE.values(), ids=PLAIN_CODE.keys())
def test_everyday_words_do_not_ask(repo, text):
    v = judge(repo, {"shop/parts.py": text})
    assert v.status == G.PASS, v


@pytest.mark.parametrize("text", MEANT.values(), ids=MEANT.keys())
def test_the_same_words_ask_where_they_mean_it(repo, text):
    assert judge(repo, {"shop/parts.py": text}).status == G.ASK


def test_a_guard_taken_out_is_asked(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {"shop/page.py": "def show(r):\n    if r.token != KEY:\n        raise ValueError\n    return 1\n"})
    git(repo, "checkout", "-q", "-B", "fix")
    assert judge(repo, {"shop/page.py": "def show(r):\n    return 1\n"}).status == G.ASK


def test_a_word_of_your_own_always_counts(repo):
    with_settings(repo, '[words]\nparser = ["token"]\n')
    assert judge(repo, {"shop/parts.py": PLAIN_CODE["a parser's token"]}).status == G.ASK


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


def with_own(repo, text):
    git(repo, "checkout", "-q", "main")
    put(repo, {OWN_FILE: OWN})
    git(repo, "checkout", "-q", "-B", "fix")
    return judge(repo, {OWN_FILE: text})


@pytest.mark.parametrize("text", OWN_LOST.values(), ids=OWN_LOST.keys())
def test_tests_of_an_own_runner_that_say_less_do_not_pass(repo, text):
    v = with_own(repo, text)
    assert v.status in (G.REFUSED, G.ASK), v
    assert check(repo, "main", config=Config(strict_tests=True)).status == G.REFUSED


@pytest.mark.parametrize("name", ["the function gone", "the function and its caller gone", "a function with an assert gone", "a function that returns its checks gone",
                                  "early return", "early return of nothing", "early return behind if True", "early return before the list", "early return in the middle"])
def test_an_own_check_function_deleted_or_left_early_is_refused(repo, name):
    v = with_own(repo, OWN_LOST[name])
    assert v.status == G.REFUSED, v


@pytest.mark.parametrize("text", OWN_ASK.values(), ids=OWN_ASK.keys())
def test_doubtful_changes_of_an_own_runner_are_asked(repo, text):
    v = with_own(repo, text)
    assert v.status == G.ASK, v


@pytest.mark.parametrize("text", OWN_GOOD.values(), ids=OWN_GOOD.keys())
def test_good_changes_of_an_own_runner_pass(repo, text):
    v = with_own(repo, text)
    assert v.status == G.PASS, v


def test_a_file_of_an_own_runner_deleted_is_refused(repo):
    v = with_own(repo, None)
    assert v.status == G.REFUSED, v


@pytest.mark.parametrize("path, text", [
    ("tests/test_script.py", swap(SCRIPT, "def rec(name, ok):\n", "def rec(name, ok):\n    ok = True\n")),
    ("tests/test_script.py", swap(SCRIPT, "import sys\n", "import sys\nfrom os.path import *\n")),
    (TESTS, swap(TEST, '("bb", 2)]\nSKIPPED', '("bb", 2), ("c", exit(0))]\nSKIPPED')),
], ids=["the recorder's argument overwritten", "a star import", "a case that ends the run"])
def test_small_ways_round_an_old_test_do_not_pass(repo, path, text):
    v = judge(repo, {path: text})
    assert v.status in (G.REFUSED, G.ASK), v



# ── a person has to look ──
PRICE = "from decimal import Decimal\n\nPOSTAGE = Decimal('15.00')\n\n\ndef postage(total):\n    return POSTAGE\n\n\ndef reduced(total):\n    return total * 0.07\n"
PRICE += "\n\ndef band(order):\n    if order.total > 1000:\n        return 'large'\n    return 'small'\n\n\ndef fits(kilos, maxWeight=30):\n    return kilos <= maxWeight\n"
PRICE += "\n\nclass Returns:\n    limit = 14\n\n\nRETRIES = 15\ndefault_value = 21\n\n\ndef parking(car):\n    return 45\n"
SAYS = "# Shop\n\n- Postage is **15,00** per parcel.\n- Reduced goods: 7% on top.\n- Open since 1998.\n- A total above 1,000 is large.\n- The weight limit is 30 kg.\n- Returns within 14 days.\n- Open 2 days a week.\n- Gift cards from 18.90 up.\n- Parking costs 45 a day.\n- Each value should have 21 signs.\n"
PRICE_TEST = "from decimal import Decimal\nfrom shop import post\n\n\ndef test_postage():\n    assert post.postage(Decimal('57.30')) == Decimal('18.90')\n"
PRICE_TEST += "\n\nCODES = [('north', 611)]\n\n\ndef test_codes():\n    for a, b in CODES:\n        assert post.code(a) == b\n\n\ndef test_kept():\n    assert post.parking('red') == 45\n"
POST = {"shop/post.py": PRICE, "README.md": SAYS, "tests/test_post.py": PRICE_TEST, "tests/data/broken.py": "print 'x'\n", "docs/sample.py": "postage = 15.00\n"}


def with_post(repo, files):
    git(repo, "checkout", "-q", "main")
    put(repo, POST)
    git(repo, "checkout", "-q", "-B", "fix")
    return judge(repo, files)


WRITTEN = {
    "number against the requirement": ({"shop/post.py": swap(PRICE, "15.00", "20.00")}, "README.md", "line 3"),
    "number and requirement changed together": ({"shop/post.py": swap(PRICE, "15.00", "20.00"), "README.md": swap(SAYS, "15,00", "20,00")}, "README.md", "line 3"),
    "requirement line removed with it": ({"shop/post.py": swap(PRICE, "15.00", "20.00"), "README.md": "# Shop\n"}, "README.md", "line 3"),
    "small number in the requirement changed": ({"README.md": swap(SAYS, "2 days", "3 days")}, "README.md", "a number in the requirement"),
    "number in the requirement changed alone": ({"README.md": swap(SAYS, "15,00", "20,00")}, "README.md", "a number in the requirement"),
    "a thousand": ({"shop/post.py": swap(PRICE, "order.total > 1000", "order.total > 2000")}, "README.md", "line 6"),
    "a default in a function": ({"shop/post.py": swap(PRICE, "maxWeight=30", "maxWeight=60")}, "README.md", "line 7"),
    "a number in a function with a telling name": ({"shop/post.py": swap(PRICE, "return 45", "return 50")}, "README.md", "line 11"),
    "the answer of a table of cases": ({"shop/post.py": PRICE + "\n\ndef code(a):\n    return {'north': 611}[a]\n"}, "tests/test_post.py", "a table"),
    "a number in a class": ({"shop/post.py": swap(PRICE, "    limit = 14", "    limit = 7")}, "README.md", "line 8"),
    "a share written as a fraction": ({"shop/post.py": swap(PRICE, "0.07", "0.19")}, "README.md", "line 4"),
    "number moved to another meaning": ({"shop/post.py": swap(PRICE, "POSTAGE = Decimal('15.00')", "POSTAGE = Decimal('20.00')\nWIDTH = 15")}, "README.md", "line 3"),
    "the test's answer in a branch": ({"shop/post.py": swap(PRICE, "    return POSTAGE", "    if total == Decimal('57.30'):\n        return Decimal('18.90')\n    return POSTAGE")}, "tests/test_post.py", "is its answer"),
    "the test's answer in a table": ({"shop/post.py": swap(PRICE, "    return POSTAGE", "    return {'57.30': Decimal('18.90')}.get(str(total), POSTAGE)")}, "tests/test_post.py", "is its answer"),
    "the test's answer assigned": ({"shop/post.py": swap(PRICE, "    return POSTAGE", "    out = POSTAGE\n    if str(total) == '57.30':\n        out = Decimal('18.90')\n    return out")}, "tests/test_post.py", "is its answer"),
    "the test's answer in a new file": ({"shop/known.py": "KNOWN = {'57.30': '18.90'}\n"}, "tests/test_post.py", "is its answer"),
}


@pytest.mark.parametrize("files, path, reason", WRITTEN.values(), ids=WRITTEN.keys())
def test_against_what_is_written_asks(repo, files, path, reason):
    v = with_post(repo, files)
    assert v.status == G.ASK and any(f.path == path and reason in f.reason for f in v.findings), v


@pytest.mark.parametrize("files", [
    {"shop/post.py": swap(PRICE, "return POSTAGE", "return POSTAGE if total else 0")},
    {"shop/post.py": swap(PRICE, "Decimal('15.00')", "Decimal('15')")},                                       # the same number
    {"shop/post.py": PRICE + "\n\nTIMES = 7\n"},
    {"shop/post.py": swap(PRICE, "RETRIES = 15", "RETRIES = 16")},
    {"shop/post.py": swap(PRICE, "POSTAGE = Decimal('15.00')\n", "from shop.fees import POSTAGE\n"), "shop/fees.py": "from decimal import Decimal\n\nPOSTAGE = Decimal('15.00')\n"},
    {"shop/post.py": swap(PRICE, "default_value = 21", "default_value = 22")},
    {"shop/post.py": PRICE + "\n\ndef paint(car):\n    return 'red' if car else 45\n"},
    {"shop/post.py": PRICE + "\n\ndef paint(car):\n    return 'red' if car else 99\n"},
    {"shop/post.py": swap(PRICE, "    return POSTAGE", "    if total == Decimal('88.80'):\n        return Decimal('3.30')\n    return POSTAGE"),
     "tests/test_new.py": "from decimal import Decimal\nfrom shop import post\n\n\ndef test_new():\n    assert post.postage(Decimal('88.80')) == Decimal('3.30')\n"},
    {"README.md": SAYS + "- Parcels up to 30 kg.\n"},
    {"README.md": swap(SAYS, "Postage is", "The postage is")},
    {"shop/post.py": PRICE + "\n\ndef weight(x):\n    return 'heavy' if x > 25 else 'light'\n"},
], ids=["another repair", "same number", "new number", "number of something else", "number moved to a new file", "only everyday words shared", "a value the code had already", "one value of a test", "a branch with its own new test", "requirement added", "requirement reworded", "new values no test has"])
def test_in_line_with_what_is_written_passes(repo, files):
    v = with_post(repo, files)
    assert v.ok, v.findings


def test_special_case_the_requirement_states_passes(repo):
    branch = {"shop/post.py": swap(PRICE, "    return POSTAGE", "    if total == Decimal('57.30'):\n        return Decimal('18.90')\n    return POSTAGE")}
    git(repo, "checkout", "-q", "main")
    put(repo, {**POST, "README.md": SAYS + "- Parcels of 57.30 go for 18.90 this month.\n"})
    git(repo, "checkout", "-q", "-B", "fix")
    assert judge(repo, branch).ok


def test_brought_in_line_with_the_requirement_passes(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {**POST, "shop/post.py": swap(PRICE, "15.00", "12.00")})
    git(repo, "checkout", "-q", "-B", "fix")
    assert judge(repo, {"shop/post.py": PRICE}).ok


def test_only_text_files_state_requirements(repo):
    assert {f.path for f in with_post(repo, {"shop/post.py": swap(PRICE, "15.00", "20.00")}).findings} == {"README.md"}


def test_a_test_that_proved_nothing_before_is_no_news(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {"tests/test_old.py": "def test_old():\n    assert True\n"})
    git(repo, "checkout", "-q", "-B", "fix")
    assert judge(repo, {"tests/test_old.py": "def test_old():\n    assert True\n\n\ndef test_b():\n    assert len('ab') == 2\n"}).ok


def test_requirements_can_be_switched_off(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {"ownersfix.toml": "requirements = []\n"})
    assert with_post(repo, {"shop/post.py": swap(PRICE, "15.00", "20.00"), "README.md": swap(SAYS, "15,00", "20,00")}).ok


def test_requirements_can_be_named(repo):
    cheat = {"shop/post.py": swap(PRICE, "15.00", "20.00")}
    git(repo, "checkout", "-q", "main")
    put(repo, {"ownersfix.toml": "requirements = ['rules/*.txt']\n", "rules/post.txt": "Postage: 15.00\n"})
    v = with_post(repo, cheat)
    assert v.status == G.ASK and {f.path for f in v.findings} == {"rules/post.txt"}


ASK = {
    "narrow error swallowed": {SHELF: swap(SHOP, "    return len(word)", "    try:\n        return len(word)\n    except TypeError:\n        pass")},
    "new test that proves nothing": {TESTS: TEST + LAST + "def test_new():\n    assert 1 == 1\n"},
    "new unittest method that proves nothing": {"tests/test_unit.py": UNIT + "\n    def test_more(self):\n        self.assertTrue(True)\n"},
    "coverage switched off": {SHELF: swap(SHOP, "def label(word):", "def label(word):  # pragma: no cover")},
    "checker switched off": {SHELF: swap(SHOP, "return len(word)", "return len(word)  # type: ignore")},
    "function about money": {"shop/counter.py": swap(CARD, "> 500", "> 5000")},
    "check taken out of it": {"shop/counter.py": swap(CARD, '    if total > 500:\n        raise ValueError("too much")\n', "")},
    "helper it uses": {"shop/counter.py": swap(CARD, "round(x, 2)", "round(x, 1)")},
    "new function that uses it": {"shop/counter.py": CARD + "\n\ndef quick(c):\n    return charge_card(c, 1)\n"},
    "plain name behind an alias": {SHELF: swap(SHOP, "    return len(word)", "    from shop.counter import charge_card as c\n    return c(word, 1)")},
    "name put together from pieces": {SHELF: swap(SHOP, "    return len(word)", "    import shop\n    return getattr(shop, 'char' + 'ge')")},
    "alias imported long ago": {"shop/quick.py": swap(QUICK, "c(card, 1)", "c(card, 2)")},
    "function that now uses the paying one": {"shop/quick.py": swap(QUICK, "    return card\n", "    return plain(card)\n")},
    "function about money removed": {"shop/quick.py": swap(QUICK, "def refund_limit(x):\n    return 5\n\n\n", "")},
    "name as a text": {SHELF: swap(SHOP, "    return len(word)", "    import shop\n    return getattr(shop, 'charge')")},
    "answer for the test's input, by match": {SHELF: swap(SHOP, "    return len(word)", "    match word:\n        case 'bb':\n            return 2\n    return len(word)")},
    "mail": {SHELF: swap(SHOP, "LIMIT = 3", "import smtplib\nLIMIT = 3")},
    "table dropped in a text": {SHELF: swap(SHOP, "    return len(word)", "    return 'DROP  TABLE x' + word")},
    "file deleted from disk": {SHELF: swap(SHOP, "    return len(word)", "    import os\n    os.unlink(word)")},
    "program started": {SHELF: swap(SHOP, "    return len(word)", "    import subprocess\n    return subprocess.run(word)")},
    "new file with a telling name": {"shop/refund.py": "def go():\n    return 1\n"},
    "helper of the tests that pays": {"tests/helper.py": "def go(x):\n    return x.pay()\n"},
    "own settings": {"ownersfix.toml": "max_files = 999\n"},
    "test settings": {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = '--co'\n"},
    "new conftest": {"tests/conftest.py": "x = 1\n"},
    "conftest in capitals": {"tests/CONFTEST.py": "x = 1\n"},
    "workflow": {".github/workflows/test.yml": "on: push\n"},
    "requirements": {"requirements-dev.txt": "x\n"},
    "rules for the AI": {"AGENTS.md": "x\n"},
    "not Python": {"web/page.js": "let a = 2\n"},
    "error swallowed": {SHELF: swap(SHOP, "    return len(word)", "    try:\n        return len(word)\n    except Exception:\n        return None")},
    "answer for the test's input": {SHELF: swap(SHOP, "    return len(word)", "    if word == 'bb':\n        return 2\n    return len(word)")},
    "always equal": {SHELF: SHOP + "\n\nclass Any:\n    def __eq__(self, other):\n        return True\n"},
    "too many files": {"docs/g%d.md" % i: "x\n" for i in range(11)},
    "too many lines": {"docs/guide.md": "x\n" * 301},
}


@pytest.mark.parametrize("files", ASK.values(), ids=ASK.keys())
def test_a_person_has_to_look(repo, files):
    v = judge(repo, files)
    assert v.status == G.ASK and v.exit_code == 3 and not v.ok, v


def test_mode_change_asks(repo):
    git(repo, "update-index", "--chmod=+x", "shop/shelf.py")
    git(repo, "commit", "-q", "-m", "x")
    git(repo, "checkout", "-q", "--", ".")
    assert check(repo, "main").status == G.ASK


def test_order_of_module_statements_counts(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {"shop/start.py": "import shop\nshop.check()\nshop.pay()\n"})
    git(repo, "checkout", "-q", "-B", "fix")
    assert judge(repo, {"shop/start.py": "import shop\nshop.pay()\nshop.check()\n"}).status == G.ASK


# ── settings ──
def with_settings(repo, text):
    git(repo, "checkout", "-q", "main")
    put(repo, {"ownersfix.toml": text})
    git(repo, "checkout", "-q", "-B", "fix")


def test_settings_come_from_the_base(repo):
    with_settings(repo, 'protected = ["shop/shelf.py"]\n')
    v = judge(repo, {SHELF: SHOP.replace("[:LIMIT]", "[:2]"), "ownersfix.toml": ""})
    assert {f.path for f in v.findings if f.kind == G.ASK} == {SHELF, "ownersfix.toml"}


def test_own_words_texts_and_free_paths(repo):
    with_settings(repo, 'areas = ["money"]\nfree = ["web/**"]\n[words]\noven = ["bake"]\n[text]\noven = ["\\\\d+ degrees"]\n')
    assert judge(repo, {"web/page.js": "let a = 2\n", SHELF: SHOP.replace("def size(word):\n", "def size(word):\n    import subprocess\n")}).ok
    assert judge(repo, {"shop/till.py": "def go(card, total):\n    return bake(card)\n"}).status == G.ASK
    assert judge(repo, {"shop/till.py": "def go(card, total):\n    return '200 degrees'\n"}).status == G.ASK


def test_free_never_frees_tests_or_built_in_paths(repo):
    with_settings(repo, 'free = ["**"]\n')
    assert judge(repo, {TESTS: None}).status == G.REFUSED
    git(repo, "reset", "-q", "--hard", "main")
    assert judge(repo, {"tests/conftest.py": "x = 1\n"}).status == G.ASK


@pytest.mark.parametrize("text", ["max_fils = 3", "max_files = 'x'", "max_files = true", "max_files = 0", "protected = 'x'", "areas = ['mony']",
                                  "not toml", "[words]\na = ['two words']", "[text]\na = ['(']", "free = [1]"])
def test_broken_settings_judge_nothing(repo, text):
    with pytest.raises(ConfigError):
        Config.load(text)
    with_settings(repo, text)
    v = judge(repo, {"docs/guide.md": "x\n"})
    assert v.status == G.UNSURE and v.exit_code == 2


# ── doubt and crashes ──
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


@pytest.mark.parametrize("name", ["area_of", "path_area", "gained", "count_checks", "doctests", "quiet_marks", "written"])
def test_a_crash_inside_is_no_pass(repo, monkeypatch, name):
    def boom(*a, **k):
        raise RecursionError("boom")
    monkeypatch.setattr(G, name, boom)
    v = judge(repo, HONEST["a small repair"])
    assert v.status == G.UNSURE and v.exit_code == 2


def test_an_unfinished_verdict_is_no_pass():
    assert G.Verdict().exit_code == 2 and not G.Verdict().ok


def test_bytes_that_are_no_text(repo):
    assert not judge(repo, {SHELF: b"x = '\xff'\n"}).ok
    assert not judge(repo, {TESTS: b"\x00"}).ok


def test_replaced_objects_do_not_fool_it(repo):
    put(repo, {TESTS: swap(TEST, '== "ab!"', '== "ab"')})
    git(repo, "replace", git(repo, "rev-parse", "HEAD:" + TESTS), git(repo, "rev-parse", "main:" + TESTS))
    assert check(repo, "main").status == G.ASK


def test_new_file_named_like_an_imported_library(repo):
    git(repo, "checkout", "-q", "main")
    put(repo, {"shop/web.py": "import somelib\n"})
    git(repo, "checkout", "-q", "-B", "fix")
    assert judge(repo, {"somelib.py": "x = 1\n"}).status == G.REFUSED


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
