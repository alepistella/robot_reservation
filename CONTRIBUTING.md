# Contributing

Issues with a recording attached are the most useful: the timeline in it usually tells what happened.

Before a pull request, run every check. It needs Docker and about a minute after the build:

```bash
docker build -t robot_reservation .
docker run --rm robot_reservation tools/check.sh
```

It must end with `failed steps: 0`. After a change of the dependencies or of the tests, run also what the ROS build farm runs, with only the dependencies declared in the `package.xml` files:

```bash
docker build -f tools/farm.Dockerfile -t robot_reservation_farm .
docker run --rm robot_reservation_farm
```

It must end with `0 errors, 0 failures`. The rules of the reservation are in `rules.py`, with no ROS inside: a change of behaviour starts from a requirement in `REQUIREMENTS.md` and a test that names it. States and transitions are in `states.py` and in `DESIGN.md`, and a test keeps the two equal. Every source file carries its SPDX lines, a file that cannot is listed in `REUSE.toml`, and the licence of a contribution is Apache-2.0: `reuse lint` must find nothing. Sign every commit off with `git commit -s` ([Developer Certificate of Origin](https://developercertificate.org/)).

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `type(scope): subject`. Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html); below 1.0.0 an interface may change between minor versions. The change log of each package is its `CHANGELOG.rst`, in the format that the release tools of ROS 2 read.

## Standards

| Kind | Standard | Checked by |
|---|---|---|
| ROS 2 packages | ROS 2 developer guide and code style; REP 2004 | `tools/check.sh`, the quality declarations |
| Python | PEP 8, PEP 257, PEP 484: a docstring and type hints in every function | flake8 with the ROS 2 configuration, mypy |
| Shell scripts | Google Shell Style Guide | ShellCheck |
| Requirements | ISO/IEC/IEEE 29148, key words of BCP 14 | `test/test_requirements.py` for the traceability |
| Licences in files | SPDX identifiers, REUSE Specification 3.3 | `reuse lint` |
| Commits and versions | Conventional Commits 1.0.0, Semantic Versioning 2.0.0 | review |
