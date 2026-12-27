# OwnersFix

**Checks a fix an AI made by itself, before the fix may go in.**

An AI agent that repairs a failing test alone has two easy ways to be "done": change something it should have asked about,
or make the test weaker. OwnersFix reads the change and answers with one of four words. Only the first is a yes.

| Answer | Exit code | When |
|---|---|---|
| pass | 0 | small, outside the protected areas, no test got weaker |
| refused | 1 | a test was removed, skipped, loosened or got round |
| cannot judge | 2 | a crash, broken settings, an unknown commit, no git |
| ask a person | 3 | a protected path, code about money, sending, deletion, access or running programs, or a change that is too big |

`pip install ownersfix` · Python 3.11+, git, no other dependencies · MIT licensed · alpha

## Use

On the branch with the fix, everything committed:

```
$ ownersfix check --base origin/main
ASK A PERSON src/shop/counter.py: money: rounding is used by charge_card: charge
REFUSED      tests/test_shelf.py: a test statement was changed, moved or hidden: line 4 of the old version (test_label())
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

**2. Tests may only be added to.** Not the lines are compared but the code: every old statement must still be there,
unchanged and in its place, and what is added must be on a short list (an assert, a new test, a case at the end of a table, ...).
An added `return`, `sys.exit(0)`, second function of the same name or emptied list removes no line and is refused all the same.
Tests inside a normal module and examples in docstrings count too. An existing test file that is not Python may not change.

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
  *another* file, a name built at run time, a new test that is empty. What a *new* test does when it runs is hardly
  judged: the common ways to leave a module changed for the tests after it are refused, not all of them. A clever enough change gets through.
- It judges what the code does for Python only.
- It does not understand a requirement: a rule in words ("orders above the limit are free") is not compared, nor a number
  whose line shares no word with the code.
- It cannot tell a wrong test from a right one. When the test itself is wrong, a person has to change it.
- It protects nothing if the AI can change where it runs, move the base branch, or merge without the check. Run it where
  the AI has no write access and make it required.
- It is strict on purpose. Of 109 bug-fix commits people made in four well-known Python projects (click, requests, httpx, jinja;
  default settings, measured 27 December 2026), 22 passed, 46 needed a person and 41 were refused, nearly all because an old
  test was rewritten or code was added to it that is not on the short list. Expect a person to be needed often; the areas, words and limits can be set.

## How this differs

Several tools look for weakened tests, and some do things OwnersFix does not:
[WITNESS](https://github.com/ZyeL13/witness) also runs the old tests on the new code,
[honestgreen](https://github.com/jussaragranja/honestgreen) compares code with a written specification, checks what the AI said
about its change, and reads Java and JavaScript,
[redhand](https://github.com/crocs/redhand) works while the AI is still writing, in many languages, and finds callers left broken, [goodhart](https://github.com/karamage/goodhart) finds patterns in changed lines of many languages,
[TestGuard](https://github.com/AdminoBratt/TestGuard) reads Python and Go,
[AssertGuard](https://github.com/BilalSajid202/AssertGuard) adds a replay in a container. OwnersFix goes the other way round in two places: what may be added to
a test is a short list instead of a list of known tricks, and the same check also asks what the changed code
*does*. That catches more and also stops many more good changes: if a person merges every change anyway, one of the others may suit
you better, and they can run side by side. Thanks to all of them for ideas (the comparison with the requirement comes from
honestgreen); no code was taken over.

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
