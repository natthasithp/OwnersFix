# OwnersFix

**Checks a fix an AI made by itself, before the fix may go in.**

An AI agent that repairs a failing test alone has two easy ways to be "done": change something it should have asked about,
or make the test weaker. OwnersFix reads the change and answers with one of four words. Only the first is a yes.

| Answer | Exit code | When |
|---|---|---|
| pass | 0 | small, outside the protected areas, no test got weaker |
| refused | 1 | a test became weaker: removed, skipped, loosened or got round |
| cannot judge | 2 | a crash, broken settings, an unknown commit, no git |
| ask a person | 3 | a protected path, code about money, sending, deletion, access or running programs, an old test that now expects something else, or a change that is too big |

`pip install ownersfix` · Python 3.11+, git, no other dependencies · MIT licensed · alpha

## Use

On the branch with the fix, everything committed:

```
$ ownersfix check --base origin/main
ASK A PERSON src/shop/counter.py: money: rounding is used by charge_card: charge
REFUSED      tests/test_shelf.py: line 5: a check says less than before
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

**1. Protected areas, by path and by what the code does.** A list of file names alone misses the helper that rounds the amount
for `charge_card()`. So for Python, OwnersFix takes the functions and statements that really changed, in the old and the new
version, and looks at the names in them, the real name behind an import alias, the texts (`DELETE FROM ...`), the class
and file they are in, and the functions of the same file that use them or that they use. A comment, or an unrelated function in
the same file, passes. Files that are not Python need a person, except `.md` and `.rst` and the paths you call `free`.

Always protected, whatever the settings say: the settings file itself, workflows, `conftest.py` and all test and lint
settings, build files, requirements and lock files, `.env*`, and the files with rules for the AI.

**The words mean what they say.** A parser has a `token`, a number a `sign`, a function a `signature`. Such words count only in
company (`access_token`), as a call (`key.sign(x)`) or where something is decided by them (`if request.token != KEY`). Reading a field by a
computed name is no matter; calling a method by one is. Words you add yourself always count.

**2. An old test may not say less.** Not the lines are compared but the code, check by check:

| The old test | Answer |
|---|---|
| every check still there and as strong: more checks, more cases, a value moved into a variable, a test renamed or moved to another test file | pass |
| different, and the code alone cannot tell whether that is right: another expected value or input, a new step or stand-in (mock) before a check, a check under a new condition | ask a person |
| weaker: a check, a case or a test gone, skipped, swallowed or out of reach; `==` turned into `in`, `is not None` or `or True`; a wider error or tolerance | refused |

A function that pytest does not run by itself, but that holds checks for a runner of your own (`selftest_checks()`, `check_all()`, results handed
back as `out.append((name, condition))`), is judged the same way: gone, or left early, is refused. Under a new name a person is asked.

A brand-new test may be written like any other code: classes, helpers, decorators, loops. Refused is only what stays changed for the
tests after it: a module or a shared table it writes to, a fixture for every test, a hook, a way to end the run. An added `return`,
`sys.exit(0)`, second function of the same name or emptied list removes no line and is refused all the same.
Examples in docstrings and tests inside a normal module may still only be added to, and an existing test file that is not Python
may not change. With `strict_tests = true` old tests may only be added to, from a short list.

**3. Ways round the tests.** Refused: code that asks whether a test is running, ends the process, or imports from the tests; a
new file that takes the place of a module the tests import. For a person: a fixed answer for one fixed input, an input and an
answer of an old test that both appear in the code for the first time, an `except` that does nothing, a new `__eq__`, a new
`# type: ignore` or `# noqa`, a new test that checks fixed values only (`assert True`).

**4. What is written down.** Your README, SPEC and docs folder (or the files you name in `requirements`) say "Postage is 15.00 per
parcel" and the fix makes it 20.00: a person has to look, and the answer names the file and the line. The text from *before* the
fix counts, so changing both does not help; a number changed in the text alone is shown too. This compares numbers, and
only where the line and the code share a word.

**5. Itself.** Settings are read from the base commit, so a fix cannot bring its own rules; an unknown key is an error. Nothing
of the repository is imported, run or checked out. Links, submodules, invisible characters and uncommitted files are refused
(files git ignores are not looked at: only commits are judged).

## What it cannot do

- **It does not know whether the fix is right.** It runs no test. Run your tests as well, best the old tests on the new code.
- **It is a net, not a proof.** Python can hide what it does in endless ways: a call through a plain-named function in
  *another* file, a name built at run time and called somewhere else, a new test that is empty. What a *new* test does when it runs is hardly
  judged: the common ways to leave a module changed for the tests after it are refused, not all of them. A clever enough change gets through.
- It judges what the code does for Python only.
- It does not understand a requirement: a rule in words ("orders above the limit are free") is not compared, nor a number
  whose line shares no word with the code.
- It cannot tell a wrong test from a right one. When the test itself is wrong, a person has to change it.
- It protects nothing if the AI can change where it runs, move the base branch, or merge without the check. Run it where
  the AI has no write access and make it required.
- **It still stops about half of all good fixes.** Measured on bug-fix commits people made in well-known Python projects, default
  settings, 27 December 2026:

  | | 0.1.0 | 0.2.0 |
  |---|---|---|
  | 128 commits of 8 projects the rules were tuned on: stopped | 108 (88 refused, 20 asked) | 68 (18 refused, 50 asked) |
  | 128 commits of 8 other projects, first run: stopped | 117 (87 refused, 30 asked) | 68 (18 refused, 50 asked) |
  | 98 weakened tests, made from the first commits: got through | 0 | 0 |
  | 156 weakened tests, made from the other projects: got through | 0 | 0 |

  Why 0.1.0 refused so much: in about half of the refusals (43 of 88) no line of an old test had changed at all; the new test beside it merely
  used code that was not on the short list. What 0.2.0 still stops is mostly not a mistake of the rules: in 104 of the 136 cases the commit
  changed what an old test says, or a settings file, a lock file or another file that is not Python, and only a person knows whether that is
  right. In 23 of them a sensitive word was the only reason. The weakened tests are mechanical changes; a person trying hard will find others.
  Of 30 invented changes about money, access and the like, the first run let 4 pass that needed a person (0.1.0: 1); those are repaired since.
- **0.2.0 had a hole; use 0.2.1.** In a test file it did not grade functions that pytest does not run by name. Where a runner of your own calls
  them, deleting such a function or leaving it early passed as "pass"; 0.1.0 refused that. The table above did not show it, because its projects use
  pytest names. Measured on a private code base that has such a runner (settings: only the test rules, no areas):

  | | 0.2.0 | 0.2.1 |
  |---|---|---|
  | 167 weakened tests, the set that showed the hole: got through | 20 | 0 |
  | 167 more, made after the repair: got through | not measured | 0 |
  | 127 good fixes of that code: stopped | 96 | 96 |
  | 128 good fixes of 8 public projects (another draw than above, default settings): stopped | 74 | 74 |

  The table further up was not measured again with 0.2.1. Two known gaps stay: a new line in a helper that raises inside an old `try` which swallows it,
  and a standard-library call built to empty a list of cases (`operator.methodcaller`). Results collected in another way than
  `out.append((name, condition))` or a returned list, for example in a dictionary, are compared more coarsely: a change is asked about, not graded.

## How this differs

Several tools look for weakened tests, and some do things OwnersFix does not:
[WITNESS](https://github.com/ZyeL13/witness) also runs the old tests on the new code,
[honestgreen](https://github.com/jussaragranja/honestgreen) compares code with a written specification, checks what the AI said
about its change, and reads Java and JavaScript,
[redhand](https://github.com/crocs/redhand) works while the AI is still writing, in many languages, and finds callers left broken, [goodhart](https://github.com/karamage/goodhart) finds patterns in changed lines of many languages,
[TestGuard](https://github.com/AdminoBratt/TestGuard) reads Python and Go,
[AssertGuard](https://github.com/BilalSajid202/AssertGuard) adds a replay in a container. [checkwash](https://github.com/taipei49314/checkwash) knows many more ways to weaken a test. OwnersFix differs in two places: when it cannot tell whether
a test became weaker it says so and asks, and the same check also asks what the changed code *does*. That also stops more good changes: if a
person merges every change anyway, one of the others may suit you better, and they can run side by side. Thanks to all of them for ideas (the
comparison with the requirement comes from honestgreen, following a check to where it moved from checkwash); no code was taken over.

## Family

[OwnersWord](https://github.com/natthasithp/OwnersWord) (an AI acts only on the owner's own word) ·
[OwnersAsk](https://github.com/natthasithp/OwnersAsk) · [OwnersNumbers](https://github.com/natthasithp/OwnersNumbers) ·
[OwnersEdit](https://github.com/natthasithp/OwnersEdit)

## Development

```
pip install -e ".[test]"
pytest
```

Every rule has a test that tries to cheat it. A new trick is best reported as one more line in the tables of
`tests/test_ownersfix.py`.
