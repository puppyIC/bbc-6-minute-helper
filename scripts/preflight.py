import argparse
import subprocess
import sys


def run_step(name, cmd):
    print(f"[RUN] {name}: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    if result.returncode != 0:
        print(f"[FAIL] {name} (exit {result.returncode})")
        return False
    print(f"[OK] {name}")
    return True


def main():
    parser = argparse.ArgumentParser(description="Run preflight checks before sync/deploy")
    parser.add_argument("--notes-dir", default="data/notes", help="Notes directory to validate")
    parser.add_argument("--skip-tests", action="store_true", help="Skip pytest")
    args = parser.parse_args()

    steps = [
        ("validate-notes", [sys.executable, "scripts/validate_notes.py", "--dir", args.notes_dir]),
    ]
    if not args.skip_tests:
        steps.append(("pytest", [sys.executable, "-m", "pytest", "-q"]))

    for name, cmd in steps:
        if not run_step(name, cmd):
            return 1

    print("Preflight checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
