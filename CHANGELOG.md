# Changelog

## 0.4.0

Stops fewer good fixes; the numbers are in "What it cannot do" in the README. Settings, answers and exit codes are the same.

- **The tests may follow the code:** a function or class of the product that got another name, or moved to another file, may be called there when it is gone
  under its old name. A helper of the tests may move to its own file unchanged, with all it uses.
- **New cases** pass anywhere in a `parametrize` list and at the end of a loop that only checks each case.
- **New tests** may be async, keep things in their own classes (`self.sent.append(...)`), use a decorator from `mock`, `contextlib`, `dataclasses` or a pytest mark,
  and import a new file of the same fix when that file changes nothing outside itself.
- **Names** may be used again when the next old line gives them a new value itself.
- Imports in another order, a helper moved within its file, docstrings, type hints and a fixed text behind an `assert` are no change any more.
- New refusals: a class that keeps a list of the file as its own, a base class or a dynamic name that brings an old list along, a new method put to work on the
  product, `monkeypatch` handed in by `parametrize`, a hint that runs code, a module handed on to a function, an import of an old name from another module.
- `tests/test_attacks.py` holds 215 attacks by a second AI; the 29 that still pass are named there.
- A good fix may still be stopped, and another expected value in an old test always is.
- It helps tests written for pytest most. Tests that are scripts of their own gain little or nothing.
- The rules take two to three times as long as in 0.3.0.

## 0.3.0

One set of rules, half the code (1,252 lines instead of 2,954): the test rules are now the ones that guard one owner's own fixing robot every day.
**Several features are gone; read "Removed since 0.2.1" in the README before you update.** `ownersfix==0.2.1` stays available.

- **Old tests may only be added to.** The grades of 0.2 are gone: a changed old test is always refused, never "ask a person".
- **Gone:** the areas (money, sending, deletion, access, running code), the comparison with README and SPEC, the questions about files that are not
  Python, silenced checkers, swallowed errors and tests that prove nothing, and the check of brand-new test files for what they leave changed.
- **Gone from the settings:** `free`, `requirements`, `areas`, `follow`, `suppressions`, `strict_tests`, `[words]`, `[text]`. An unknown key is an error, so take
  them out. New: `test_env`, a pattern for the texts that say "a test is running" in your own code.
- What may be added is judged by scope: a name may be used again where no old line can still read it. Loops, `try`, temporary folders, helpers and
  classes of a new test, unittest methods and calls of the file's own functions pass.
- `sys.argv` in `main()`, `sys.exit(1)` and a command that starts pytest are ordinary code now.
- New refusals: `sys.orig_argv`, `/proc` in pieces, a helper that empties the results, a second test run, an encoding line, a doctest that changed.
- `ownersfix.rules.judge()` judges two texts without git. Python 3.10 is supported.

## 0.2.1

Closes a hole that 0.2.0 opened. **If a runner of your own calls check functions that pytest does not run by name, do not stay on 0.2.0.**

- A function in a test file that holds checks but is not called `test...` (`selftest_checks()`, `check_all()`) is graded again: deleted or left early is
  refused, under a new name a person is asked, turned into a pytest test passes. In 0.2.0 both cheats passed; 0.1.0 refused them.
- Results handed back as `out.append((name, condition, ...))` or as a returned list count as checks, so a weaker condition is seen as well.
- Asks a person: a star import in an old test file, a recorder that gives its own argument a new value, a new step that touches the list of results.
- Refused: a new entry in a table of cases that ends the run, such as `exit(0)`.
- README: the numbers for 0.2.1 and what was not measured again.

## 0.2.0

Stops far fewer good fixes; see "What it cannot do" in the README for the numbers.

- A changed old test gets one of three answers instead of always "refused": as strong as before passes, different asks a person, weaker is refused.
  A test that was renamed, or moved to another test file, is followed there.
- A brand-new test may use ordinary code: classes, helpers, decorators, loops, objects of its own. What stays changed for the tests after it is still refused.
- Sensitive words count where they mean it: `token`, `auth`, `sign`, `signature`, `verify`, `private`, `send`, `drop`, `truncate`, `shell`, `system`,
  `spawn` and `fork` need company, a call or a decision. A module counts only when it is imported. Words from your settings always count.
- `getattr` with a computed name asks only when the result is called. `self.x` is looked up in the classes of the same family, not in every class.
- A docstring no longer counts as a change of the function. An unreadable docstring example no longer ends in "cannot judge".
- A comment that switches a checker off no longer asks when it stands in a test file.
- A field or argument called `globals` is no longer taken for Python's `globals()`.
- New: a message to `api.line.me`, `verify=False` and `shell=True` ask a person.
- `strict_tests = true` still refuses every change of an old test that is not on the short list.
- README: the sentence on why good fixes were refused was wrong and is corrected.

**Look at your settings:** what 0.1 refused and 0.2 asks about has exit code 3 instead of 1. Both are not a pass.

## 0.1.0

First release.

- `ownersfix check`: judges everything a branch changed since it left its base. Only exit code 0 is a yes.
- Protected areas by path and by what the changed Python code does: money, sending, deletion, access, running code, and your own.
- Tests may only be added to; the code is compared, not the lines. Tests inside a module and doctests count too.
- Ways round the tests: modules that take another one's place, code that notices a running test, fixed answers, swallowed errors.
- The requirement: a number that README, SPEC or the docs state and the code no longer holds needs a person; `requirements` names other files.
- Settings come from the base commit. Any doubt or crash is a refusal. Nothing of the judged repository is run.
- `strict_tests` for the shortest list of what may be added to a test.
