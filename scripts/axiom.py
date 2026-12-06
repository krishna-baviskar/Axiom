"""Cross-platform developer workflow runner for AXIOM."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
API_DIR = REPO_ROOT / "apps" / "api"
WEB_DIR = REPO_ROOT / "apps" / "web"


def _python_exe() -> str:
    win_venv = API_DIR / ".venv" / "Scripts" / "python.exe"
    posix_venv = API_DIR / ".venv" / "bin" / "python"
    if win_venv.exists():
        return str(win_venv)
    if posix_venv.exists():
        return str(posix_venv)
    return sys.executable


def _npm_exe() -> str:
    return "npm.cmd" if os.name == "nt" else "npm"


def _run(cmd: list[str], cwd: Path) -> None:
    print(f"+ ({cwd.relative_to(REPO_ROOT) if cwd != REPO_ROOT else '.'}) {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True)


def cmd_migrate() -> None:
    _run([_python_exe(), "-m", "alembic", "upgrade", "head"], API_DIR)


def cmd_sync_contracts() -> None:
    _run([_python_exe(), str(REPO_ROOT / "scripts" / "export_openapi.py")], REPO_ROOT)
    openapi_ts_js = WEB_DIR / "node_modules" / "openapi-typescript" / "bin" / "cli.js"
    if not openapi_ts_js.exists():
        raise RuntimeError(
            "openapi-typescript not installed in apps/web/node_modules. Run `npm --prefix apps/web install` first."
        )
    schema_in = REPO_ROOT / "packages" / "contracts" / "openapi.json"
    dts_out = REPO_ROOT / "packages" / "contracts" / "src" / "api-schema.d.ts"
    _run(["node", str(openapi_ts_js), str(schema_in), "-o", str(dts_out)], REPO_ROOT)


def cmd_test() -> None:
    _run([_python_exe(), "-m", "pytest", "tests", "-v"], API_DIR)
    _run([_npm_exe(), "--prefix", str(WEB_DIR), "run", "test"], REPO_ROOT)


def cmd_lint() -> None:
    _run([_python_exe(), "-m", "compileall", "-q", "axiom", "tests"], API_DIR)
    _run([_npm_exe(), "--prefix", str(WEB_DIR), "run", "typecheck"], REPO_ROOT)
    _run([_npm_exe(), "--prefix", str(WEB_DIR), "run", "lint"], REPO_ROOT)


def cmd_build() -> None:
    cmd_sync_contracts()
    _run([_npm_exe(), "--prefix", str(WEB_DIR), "run", "build"], REPO_ROOT)


def cmd_audit_deps() -> None:
    print("+ Checking Python package dependency graph (pip check)...")
    subprocess.run([_python_exe(), "-m", "pip", "check"], cwd=API_DIR, check=False)
    print("+ Checking frontend lockfile vulnerability audit (npm audit --omit=dev --audit-level=high)...")
    subprocess.run(
        [_npm_exe(), "--prefix", str(WEB_DIR), "audit", "--omit=dev", "--audit-level=high"],
        cwd=REPO_ROOT,
        check=False,
    )


def cmd_benchmark() -> None:
    _run(
        [
            _python_exe(),
            str(REPO_ROOT / "benchmarks" / "run_benchmark.py"),
            "--suite",
            "all",
        ],
        REPO_ROOT,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="AXIOM developer workflow CLI")
    parser.add_argument(
        "command",
        choices=["migrate", "sync-contracts", "test", "lint", "build", "audit-deps", "benchmark"],
    )
    args = parser.parse_args()
    handlers = {
        "migrate": cmd_migrate,
        "sync-contracts": cmd_sync_contracts,
        "test": cmd_test,
        "lint": cmd_lint,
        "build": cmd_build,
        "audit-deps": cmd_audit_deps,
        "benchmark": cmd_benchmark,
    }
    handlers[args.command]()


if __name__ == "__main__":
    main()
