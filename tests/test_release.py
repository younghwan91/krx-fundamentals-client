"""배포 태그는 pyproject 버전과 같아야 publish.yml 을 통과한다 — CHANGELOG 도 같은 버전을 적는다."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_changelog_latest_release_matches_pyproject_version():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    headings = re.findall(r"^## (\S+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    released = [h for h in headings if h != "다음"]  # "## 다음 버전" 은 아직 배포 전
    assert released[0] == version


def test_package_ships_type_information():
    assert (ROOT / "src" / "krx_fundamentals_client" / "py.typed").is_file()


def test_release_build_tools_are_pinned():
    constraints = (ROOT / ".github" / "build-constraints.txt").read_text(encoding="utf-8")
    pinned = {line.split("==")[0] for line in constraints.splitlines() if "==" in line}
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    backends = {re.split(r"[<>=]", r)[0] for r in pyproject["build-system"]["requires"]}
    assert backends | {"build", "twine"} <= pinned
