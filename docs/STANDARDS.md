# Standards

This project follows published standards, not house rules. Each row names the
standard, where it is published, and the check that enforces it here. Where
nothing enforces a standard yet, the row says so. Sources were last checked on
26 December 2026.

## Python

| Area | Standard | Enforced by |
| --- | --- | --- |
| Layout, imports, names | [PEP 8](https://peps.python.org/pep-0008/), lines up to 100 | ruff `E`, `W`, `I`, `N` in CI |
| Docstrings | [PEP 257](https://peps.python.org/pep-0257/), sections in the [Google style](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings) | ruff `D` in CI |
| Comments | [PEP 8, "Comments"](https://peps.python.org/pep-0008/#comments): complete sentences, kept true to the code, saying why | Review. No tool checks this |
| Exceptions | [PEP 8, "Programming Recommendations"](https://peps.python.org/pep-0008/#programming-recommendations); chain with `raise ... from` ([PEP 3134](https://peps.python.org/pep-3134/)) | ruff `E722`, `B904`, `S110` |
| Likely bugs, simpler code | [flake8-bugbear](https://github.com/PyCQA/flake8-bugbear), [pyupgrade](https://github.com/asottile/pyupgrade) and related sets, as published in the [ruff rules](https://docs.astral.sh/ruff/rules/) | ruff `F`, `B`, `UP`, `C4`, `SIM` in CI |
| Type hints | [PEP 484](https://peps.python.org/pep-0484/) | **Not yet.** No type checker runs |

The rules are listed in `pyproject.toml`, with the reason for each one that is
switched off. Not enforced yet: a docstring on every public name (59 places)
and a one-line summary (23).

**Python versions.** The project supports 3.10 and 3.11. Python 3.10 reached its
[end of life](https://devguide.python.org/versions/) in October 2026, and Mitiq 1.0 and
later support 3.12. Dropping 3.10 and adding 3.12 is the next step and is not done.

## Security

| Area | Standard | Enforced by |
| --- | --- | --- |
| Static security rules | [Bandit](https://bandit.readthedocs.io/)'s checks | ruff `S` in CI |
| Known vulnerable packages | [Python Packaging Advisory Database](https://github.com/pypa/advisory-database) | `pip-audit`, weekly and when a dependency changes |
| Risk list | [OWASP Top 10:2025](https://owasp.org/Top10/2025/) | Used as the checklist in review |

## Repository

| Area | Standard | Enforced by |
| --- | --- | --- |
| Commit messages and pull request titles | [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) | Review |
| Workflow permissions | [GitHub's secure use reference](https://docs.github.com/en/actions/reference/security/secure-use): the token can only read, and no action comes from a third party | `permissions:` in every workflow in `.github/workflows` |
| Licence | [SPDX](https://spdx.org/licenses/) identifier in the README, full text in `LICENSE` | Review |
