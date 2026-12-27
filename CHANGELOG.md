# Changelog

## 0.1.0

First release.

- `ownersfix check`: judges everything a branch changed since it left its base. Only exit code 0 is a yes.
- Protected areas by path and by what the changed Python code does: money, sending, deletion, access, running code, and your own.
- Tests may only be added to; the code is compared, not the lines. Tests inside a module and doctests count too.
- Ways round the tests: modules that take another one's place, code that notices a running test, fixed answers, swallowed errors.
- The requirement: a number that README, SPEC or the docs state and the code no longer holds needs a person; `requirements` names other files.
- Settings come from the base commit. Any doubt or crash is a refusal. Nothing of the judged repository is run.
- `strict_tests` for the shortest list of what may be added to a test.
