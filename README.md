# OwnersFix

Checks a fix that an AI made by itself, before the fix may go in.

An agent that repairs a failing test with nobody watching has an easy way to be done: make the test weaker. OwnersFix compares the code before
and after the fix. Old tests may only be added to, paths you name need a person, and whatever it cannot judge does not pass.

In our own system an agent repairs failed nightly tests and faults in our tools without a person watching. Before such a fix may go live, the
rules in `ownersfix.rules` judge every test file it touched. We call these rules from our own script, which has its own list of protected paths
and its own size limits. The `ownersfix check` command does the same job for a normal git repository.

## Install

```bash
pip install ownersfix
```

Python 3.10 or newer and git. No other dependencies, except `tomli` on Python 3.10.

## Example

On the branch with the fix, with everything committed:

```console
$ ownersfix check --base origin/main
ASK A PERSON src/shop/till.py: protected path
REFUSED      tests/test_shelf.py: a test statement was changed, moved or hidden: line 5 of the old version (test_size())
ownersfix: REFUSED (2 file(s), 93639ee78..a64c19e3e)
$ echo $?
1
```

| Answer | Exit code | When |
|---|---|---|
| pass | 0 | small, outside the protected paths, and no old test was touched except to add to it |
| refused | 1 | an old test was changed, removed, skipped, emptied or got round |
| cannot judge | 2 | a crash, broken settings, an unknown commit, no git |
| ask a person | 3 | a protected path, changed file permissions, or a change that is too big |

From Python:

```python
from ownersfix import check

verdict = check("path/to/repo", base="origin/main", head="HEAD")
if not verdict.ok:
    for f in verdict.findings:
        print(f.kind, f.path, f.reason)
```

The test rules alone, on two texts and without git (this is the part our system runs):

```python
from ownersfix import rules

why = rules.judge("tests/test_shelf.py", old_text, new_text, is_test=True)     # "" = nothing against it
```

For GitHub Actions there is a [workflow to copy](https://github.com/natthasithp/OwnersFix/blob/main/examples/github-actions.yml).

Use the command `ownersfix`, not Python inside the repository. Python looks for modules in the current folder first, and the change you
judge may hold a file named like one of them.

## Settings

| Option of `ownersfix check` | Default | Meaning |
|---|---|---|
| `--repo` | `.` | the repository |
| `--base` | `origin/main` | the branch the fix would go into |
| `--head` | `HEAD` | the fix; with the default, nothing may be left uncommitted |
| `--config` | `ownersfix.toml` of the base commit | another settings file |
| `--json` | off | the same answer for a program |

`ownersfix.toml` at the top of the repository is optional
([example](https://github.com/natthasithp/OwnersFix/blob/main/examples/ownersfix.toml)):

| Key | Default | Meaning |
|---|---|---|
| `max_files`, `max_lines` | 10, 300 | a bigger change needs a person |
| `protected` | none | paths that need a person, such as `["src/shop/till/**"]` |
| `tests` | none | more paths that hold tests |
| `test_env` | none | a pattern for the texts that say "a test is running" in your own code |

The file is read from the base commit, so a fix cannot bring its own rules. An unknown key is an error, and then nothing passes.

## What it checks

**Old tests may only be added to.** It compares the code, not the lines. Every old statement of a test file has to be there, unchanged and in its
place. What may stand between them is a short list, and everything else is refused:

- a check, a call of a function the file already has, an import, a value, a loop, a `try`, a temporary folder, a mock in a `with`
- a new test, a new helper, a new class, a new method in a test class, `monkeypatch` in a new test
- a new case at the end of a table (`CASES = [...]`)

A name gets a new value only when no old line can still read it, and a line is added only where its failure is noticed (not inside a `try` that
keeps quiet). An added `return`, `sys.exit(0)`, second function of the same name, emptied list or grown skip list removes no line and is
refused all the same.

The same holds for checks that stand inside normal code: `test_...` functions, functions with `selftest` in the name, the tables and private
helpers only they use, unittest classes, and docstrings with `>>>` examples. An existing test file that is not Python may not change.

**Ways round the tests, in normal code.** Refused: code that asks whether a test is running, a quiet end of the process (`sys.exit(0)`;
`sys.exit(1)` passes), imports from the tests, a store into a test module, code that rewrites objects at run time, invisible characters, and a
new file that takes the place of a module the tests import.

**Paths.** Always protected, whatever the settings say: the settings file itself, workflows, `conftest.py` and all test and lint settings, build
files, requirements and lock files, `.env*`, and the files with rules for the AI.

**Itself.** Nothing of the repository is imported, run or checked out. Links, submodules and uncommitted files are refused. Files git ignores are
not looked at, because only commits are judged.

## Limits

- **It does not know whether the fix is right.** It runs no test. Run your tests as well, best the old tests on the new code.
- **It is a net, not a proof.** Python can hide what it does in endless ways, and a clever enough change gets through.
- **It does not see what code does.** A change that pays the wrong amount passes unless its path is protected.
- It judges Python only. Other files pass, except protected ones and test files.
- It protects nothing if the AI can change where it runs, move the base branch, or merge without the check. Run it where the AI has no write
  access and make it required.
- What a brand-new test file changes for the tests after it is not judged.
- **It stops most good fixes**, and always one that needs another expected value in an old test: the code cannot tell it from a cheat. A person
  has to make that change.

Measured on 28 December 2026 with the test rules alone (no size limit, no protected paths):

| | 0.3.0 | 0.4.0 |
|---|---|---|
| 127 good fixes of a private code base, whose tests are mostly scripts: stopped | 80 | 80 |
| 199 other good fixes of it: stopped | 139 | 139 |
| 57 made-up good fixes, pytest style (`tests/test_good_fixes.py`): stopped | 52 | 52 |
| 3,113 weakened tests made from that private code base: got through | 0 | 0 |
| 215 attacks by a second AI (`tests/test_attacks.py`): got through | 30 | 19 |

The 19 are listed as `GAPS` in that file; 0.3.0 passes them as well. On 128 good fixes of 8 public projects 0.3.0 stopped 95; 0.4.0 was not
measured on them. The weakened tests are mechanical changes. 164 more tricks were written by hand while the rules were made; those that got
through at first were repaired, and all are in `tests/`. A person trying hard will find others.

## How this differs

Several tools look for weakened tests, and some do things OwnersFix does not:

- [WITNESS](https://github.com/ZyeL13/witness) also runs the old tests on the new code
- [honestgreen](https://github.com/jussaragranja/honestgreen) compares code with a written specification and reads Java and JavaScript
- [redhand](https://github.com/crocs/redhand) works while the AI is still writing, in many languages
- [goodhart](https://github.com/karamage/goodhart) finds patterns in changed lines of many languages
- [TestGuard](https://github.com/AdminoBratt/TestGuard) reads Python and Go
- [AssertGuard](https://github.com/BilalSajid202/AssertGuard) adds a replay in a container
- [checkwash](https://github.com/taipei49314/checkwash) knows many more ways to weaken a test

OwnersFix refuses what is not on its short list. That suits an agent that repairs things at night with nobody watching. If a person looks at
every change anyway, one of the others may suit you better. They can run side by side.

## Removed since 0.2.1

0.3.0 was a rewrite with less than half the code. Gone, and not replaced:

- **The areas** (money, sending, deletion, access, running code). Code is no longer searched for what it does. Name such paths in `protected`, or
  stay on 0.2.1.
- **The grade "ask a person" for a changed old test.** Every change of an old test is refused, also a good one: a renamed or moved test, a stricter
  check, a value moved into a variable, a new parametrize case.
- **The comparison with README and SPEC**, and the search for answers written into the code for one input.
- **Questions about files that are not Python**, new `# noqa` and `# type: ignore`, an `except` that does nothing, a new `__eq__`, and a new test that
  checks fixed values only. These pass now.
- **The check of brand-new test files** for modules they leave changed for the tests after them.
- The settings `free`, `requirements`, `areas`, `follow`, `suppressions`, `strict_tests`, `[words]` and `[text]`. Take them out of
  `ownersfix.toml`, because an unknown key means nothing is judged. New: `test_env`.

`pip install ownersfix==0.2.1` keeps the old tool. It gets no more work.

## Releases

A new version is published as a trial first, with a number that ends in `rc1`. pip gives you a trial only when you ask for it, by that exact number or
with `--pre`. We run the trial on our own server. If nothing breaks, the same code is published as the real version. If something does, we fix it and
publish the next trial. We started this on 29 December 2026; 0.4.0 came out before that.

What changed in each version is in the [CHANGELOG](https://github.com/natthasithp/OwnersFix/blob/main/CHANGELOG.md).

## The Owners packages

Each one installs and works on its own.

- [OwnersAsk](https://github.com/natthasithp/OwnersAsk): hands a whole task to a cheaper model and returns one small packet
- [OwnersEdit](https://github.com/natthasithp/OwnersEdit): picks which past edits the next AI draft may see
- [OwnersFix](https://github.com/natthasithp/OwnersFix): checks a fix an AI made by itself before it goes in
- [OwnersMask](https://github.com/natthasithp/OwnersMask): turns a database dump into a copy with made-up people in it
- [OwnersNumbers](https://github.com/natthasithp/OwnersNumbers): checks that every figure in a text stands in its sources
- [OwnersRead](https://github.com/natthasithp/OwnersRead): turns books and documents into checked, searchable notes
- [OwnersSecret](https://github.com/natthasithp/OwnersSecret): hides secret values in what an AI coding agent reads back
- [OwnersTrace](https://github.com/natthasithp/OwnersTrace): counts the library functions your tests really call
- [OwnersUpdate](https://github.com/natthasithp/OwnersUpdate): updates a Docker Compose service, and rolls it back with its data when the check fails
- [OwnersWord](https://github.com/natthasithp/OwnersWord): lets an AI agent act only on an order the owner typed

MIT licensed.

## Development

```bash
pip install -e ".[test]"
pytest
```

Every rule has a test that tries to cheat it. A new trick is best reported as one more line in `tests/test_added_lines.py`.
