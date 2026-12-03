import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_local_folders_not_tracked() -> None:
    out = subprocess.run(
        ["git", "ls-files", "scenarios/local", "local"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert set(out) <= {"scenarios/local/README.md"}, out


def test_local_folders_are_ignored() -> None:
    for probe in ("scenarios/local/x/scenario.yaml", "local/sessions/x/log.md"):
        r = subprocess.run(["git", "check-ignore", "-q", probe], cwd=ROOT)
        assert r.returncode == 0, f"{probe} is not gitignored"


def test_local_readme_is_not_ignored() -> None:
    r = subprocess.run(["git", "check-ignore", "-q", "scenarios/local/README.md"], cwd=ROOT)
    assert r.returncode == 1, "scenarios/local/README.md must be committable"
