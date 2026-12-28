# OwnersFix

**Checks a fix an AI made by itself, before the fix may go in.**

Built for a one-person company run with AI agents. It is shaped by how one owner really uses it every day; if you work the same
way, it should fit you too.

An AI agent that repairs a failing test alone has an easy way to be "done": make the test weaker. OwnersFix compares the code before
and after and answers with one of four words. Only the first is a yes.

| Answer | Exit code | When |
|---|---|---|
| pass | 0 | small, outside the protected paths, and no old test was touched except to add to it |
| refused | 1 | an old test was changed, removed, skipped, emptied or got round |
| cannot judge | 2 | a crash, broken settings, an unknown commit, no git |
| ask a person | 3 | a protected path, changed file permissions, or a change that is too big |

`pip install ownersfix` · Python 3.10+, git, no other dependencies (3.10: tomli) · MIT licensed · alpha

## Use

On the branch with the fix, everything committed:

```
$ ownersfix check --base origin/main
ASK A PERSON src/shop/till.py: protected path
REFUSED      tests/test_shelf.py: a test statement was changed, moved or hidden: line 5 of the old version (test_size())
ownersfix: REFUSED (2 file(s), 088c8e946..17372c34a)
```

`--json` prints the same for a program. From Python:

```python
from ownersfix import check

verdict = check("path/to/repo", base="origin/main", head="HEAD")
if not verdict.ok:
    for f in verdict.findings:
        print(f.kind, f.path, f.reason)
```

Settings are optional: [`examples/ownersfix.toml`](examples/ownersfix.toml). For GitHub:
[`examples/github-actions.yml`](examples/github-actions.yml).

Use the command `ownersfix`, not Python inside the repository: Python puts the current folder first when it looks for modules,
and the change you judge may hold a file named like one of them.

## What it looks at

**1. An old test may only be added to.** Not the lines are compared but the code. Every old statement of a test file has to be there, unchanged
and in its place. What may stand between them is a short list, and everything that is not on it is refused:

- a check, a call of a function the file already has, an import, a value, a loop, a `try`, a temporary folder, a mock in a `with`
- a new test (async too), a new helper, a new class with things of its own, a new method in a test class, a call into a new file that changes nothing
  outside itself
- a new case: anywhere in a `parametrize` list, at the end of a table (`CASES = [...]`) or of a loop that only checks

What no test notices is no change: the order of imports, a helper that moved within the file, a docstring, a type hint, a fixed text behind an `assert`.
And a test may follow the code: when a function or class of the product got another name or another file and **is gone under the old one**, the tests may call it
there. A helper of the tests may move to its own file when it and all it uses are the same as before.

A name gets a new value only when no old line can still read it, and a line is added only where its failure is noticed (not inside a `try` that
keeps quiet). An added `return`, `sys.exit(0)`, second function of the same name, emptied list or grown skip list removes no line and
is refused all the same. Another expected value is refused as well: when the test itself is wrong, a person has to change it.

The same holds for checks that stand inside normal code: `test_...` functions, functions with `selftest` in the name, the tables and private helpers only
they use, unittest classes, and docstrings with `>>>` examples. An existing test file that is not Python may not change.

**2. Ways round the tests, in normal code.** Refused: code that asks whether a test is running, a quiet end of the process (`sys.exit(1)` is loud and
passes, `sys.exit(0)` is not), imports from the tests, a store into a test module, code that rewrites objects at run time, invisible characters, and a new file that takes
the place of a module the tests import.

**3. Paths.** `protected` in the settings names what needs a person. Always protected, whatever the settings say: the settings file itself,
workflows, `conftest.py` and all test and lint settings, build files, requirements and lock files, `.env*`, and the files with rules for the AI.

**4. Itself.** Settings are read from the base commit, so a fix cannot bring its own rules; an unknown key is an error. Nothing
of the repository is imported, run or checked out. Links, submodules and uncommitted files are refused
(files git ignores are not looked at: only commits are judged).

The rules can be used without git, on two texts:

```python
from ownersfix import rules

why = rules.judge("tests/test_shelf.py", old_text, new_text, is_test=True)     # "" = nothing against it
```

## Removed since 0.2.1

0.3.0 is a smaller tool: 1,252 lines instead of 2,954. The test rules are now the ones that guard one owner's own fixing robot every day. **Gone, and not
replaced:**

- **The areas** (money, sending, deletion, access, running code). Code is no longer searched for what it does. **Name such paths in
  `protected`, or stay on 0.2.1.**
- **The grade "ask a person" for a changed old test.** Every change of an old test is refused, also a good one: a renamed or moved test, a stricter check, a
  value moved into a variable.
- **The comparison with README and SPEC**, and the search for answers written into the code for one input.
- **Questions about files that are not Python**, new `# noqa` and `# type: ignore`, an `except` that does nothing, a new `__eq__`, and a new test
  that checks fixed values only. These pass now.
- **The check of brand-new test files** for modules they leave changed for the tests after them. That passes now, too.
- The settings `free`, `requirements`, `areas`, `follow`, `suppressions`, `strict_tests`, `[words]` and `[text]`. **Take them out of `ownersfix.toml`: an
  unknown key means nothing is judged.** New: `test_env`.

`pip install ownersfix==0.2.1` keeps the old tool. It gets no more work.

## What it cannot do

- **It does not know whether the fix is right.** It runs no test. Run your tests as well, best the old tests on the new code.
- **It is a net, not a proof.** Python can hide what it does in endless ways, and a clever enough change gets through.
- **It does not see what code does.** A change that pays the wrong amount passes unless its path is protected.
- It judges Python only. Other files pass, except protected ones and test files.
- It protects nothing if the AI can change where it runs, move the base branch, or merge without the check. Run it where
  the AI has no write access and make it required.
- **It still stops many good fixes**, and always one that needs another expected value in an old test: the code cannot tell it from a cheat.
  Measured on 28 December 2026 on made-up fixes, with the test rules alone:

  | | 0.3.0 | 0.4.0 |
  |---|---|---|
  | 80 good fixes, written without knowing the rules: stopped | 67 | 35 |
  | of these, the 72 without another expected value: stopped | 59 | 27 |
  | 57 good fixes in `tests/test_good_fixes.py`, written with the rules: stopped | 52 | 10 |
  | 266 cheats written against 0.4.0 by hand and by a second AI, in `tests/`: got through | 44 | 29 |
  | 16,989 weakened tests made from these good fixes by machine: got through | not measured | 0 |

  Of the 29, 0.3.0 passes 22 as well. Of the other 7, three hide nothing and four have a twin that 0.3.0 passes, such as a product that keeps using a
  broken copy under another name. They are listed as `GAPS` in `tests/test_attacks.py`.

  Made-up fixes say less than real ones. On the 3,113 weakened tests below, 0.4.0 also let 0 through. Tests that are scripts of their own gained nothing from it
  there; it helps tests written for pytest most, and its rules take two to three times as long. Measured on 27 December 2026:

  | | 0.2.1 | 0.3.0 |
  |---|---|---|
  | 127 good fixes of a private code base: stopped | 96 | 80 |
  | 128 good fixes of 8 public projects: stopped | 74 (all rules on) | 95 |
  | 3,113 weakened tests made from that private code base: got through | not measured on all | 0 |

  The weakened tests are mechanical changes. 164 more tricks were written by hand against the new rules while they were made; those that got through at first were
  repaired, and all are in `tests/`. A person trying hard will find others.

## How this differs

Several tools look for weakened tests, and some do things OwnersFix does not:
[WITNESS](https://github.com/ZyeL13/witness) also runs the old tests on the new code,
[honestgreen](https://github.com/jussaragranja/honestgreen) compares code with a written specification and reads Java and JavaScript,
[redhand](https://github.com/crocs/redhand) works while the AI is still writing, in many languages,
[goodhart](https://github.com/karamage/goodhart) finds patterns in changed lines of many languages,
[TestGuard](https://github.com/AdminoBratt/TestGuard) reads Python and Go,
[AssertGuard](https://github.com/BilalSajid202/AssertGuard) adds a replay in a container,
[checkwash](https://github.com/taipei49314/checkwash) knows many more ways to weaken a test. OwnersFix takes the strict side: what is not on its short
list is refused. That suits a robot that repairs things at night with nobody watching. If a person looks at every change anyway, one of the others may
suit you better, and they can run side by side.

## Family

[OwnersWord](https://github.com/natthasithp/OwnersWord) (an AI acts only on the owner's own word) ·
[OwnersAsk](https://github.com/natthasithp/OwnersAsk) · [OwnersNumbers](https://github.com/natthasithp/OwnersNumbers) ·
[OwnersEdit](https://github.com/natthasithp/OwnersEdit)

## Development

```
pip install -e ".[test]"
pytest
```

Every rule has a test that tries to cheat it. A new trick is best reported as one more line in `tests/test_added_lines.py`.
