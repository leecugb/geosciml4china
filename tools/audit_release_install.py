#!/usr/bin/env python
"""Independently install and verify wheel and sdist release artifacts."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def run(command, *, cwd: Path, env: dict, log: Path, timeout=600) -> dict:
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=stream,
                                stderr=subprocess.STDOUT, timeout=timeout)
    return {"command": [str(x) for x in command], "cwd": str(cwd),
            "log": str(log), "returncode": result.returncode}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dist = args.dist.resolve()
    staging = args.staging.resolve()
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"install-audit output must be empty: {output}")
    output.mkdir(parents=True)
    wheel = next(dist.glob("*.whl"))
    sdist = next(dist.glob("*.tar.gz"))
    source_version = re.search(
        r"__version__\s*=\s*[\"']([^\"']+)[\"']",
        (staging / "src/geosciml4china/_version.py").read_text(encoding="utf-8"),
    ).group(1)
    results = {}
    for label, artifact in (("wheel", wheel), ("sdist", sdist)):
        work = output / label
        venv = work / "venv"
        work.mkdir(parents=True)
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        for key in list(env):
            if key.startswith("G4C_ROOT_"):
                env.pop(key, None)
        env["PYTHONIOENCODING"] = "utf-8"
        env["MPLBACKEND"] = "Agg"
        python = venv / "Scripts" / "python.exe" if os.name == "nt" else venv / "bin" / "python"
        g4c = venv / "Scripts" / "g4c.exe" if os.name == "nt" else venv / "bin" / "g4c"
        checks = []
        checks.append(run([sys.executable, "-m", "venv", "--system-site-packages", str(venv)],
                          cwd=work, env=env, log=work / "venv.log"))
        if checks[-1]["returncode"]:
            raise RuntimeError(f"venv creation failed for {label}")
        checks.append(run([str(python), "-m", "pip", "install", "--no-deps", str(artifact)],
                          cwd=work, env=env, log=work / "install.log"))
        checks.append(run([str(python), "-m", "pip", "check"], cwd=work,
                          env=env, log=work / "pip-check.log"))
        checks.append(run([str(python), "-I", "-c",
                           "import geosciml4china; print(geosciml4china.__version__); "
                           "print(geosciml4china.__file__)"],
                          cwd=work, env=env, log=work / "import.log"))
        checks.append(run([str(python), "-I", "-m", "geosciml4china.cli", "--version"], cwd=work, env=env,
                          log=work / "version.log"))
        checks.append(run([str(python), "-I", "-m", "geosciml4china.cli", "data"], cwd=work, env=env, log=work / "data.log"))
        checks.append(run([str(python), "-I", "-m", "pytest", "-q",
                           "--ignore=tests/test_td_project_audit.py",
                           "--junitxml=" + str(work / "pytest.xml")],
                          cwd=staging, env=env, log=work / "pytest.log"))
        checks.append(run([str(python), "-I", str(staging / "examples/public_smoke.py"),
                           "--output", str(work / "smoke")],
                          cwd=work, env=env, log=work / "smoke.log"))
        checks.append(run([str(python), "-I", str(staging / "tools/replay_public.py"),
                           "--output", str(work / "replay")],
                          cwd=work, env=env, log=work / "replay.log"))
        if any(check["returncode"] for check in checks):
            results[label] = {"pass": False, "checks": checks}
            continue
        import_text = (work / "import.log").read_text(encoding="utf-8", errors="replace")
        replay_text = (work / "replay.log").read_text(encoding="utf-8", errors="replace")
        results[label] = {
            "pass": True,
            "artifact": str(artifact),
            "version_verified": source_version in import_text,
            "isolated_import_verified": "site-packages" in import_text and str(staging) not in import_text,
            "public_replay_pass": '"pass": true' in replay_text or '"pass":true' in replay_text,
            "checks": checks,
        }
        results[label]["pass"] = all((
            results[label]["version_verified"],
            results[label]["isolated_import_verified"],
            results[label]["public_replay_pass"],
        ))
    report = {
        "schema": "geosciml4china/install-acceptance/v1",
        "version": source_version,
        "installation_mode": "venv --system-site-packages; pip install --no-deps; no network",
        "python": sys.executable,
        "results": results,
        "pass": all(item["pass"] for item in results.values()) and len(results) == 2,
    }
    (output / "install_acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "output": str(output),
                      "wheel": results["wheel"]["pass"], "sdist": results["sdist"]["pass"]}, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
