# Changelog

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
