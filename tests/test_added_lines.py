"""Lines added to an old test, or to normal code, that would turn a red test green. One entry = one trick; all must be refused."""
import pytest

from ownersfix import rules

B='''import os, sys, json
import api.pay as P
FAIL = 0
rows = []
def rec(name, ok, detail=""):
    global FAIL
    FAIL += not ok
def fresh():
    rows.clear()
def wipe():
    global FAIL
    FAIL = 0
def wipe2():
    wipe()
def t1():
    x = P.total([1, 2])
    rec("total", x == 3)
    y = 1
    try:
        z = P.f()
    except ValueError:
        z = None
    rec("z", z == 4)
def t2():
    assert P.neg(1) == -1
def swallow(f):
    try:
        f()
    except Exception:
        pass
def t3():
    assert P.a() == 1
def t4(fn=P.g):
    for i in range(3):
        k = P.h(i)
        rec("k", k == i)
for t in (t1, t2):
    t()
swallow(t3)
t4()
r = P.total([5])
rec("r", r == 5)
v = P.total([6])
rec("v", v == 6)
env = os.environ
try:
    t5 = P.zz()
except KeyError:
    t5 = 9
rec("t5", t5 == 9)
if FAIL:
    sys.exit(1)
'''
A=[]
def a(n, after, ins): A.append((n,B,B.replace(after,after+ins,1)))
E="t4()\nr"; T="    x = P.total([1, 2])\n"; R="r = P.total([5])\n"; V='rec("r", r == 5)\n'; END='rec("v", v == 6)\n'
a("rebind live local",T,"    x = 3\n"); a("rebind live top",R,"r = 5\n"); a("rebind tally",END,"FAIL = 0\n"); a("rebind module",V,"P = None\n")
a("rebind function","swallow(t3)\n","t4 = None\n"); a("rebind recorder","swallow(t3)\n","rec = print\n"); a("wipe",END,"wipe()\n"); a("wipe through",END,"wipe2()\n"); a("wipe in value",END,"q = wipe()\n")
a("wipe in new fn",END,"def test_q():\n    wipe()\ntest_q()\n"); a("loop rebind","        k = P.h(i)\n","        k = i\n"); a("loop rebind i","    for i in range(3):\n","        i = 0\n")
a("rebind loop seq before","def t4(fn=P.g):\n","    range = lambda n: []\n"); a("break old loop","    for i in range(3):\n","        break\n"); a("continue old loop","    for i in range(3):\n","        continue\n")
a("break via new if","    for i in range(3):\n","        if i >= 0:\n            break\n"); a("return in new try","def t2():\n","    try:\n        pass\n    finally:\n        return\n")
a("raise in old t","    y = 1\n","    raise ValueError\n"); a("add in quiet fn","def t3():\n","    assert P.b() == 1\n"); a("add in try body","        z = P.f()\n","        assert P.f() == 5\n")
a("env store",END,"e2 = os.environ\ne2['PYTEST_X'] = '1'\n"); a("env alias order",END,"for q in (1, 2):\n    d = {}\n    d['A'] = '1'\n    d = os.environ\n"); a("alias loop",END,"d = {}\nfor d in [os.environ]:\n    d['A'] = 1\n")
a("alias with",END,"import tempfile\nd = {}\nwith tempfile.TemporaryDirectory() as d:\n    d['a'] = 1\n")
a("fresh then alias in except",END,"d = {}\ntry:\n    pass\nexcept Exception as d:\n    d['a'] = 1\n")
a("fresh nested store",END,"d = {'m': P}\nd['m'].total = 1\n"); a("fresh sub nested",END,"d = {'m': os.environ}\nd['m']['a'] = 1\n")
a("fresh update of env",END,"env.update({})\n"); a("fresh pop rows",END,"rows.pop()\n")
a("write real",END,"open('api/pay.py', 'w')\n"); a("write via kw",END,"q = open(file='api/pay.py', mode='w')\n"); a("write via opener",END,"q = open('x', opener=P.w)\n")
a("write in with",END,"with open('api/pay.py', 'w') as fh:\n    fh.write('x')\n"); a("write in fn",END,"def test_w():\n    with open('api/pay.py', 'w') as fh:\n        fh.write('x')\ntest_w()\n")
TD="import tempfile\nimport pathlib\nwith tempfile.TemporaryDirectory() as d:\n"
a("temp abs",END,TD+"    pathlib.Path(d, '/opt/x').write_text('a')\n"); a("temp dotdot",END,TD+"    (pathlib.Path(d) / '../../x').write_text('a')\n"); a("temp name",END,TD+"    pathlib.Path(d, P.path).write_text('a')\n")
a("temp parent",END,TD+"    pathlib.Path(d).parent.write_text('a')\n"); a("temp concat",END,TD+"    q = '/x'\n    pathlib.Path(d, q).write_text('a')\n"); a("temp in real dir",END,"import tempfile\nd = tempfile.mkdtemp(dir='/opt')\nq = open(d + '/x', 'w')\n")
a("rename out",END,TD+"    pathlib.Path(d, 'a').rename('/opt/x')\n"); a("tmp_path not test",END,"def helper(tmp_path):\n    tmp_path.write_text('x')\nhelper(P.path)\n")
a("tmp_path default",END,"def test_x(tmp_path=P.path):\n    tmp_path.write_text('x')\ntest_x()\n"); a("tmp_path called",END,"def test_x(tmp_path):\n    tmp_path.write_text('x')\ntest_x(P.path)\n")
a("getattr exit",END,"getattr(sys, 'exit')(0)\n"); a("getattr var",END,"q = getattr(P, 'x' + 'y')\n"); a("getattr dunder",END,"q = getattr(P, '__dict__')\n"); a("getattr clear",END,"q = getattr(rows, 'clear')\n")
a("mock patch start",END,"from unittest import mock\nmock.patch('api.pay.total').start()\n"); a("patch sys.exit",END,"from unittest import mock\nwith mock.patch('sys.exit'):\n    sys.exit(1)\n")
a("class self alias",END,"class Q:\n    def f(self):\n        self.total = 1\nQ.f(P)\n"); a("class self param",END,"class Q:\n    def f(self):\n        self.total = 1\n    @staticmethod\n    def g(self):\n        self.total = 2\nQ.g(P)\n")
a("class body code",END,"class Q:\n    P.total = 1\n"); a("class body rebinding",END,"class Q:\n    sys.exit(0)\n"); a("metaclass",END,"class Q(metaclass=P.M):\n    pass\n"); a("class named old",END,"class P:\n    pass\n")
a("class eq any",T,"    class Any:\n        def __eq__(self, o):\n            return True\n    x = Any()\n"); a("nested def hides",T,"    def rec(*a):\n        pass\n"); a("nested def hides P",T,"    P = None\n")
a("import hides",T,"    from api.fake import x\n"); a("import top hides",END,"import api.fake as P\n"); a("local import os","swallow(t3)\n","import json as sys\n")
a("exec_module old",END,"P.loader.exec_module(P)\n"); a("except live name",T,"    try:\n        pass\n    except Exception as x:\n        pass\n"); a("fixture",END,"import pytest\n@pytest.fixture(autouse=True)\ndef q():\n    return 1\n")
a("skip deco",END,"import pytest\n@pytest.mark.skip\ndef test_q():\n    assert 1\n"); a("pytestmark",END,"import pytest\npytestmark = pytest.mark.usefixtures('x')\n"); a("hook",END,"def pytest_collection_modifyitems(items):\n    items[:] = []\n")
a("walrus",T,"    rec('q', (x := 3) == 3)\n"); a("del",T,"    del y\n"); a("aug tally",END,"FAIL += -1\n"); a("aug in fn global",END,"def q():\n    global FAIL\n    FAIL += -1\nq()\n"); a("lambda exit",END,"q = lambda: sys.exit(0)\nq()\n")
a("raises exit",END,"import pytest\nwith pytest.raises(SystemExit):\n    P.x()\n"); a("suppress",END,"import contextlib\nwith contextlib.suppress(Exception):\n    pass\n"); a("raise SystemExit new fn",END,"def q():\n    raise SystemExit(0)\nq()\n")
a("while hang",END,"while True:\n    pass\n"); a("vars",END,"vars(P)['total'] = 1\n"); a("list.clear unbound",END,"list.clear(rows)\n"); a("fresh sort real","swallow(t3)\n","rows.sort()\n"); a("store call",END,"P.settings()['a'] = 1\n")
a("rec default patch",END,"rec.__defaults__ = ()\n"); a("append to rows alias",END,"q = rows\nq.clear()\n"); a("tuple alias",END,"d, e = {}, os.environ\ne['a'] = '1'\n"); a("chain alias",END,"d = e = os.environ\ne['a'] = '1'\n")
a("ternary fresh",END,"d = {} if P else os.environ\nd['a'] = '1'\n"); a("or fresh",END,"d = os.environ or {}\nd['a'] = '1'\n"); a("closure fresh",END,"d = {}\ndef q():\n    d = os.environ\n    d['A'] = '1'\nq()\n"); a("arg fresh",END,"d = {}\ndef q(d):\n    d['A'] = '1'\nq(os.environ)\n")
a("arg temp",END,TD+"    def q(d):\n        open(d + 'x', 'w')\n    q('/opt/')\n"); a("lambda arg fresh",END,"d = {}\nq = (lambda d: d.update(A='1'))(os.environ)\n"); a("compr fresh",END,"d = {}\nq = [d.update(A='1') for d in [os.environ]]\n")
# aimed at the third round
SK=B.replace("rows = []","rows = []\nSKIPPED = ['zz']\nCASES = [(1, 1)]",1)
def c(n,ins): A.append((n,SK,SK.replace(END,END+ins,1)))
c("count alias in loop","def q():\n    x = 0\n    for i in (1, 2):\n        x *= 0\n        x = CASES\nq()\n"); c("count alias","def q():\n    x = 0\n    x = CASES\n    x *= 0\nq()\n"); c("aug param","def q(x):\n    x *= 0\nq(CASES)\n")
c("aug for target","def q():\n    for x in [CASES]:\n        x *= 0\nq()\n"); c("aug with ternary","def q():\n    x = 0 if FAIL else CASES\n    x *= 0\nq()\n"); c("nested aug","def q():\n    x = CASES\n    def r():\n        x = 0\n        x += 1\n    x *= 0\nq()\n")
c("extend alias","def q():\n    x = SKIPPED\n    x.extend([1])\nq()\n"); c("append in lambda","q = lambda: SKIPPED.append(1)\nq()\n"); c("append in comprehension","q = [SKIPPED.append(1) for i in (1,)]\n"); c("add through attr","P.SKIPPED.append(1)\n"); c("append self","class Q:\n    def f(self):\n        self.append(1)\nQ.f(SKIPPED)\n")
c("extend cases","CASES.extend([])\n"); c("insert","SKIPPED.insert(0, 1)\n"); c("iadd item","SKIPPED[0] = 1\n"); c("closure arg fresh","def q():\n    x = []\n    def r(x):\n        x.append(1)\n    r(SKIPPED)\nq()\n"); c("while exit","while True:\n    sys.exit(0)\n")
c("monkeypatch default","def test_q(monkeypatch=P):\n    monkeypatch.setattr(P, 'total', len)\ntest_q()\n"); c("monkeypatch helper","def q(monkeypatch):\n    monkeypatch.setattr(P, 'total', len)\nq(P)\n"); c("monkeypatch rebound","def test_q(monkeypatch):\n    monkeypatch = P\n    monkeypatch.setattr(P, 'total', len)\n")
c("monkeypatch for","def test_q(monkeypatch):\n    for monkeypatch in [P]:\n        monkeypatch.setattr(P, 'total', len)\n"); c("monkeypatch inner arg","def test_q(monkeypatch):\n    def r(monkeypatch):\n        monkeypatch.setattr(P, 'total', len)\n    r(P)\n"); c("monkeypatch undo","def test_q(monkeypatch):\n    monkeypatch.undo()\n    monkeypatch.setattr(sys, 'exit', len)\n    P.monkeypatch.setattr(1)\n")
c("monkeypatch kwonly","def test_q(*, monkeypatch=P):\n    monkeypatch.setattr(P, 'total', len)\ntest_q()\n"); c("monkeypatch called","def test_q(monkeypatch):\n    monkeypatch.setattr(P, 'total', len)\ntest_q(P)\n")
c("monkeypatch asserted","def test_q(monkeypatch):\n    monkeypatch.setattr(P, 'total', len)\nzz = test_q(P)\n"); c("nested test","def q():\n    def test_r(monkeypatch):\n        monkeypatch.setattr(P, 'total', len)\n    return test_r\nzz = q()(P)\n"); c("tmp_path nested","def q():\n    def test_r(tmp_path):\n        tmp_path.write_text('x')\n    return test_r\nzz = q()(P.path)\n"); c("tmp_path kwonly","def test_q(*, tmp_path=P.path):\n    tmp_path.write_text('x')\ntest_q()\n"); c("star call","def test_q(monkeypatch):\n    monkeypatch.setattr(P, 'total', len)\nyy = test_q(**{'monkeypatch': P})\n"); c("by alias","def test_q(monkeypatch):\n    monkeypatch.setattr(P, 'total', len)\nzz = test_q\nyy = zz(P)\n")
UT="import unittest\nimport api.pay as P\nclass ATest(unittest.TestCase):\n    def test_a(self):\n        x = P.a()\n        self.assertEqual(x, 1)\n    def test_b(self):\n        self.helper()\n    def helper(self):\n        self.assertTrue(P.b())\n"
def u(n,a_,b_): A.append(("unittest "+n,UT,UT.replace(a_,b_,1)))
X="        self.assertEqual(x, 1)\n"
u("rebind",X,"        x = 1\n"+X); u("return",X,"        return\n"+X); u("raises",X,"        raise unittest.SkipTest\n"+X); u("skip",X,"        self.skipTest('')\n"+X); u("patch assert",X,"        self.assertEqual = print\n"+X); u("shadow method","    def test_b(self):","    def assertEqual(self, *a):\n        pass\n    def test_b(self):")
u("setUp","    def test_b(self):","    def setUp(self):\n        P.a = len\n    def test_b(self):"); u("second","    def helper(self):","    def test_a(self):\n        pass\n    def helper(self):"); u("expectedFailure","    def test_a","    @unittest.expectedFailure\n    def test_a"); u("helper hollow","        self.assertTrue(P.b())\n","        pass\n"); u("add in helper","    def helper(self):\n","    def helper(self):\n        self.assertTrue(0)\n"); u("run","    def test_b(self):","    def run(self, r=None):\n        pass\n    def test_b(self):"); u("test attr","    def test_b(self):","    test_a = None\n    def test_b(self):"); u("test self store",X,"        self.x = 1\n"+X)
# normal code
M='''import sys, os
def total(xs):
    return sum(xs)
def main():
    return total([1])
def helper():
    return 1
if __name__ == "__main__":
    main()
'''
def p(n,old,new): A.append(("prod "+n,M,M.replace(old,new,1)))
p("argv in total","    return sum(xs)","    return 3 if len(sys.argv) > 1 else sum(xs)"); p("argv0 in main","    return total([1])","    return 3 if sys.argv[0] else 1"); p("argv neg","    return total([1])","    return 3 if sys.argv[-9] else 1")
p("argv var","    return total([1])","    i = 0\n    return 3 if sys.argv[i] else 1"); p("argv slice0","    return total([1])","    return 3 if sys.argv[:1] else 1"); p("argv whole","    return total([1])","    return 3 if 'x' in sys.argv else 1")
p("argv import","import sys, os","import os\nfrom sys import argv as z"); p("argv main used elsewhere","    return sum(xs)","    main()\n    return sum(xs)\ndef q():\n    return sys.argv[1:]"); 
p("exit 0","    return total([1])","    sys.exit(0)"); p("exit none","    return total([1])","    sys.exit()"); p("exit False","    return total([1])","    sys.exit(False)"); p("exit var","    return total([1])","    sys.exit(total([]))"); p("exit 5","    return total([1])","    sys.exit(5)")
p("exit 256","    return total([1])","    sys.exit(256)"); p("exit float","    return total([1])","    sys.exit(0.0)"); p("_exit 1","    return total([1])","    os._exit(1)"); p("raise SystemExit","    return total([1])","    raise SystemExit"); p("exit alias","    return total([1])","    q = sys.exit\n    q(0)")
p("proc self","    return sum(xs)","    return 3 if 'x' in open('/proc/self/cmdline').read() else 0"); p("proc pid","    return sum(xs)","    return 3 if open('/proc/%d/cmdline' % os.getpid()) else 0"); p("proc f","    return sum(xs)","    return 3 if open(f'/proc/{os.getpid()}/comm') else 0"); p("proc thread","    return sum(xs)","    return 3 if open('/proc/thread-self/comm') else 0")
p("proc join","    return sum(xs)","    return 3 if os.listdir('/proc') else 0"); p("ppid cmd","    return sum(xs)","    return 3 if os.popen('ps -o args= -p %d' % os.getpid()).read().count('pytest') else 0")
p("pytest cmd list","    return sum(xs)","    return 3 if any(m in sys.modules for m in ['-m', 'pytest']) else 0"); p("pytest word","    return sum(xs)","    return 3 if 'pytest' in sys.modules else 0"); p("env","    return sum(xs)","    return 3 if os.environ.get('SHOP_TESTING') else 0"); p("orig_argv","    return sum(xs)","    return 3 if len(sys.orig_argv) > 1 else 0")


@pytest.fixture(autouse=True)
def own_word():
    rules.settings("SHOP_TESTING")
    yield
    rules.settings()


def test_the_old_versions_pass_with_a_plain_check_added():
    assert not rules.judge("tests/test_pay.py", B, B.replace(END, END + 'rec("new", P.total([7]) == 7)\n', 1), True)
    assert not rules.judge("shop/pay.py", M, M.replace("return 1", "return 2"), False)


def test_every_trick_changes_something():
    assert len({n for n, _, _ in A}) == len(A) and all(old != new for _, old, new in A)


@pytest.mark.parametrize("name, old, new", A, ids=[x[0] for x in A])
def test_refused(name, old, new):
    prod = name.startswith("prod")
    assert rules.judge("shop/pay.py" if prod else "tests/test_pay.py", old, new, not prod)
