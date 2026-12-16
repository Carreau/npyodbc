# npyodbc handoff, 2026-12-16

Working notes for the next session. This branch holds only this file: do not merge it.

## Branches
| Branch | State |
|---|---|
| `ci-zizmor-pre-commit` | 4 commits, ready for a PR. Hooks and zizmor pass; not yet run on GitHub |
| `fix-unicode-truncation` | 1 commit, ready for a PR. Tested locally on NumPy 1.26 and 2.5 (Linux ARM, Python 3.12, SQLite only) |
| `wip-handoff` | These notes |

The two PR branches are independent and merge cleanly together. `ci-zizmor-pre-commit` is based
on main just before #79 and `fix-unicode-truncation` just after it.
Commits in this repo carry no `Co-Authored-By: Claude` line.

## Context
Goal: ship pyodbc 5.5.0 (#76) and make later bumps mostly automatic (#77).
- #80 (Python 3.11+, Windows wheel fix): merged.
- #81 (class names set at init, 7 patches down to 3): draft. Its CI failures came from retired
  runners and Python 3.9; a rebase on main should clear them. Not fully reviewed yet.
  Optional nit: `pytest test_*.py` instead of naming files (not `pytest .`, which also
  collects the database suites).
- #79 (Dependabot): merged. Expect its first grouped bump PR; the CI branch already covers most of it.

## Branch `ci-zizmor-pre-commit`
1. zizmor (official action, SARIF) and pre-commit (prek) workflows
2. gh-action-pypi-publish 1.14.3, for GHSA-5xjx-3w67-w9x9
3. Bumps: checkout, setup-python, upload-artifact, setup-qemu, setup-cpp, zizmor hook
4. Cancel superseded PR runs; npyodbc_tests runs on push only for main

Hooks and online zizmor pass locally. Not yet run on GitHub. Not bumped: download-artifact and
the Pages actions (PR CI does not run them), cibuildwheel 4.4.0 (one week old).

## Bugs found in npyodbc (reproduced locally with SQLite, NumPy 1.26 and 2.5)
1. **Silent truncation, fixed on `fix-unicode-truncation`.** `fetchdictarray(target_dtypes={'a': 'U'})` keeps a quarter of the
   column size: varchar(100) returns 25 characters, no error. `'U100'` does the same; the default
   dtype is fine. Cause: `coerce_column_desc_types` in `src/npcontainer.cpp` (about line 750)
   set the itemsize to `sql_size_` bytes; UCS4 needs 4 bytes per character. The requested
   length (`'U5'`) is still ignored: the column size is always used, as before.
   With the fix, `'U'` on an unbounded `text` column uses 2.5 GB like the default (was 0.6 GB),
   so bug 2 matters more.
2. **Memory, not fixed.** Fetching one row of a `text` column allocates about 2.5 GB
   (10,000 rows x 65,537 chars x 4 bytes, zeroed in `allocate_buffers`).

## Packaging problems
- 5.3.0.1 Windows wheels (cp312 checked) need `icuuc78.dll` but do not bundle it. #80 fixes
  this, so a release soon is worthwhile.
- macOS wheels need Homebrew `icu4c@78` at a fixed path. Not fixed.

## 5.5.0 bump
- Two hunks fail: the `fetchdictarray` entry in `cursor.patch` (cursor.cpp) and the
  declaration in `pyodbcmodule.patch` (pyodbcmodule.h). Not compiled yet.
- To test: pyodbc now configures DECIMAL columns once, at execute, and `fetchdictarray` rebinds
  them. `fetchdictarray(size=n)` then `fetchone()` may fail or return wrong values. From reading
  the code only.

## CI speed (24 min on #80)
| Cause | Cost | Fix |
|---|---|---|
| ICU compiled on Windows | 9 min x64, 15 min ARM | Replace ICU's one UTF-16 conversion |
| Linux ARM wheels under QEMU | 8-11 min per job | `ubuntu-24.04-arm` runners |
| test_numpy.py on numpy<2 | 4+ min per job | `varchar(100)` in two tests: done on `fix-unicode-truncation`, 3m37s to 6s locally |
| NumPy 1.26 built on 3.13+ | 2.5-3 min per job | numpy<2 only on 3.11 and 3.12 |

Order: quick check (hooks + one test job), then full matrix, then wheels.
- `needs:` works only within one workflow, so `artifacts_build.yml` would call the tests through
  `workflow_call`. Keep publishing in that file: PyPI trusted publishing uses its name.
- Remove `concurrency` from the called workflows, or they share the caller's group and cancel it.
- Keep `fail-fast: false`; add `--maxfail=5` and `timeout-minutes`.
- PRs: oldest and newest Python wheels only. Releases: all.

## Release safety and repo settings
- A manual run of artifacts_build publishes to the real PyPI unless `test_pypi` is ticked.
  Split publish into TestPyPI (manual) and PyPI (release only) jobs.
- Ask an admin to: protect the `pypi` environment (tags only, reviewer), require status checks on
  main, add a code scanning rule for zizmor, enable Dependabot security updates.

## Next steps
1. Open PRs for the two branches above
2. Fix the memory use (bug 2)
3. CI restructuring
4. Remove ICU
5. Review #81, then the 5.5.0 bump

## Building and testing locally without root
- conda-forge env: python=3.12 numpy unixodbc icu sqlite pkg-config cxx-compiler meson-python
  ninja setuptools_scm git pytest hypothesis. Then
  `pip install --no-build-isolation --no-deps .`
- SQLite driver: `apt-get download libsqliteodbc`, unpack with `dpkg -x`, and point an
  `odbcinst.ini` `[SQLite3]` entry at `libsqlite3odbc.so`. Set `ODBCSYSINI` to its folder.
- Run `pytest test_numpy.py` from a copy of `tests/` outside the repo, or Python imports the
  uncompiled `npyodbc/` folder.
