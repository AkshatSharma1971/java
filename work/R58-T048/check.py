#!/usr/bin/env python3
"""Coursework evidence checker for R58-T048 (Baffling Birthdays).

Run from the repository root:
    python3 work/R58-T048/check.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def find_repo_root() -> Path:
    current = Path(__file__).resolve().parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists() and (candidate / "config.json").is_file():
            return candidate
    raise RuntimeError(f"Unable to locate repository root from {current}")


def detect_java_env() -> dict[str, str]:
    env = os.environ.copy()
    candidates = [
        env.get("JAVA_HOME"),
        "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home",
        "/Users/akshatsharma/.gemini/antigravity/scratch/jdk21/Contents/Home",
    ]
    for cand in candidates:
        if cand and (Path(cand) / "bin" / "java").is_file():
            env["JAVA_HOME"] = cand
            env["PATH"] = f"{Path(cand) / 'bin'}:{env.get('PATH', '')}"
            return env
    return env


def run_cmd(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def build_fixture_exercise(base_dir: Path) -> Path:
    ex_dir = base_dir / "baffling-birthdays"
    (ex_dir / "src" / "main" / "java").mkdir(parents=True)
    (ex_dir / "src" / "test" / "java").mkdir(parents=True)
    (ex_dir / ".meta" / "src" / "reference" / "java").mkdir(parents=True)
    (ex_dir / "src" / "main" / "java" / "BafflingBirthdays.java").write_text("class BafflingBirthdays {}\n", encoding="utf-8")
    (ex_dir / "src" / "test" / "java" / "BafflingBirthdaysTest.java").write_text("public class BafflingBirthdaysTest {}\n", encoding="utf-8")
    (ex_dir / ".meta" / "src" / "reference" / "java" / "BafflingBirthdays.java").write_text("class BafflingBirthdays {}\n", encoding="utf-8")
    (base_dir / "outside.java").write_text("// outside\n", encoding="utf-8")
    return ex_dir


def parse_junit_xml(results_dir: Path) -> dict[str, int]:
    xml_files = sorted(results_dir.glob("TEST-*.xml"))
    if not xml_files:
        raise AssertionError(f"No JUnit XML reports found in {results_dir}")

    total = 0
    failures = 0
    errors = 0
    skipped = 0
    for xml_file in xml_files:
        root = ET.parse(xml_file).getroot()
        total += int(root.attrib.get("tests", 0))
        failures += int(root.attrib.get("failures", 0))
        errors += int(root.attrib.get("errors", 0))
        skipped += int(root.attrib.get("skipped", 0))

    executed = total - skipped
    passed = executed - failures - errors
    return {
        "total": total,
        "executed": executed,
        "passed": passed,
        "failed": failures,
        "errors": errors,
        "skipped": skipped,
    }


def main() -> int:
    repo_root = find_repo_root()
    work_dir = repo_root / "work" / "R58-T048"
    checker_script = repo_root / "tools" / "course_checks" / "r58-t048.py"
    exercise_dir = repo_root / "exercises" / "practice" / "baffling-birthdays"
    config_path = exercise_dir / ".meta" / "config.json"
    maintenance_doc = repo_root / "docs" / "maintenance" / "baffling-birthdays.md"

    for required in (checker_script, exercise_dir, config_path, maintenance_doc):
        if not required.exists():
            print(f"[FAIL] Required path missing: {required}", file=sys.stderr)
            return 1

    java_env = detect_java_env()

    # 1. Collect tool versions
    java_ver = run_cmd(["java", "-version"], repo_root, env=java_env)
    javac_ver = run_cmd(["javac", "-version"], repo_root, env=java_env)
    gradle_ver = run_cmd(["./gradlew", "--version"], exercise_dir, env=java_env)
    tool_versions_text = (
        f"OS: {platform.platform()}\n"
        f"Python: {sys.version.splitlines()[0]}\n"
        f"JAVA_HOME: {java_env.get('JAVA_HOME', '(unset)')}\n\n"
        f"java -version (rc={java_ver.returncode}):\n{java_ver.stderr or java_ver.stdout}\n"
        f"javac -version (rc={javac_ver.returncode}):\n{javac_ver.stdout or javac_ver.stderr}\n"
        f"./gradlew --version (rc={gradle_ver.returncode}):\n{gradle_ver.stdout}\n"
    )
    (work_dir / "tool-versions.txt").write_text(tool_versions_text, encoding="utf-8")

    # 2. Run reusable checker (real config + built-in fixtures)
    reusable_cmd = [sys.executable, str(checker_script)]
    reusable_res = run_cmd(reusable_cmd, repo_root)
    if reusable_res.returncode != 0:
        print(f"[FAIL] Reusable checker failed (rc={reusable_res.returncode}):\n{reusable_res.stderr}", file=sys.stderr)
        return 1

    # 3. Verify real configuration explicitly
    real_cfg_cmd = [sys.executable, str(checker_script), "--skip-fixtures"]
    real_cfg_res = run_cmd(real_cfg_cmd, repo_root)
    if real_cfg_res.returncode != 0:
        print(f"[FAIL] Real configuration check failed:\n{real_cfg_res.stderr}", file=sys.stderr)
        return 1
    (work_dir / "config-validation.txt").write_text(
        f"Command: {' '.join(real_cfg_cmd)}\nReturn code: {real_cfg_res.returncode}\n\n"
        f"STDOUT:\n{real_cfg_res.stdout}\nSTDERR:\n{real_cfg_res.stderr}\n",
        encoding="utf-8",
    )

    # 4. Run and verify all three invalid fixtures independently
    fixture_logs: list[str] = []
    with tempfile.TemporaryDirectory(prefix="r58_t048_check_fixtures_") as tmp:
        tmp_path = Path(tmp)
        cases = [
            (
                "missing_reference",
                {
                    "files": {
                        "solution": ["src/main/java/BafflingBirthdays.java"],
                        "test": ["src/test/java/BafflingBirthdaysTest.java"],
                        "example": [".meta/src/reference/java/MissingReference.java"],
                    }
                },
                ("category=missing_file", "role=example"),
            ),
            (
                "missing_test",
                {
                    "files": {
                        "solution": ["src/main/java/BafflingBirthdays.java"],
                        "test": ["src/test/java/MissingTest.java"],
                        "example": [".meta/src/reference/java/BafflingBirthdays.java"],
                    }
                },
                ("category=missing_file", "role=test"),
            ),
            (
                "outside_exercise",
                {
                    "files": {
                        "solution": ["../outside.java"],
                        "test": ["src/test/java/BafflingBirthdaysTest.java"],
                        "example": [".meta/src/reference/java/BafflingBirthdays.java"],
                    }
                },
                ("category=path_traversal", "role=solution"),
            ),
        ]

        for name, payload, expected_tokens in cases:
            ex_dir = build_fixture_exercise(tmp_path / name)
            cfg_file = ex_dir / ".meta" / "config.json"
            cfg_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            cmd = [
                sys.executable,
                str(checker_script),
                "--exercise-dir",
                str(ex_dir),
                "--config",
                str(cfg_file),
                "--skip-fixtures",
            ]
            res = run_cmd(cmd, repo_root)
            if res.returncode == 0:
                print(f"[FAIL] Fixture '{name}' unexpectedly returned 0", file=sys.stderr)
                return 1
            combined = res.stdout + "\n" + res.stderr
            for tok in expected_tokens:
                if tok not in combined:
                    print(f"[FAIL] Fixture '{name}' missing expected token '{tok}' in output:\n{combined}", file=sys.stderr)
                    return 1
            fixture_logs.append(
                f"=== Fixture: {name} ===\n"
                f"Return code: {res.returncode}\n"
                f"Expected tokens: {', '.join(expected_tokens)}\n"
                f"STDERR:\n{res.stderr.strip()}\n"
            )

    (work_dir / "invalid-fixtures.txt").write_text("\n".join(fixture_logs), encoding="utf-8")

    # 5. Reference-based Gradle execution in disposable temporary copy
    config_data = json.loads(config_path.read_text(encoding="utf-8"))
    solution_rel = config_data["files"]["solution"][0]
    example_rel = config_data["files"]["example"][0]

    with tempfile.TemporaryDirectory(prefix="r58_t048_gradle_") as tmp_gradle:
        scratch_ex = Path(tmp_gradle) / "baffling-birthdays"
        shutil.copytree(exercise_dir, scratch_ex, symlinks=True)

        # Substitute maintained reference into src/main/java ONLY in scratch copy
        shutil.copy2(scratch_ex / example_rel, scratch_ex / solution_rel)

        gradle_cmd = ["./gradlew", "test", "--no-daemon"]
        gradle_res = run_cmd(gradle_cmd, scratch_ex, env=java_env)
        (work_dir / "reference-test-output.txt").write_text(
            f"Command: {' '.join(gradle_cmd)} (in temporary copy)\n"
            f"Return code: {gradle_res.returncode}\n\n"
            f"STDOUT:\n{gradle_res.stdout}\n"
            f"STDERR:\n{gradle_res.stderr}\n",
            encoding="utf-8",
        )
        if gradle_res.returncode != 0:
            print(f"[FAIL] Gradle test failed in scratch copy (rc={gradle_res.returncode}):\n{gradle_res.stderr}", file=sys.stderr)
            return 1

        counts = parse_junit_xml(scratch_ex / "build" / "test-results" / "test")
        if counts["total"] <= 0 or counts["executed"] <= 0 or counts["failed"] != 0 or counts["errors"] != 0:
            print(f"[FAIL] Invalid JUnit test counts: {counts}", file=sys.stderr)
            return 1

    # 6. Verify real working tree exercise files were not modified
    git_ex_status = run_cmd(["git", "status", "--porcelain", "--", "exercises/practice/baffling-birthdays"], repo_root)
    if git_ex_status.returncode != 0 or git_ex_status.stdout.strip() != "":
        print(f"[FAIL] Exercise working tree was modified:\n{git_ex_status.stdout}", file=sys.stderr)
        return 1

    # 7. Write remaining evidence files
    (work_dir / "test-inputs.txt").write_text(
        "1. python3 tools/course_checks/r58-t048.py\n"
        "2. python3 tools/course_checks/r58-t048.py --skip-fixtures\n"
        "3. Invalid fixture 1: missing reference (.meta/src/reference/java/MissingReference.java)\n"
        "4. Invalid fixture 2: missing test (src/test/java/MissingTest.java)\n"
        "5. Invalid fixture 3: outside-exercise path (../outside.java)\n"
        "6. Temporary copy ./gradlew test --no-daemon with files.example[0] copied over files.solution[0]\n",
        encoding="utf-8",
    )

    (work_dir / "test-summary.txt").write_text(
        f"Total tests:    {counts['total']}\n"
        f"Executed tests: {counts['executed']}\n"
        f"Passed tests:   {counts['passed']}\n"
        f"Failed tests:   {counts['failed']}\n"
        f"Errors:         {counts['errors']}\n"
        f"Skipped tests:  {counts['skipped']}\n"
        f"Gradle rc:      {gradle_res.returncode}\n",
        encoding="utf-8",
    )

    (work_dir / "actual-results.txt").write_text(
        "Actual Results for R58-T048\n\n"
        f"1. Reusable checker return code: {reusable_res.returncode}\n"
        f"2. Real config check return code: {real_cfg_res.returncode}\n"
        "3. Invalid fixtures: all 3 returned non-zero with expected error categories and roles.\n"
        f"4. Reference-based Gradle run return code: {gradle_res.returncode}\n"
        f"5. JUnit XML counts: total={counts['total']}, executed={counts['executed']}, "
        f"passed={counts['passed']}, failed={counts['failed']}, errors={counts['errors']}, skipped={counts['skipped']}\n"
        "6. Working-tree preservation: exercises/practice/baffling-birthdays git status is clean.\n"
        "7. Overall verdict: ALL ASSERTIONS PASSED\n",
        encoding="utf-8",
    )

    print("R58-T048 check.py: ALL ASSERTIONS PASSED")
    print(f"JUnit summary: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
