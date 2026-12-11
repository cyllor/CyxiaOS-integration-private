#!/usr/bin/env python3
"""Proposed R301 read-only host diagnostics. No production patch or remote actions."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = "68747b257fde136d7cf981f96bde708ee6fd911c"
TREE = "778a5e7e08992cac0560df27fdf57d7735b6999f"
BLOBS = {
    "crates/posix/src/futex.rs": "37cb403aef003ee9f2ef2cf49c9b60478efd0dda",
    "crates/posix/src/lib.rs": "b5e15dcb55b7fe437b11196c862ed6e19135322b",
    "crates/posix/Cargo.toml": "64c6b5c66e2cd8e3427b40222670b6d981000c2c",
    "Cargo.lock": "446b501726f62d157e4c790ec96c7c3908adb448",
}
HASHES = {
    "futex_diagnostics.rs": "64c9e827552fff3ac06e5bc22a0b203cda67c5732610e7b40b320fee3a458dd2",
    "run_futex_diagnostics.py": "28c491bd33ac10e04a9497c267cf406a54fd5ad9280f7feb69c415f40f716ab4",
    "run_robust_diagnostics.py": "b0d699028c27a7731e57b13010b4a96e0834f159dda928c8002b3e4c2dce7055",
    "r286_futex_exit_binding.rs": "c647615d191c3a369f41b6b257f6c2215b93211be9a82987a7ebff2ba22d0406",
    "run_diagnostic.py": "27065528e21234fb81cd6dd3f864bd25d25e9e7657f065475b083dc85230f0e7"
}
INPUTS = Path(__file__).resolve().parent
COMMON = ["cargo", "+1.95.0", "test", "--locked", "--offline", "--target",
          "x86_64-unknown-linux-gnu", "-p", "cyxia-posix", "--features",
          "futex-candidate"]

def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: run_r301.py ISOLATED_CHECKOUT")
    root = Path(sys.argv[1]).resolve(strict=True)
    if INPUTS == root or root in INPUTS.parents:
        raise SystemExit("REFUSE: inputs must be outside checkout")
    def git(*args, env=None):
        return subprocess.check_output(["git", "-C", str(root), *args],
                                       text=True, env=env).strip()
    def check():
        if (git("rev-parse", "--show-toplevel") != str(root)
                or git("rev-parse", "HEAD") != BASE
                or git("rev-parse", "HEAD^{tree}") != TREE
                or git("status", "--porcelain", "--untracked-files=all")):
            raise SystemExit("REFUSE: exact clean checkout required")
        for path, expected in BLOBS.items():
            if git("hash-object", "--", path) != expected:
                raise SystemExit("REFUSE: preimage " + path)
    check()
    data = {}
    for name, expected in HASHES.items():
        p = INPUTS / name
        if p.is_symlink() or not p.is_file():
            raise SystemExit("REFUSE: input " + name)
        data[name] = p.read_bytes()
        if hashlib.sha256(data[name]).hexdigest() != expected:
            raise SystemExit("REFUSE: input digest " + name)
    robust = next(ast.literal_eval(n.value) for n in ast.parse(data["run_robust_diagnostics.py"]).body
                  if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == "FIXTURE" for t in n.targets))
    cases = [
        ("existing-29", None, None, ["--lib", "futex::tests::", "--", "--test-threads=1"]),
        ("r260", "r260_futex_diagnostics", data["futex_diagnostics.rs"],
         ["--test", "r260_futex_diagnostics", "--", "--test-threads=1"]),
        ("r265", "r265_robust_diagnostics", robust.encode("utf-8"),
         ["--test", "r265_robust_diagnostics", "--", "--nocapture", "--test-threads=1"]),
        ("r286", "r286_futex_exit_binding", data["r286_futex_exit_binding.rs"],
         ["--test", "r286_futex_exit_binding", "--", "--nocapture", "--test-threads=1"]),
    ]
    for _, name, _, _ in cases:
        if name:
            p = root / "crates/posix/tests" / (name + ".rs")
            if not p.parent.is_dir() or p.exists() or p.is_symlink():
                raise SystemExit("REFUSE: target " + str(p))
    results = []
    with tempfile.TemporaryDirectory(prefix="r301-target-") as target:
        env = {**os.environ, "CARGO_INCREMENTAL": "0", "CARGO_NET_OFFLINE": "true",
               "CARGO_TARGET_DIR": target}
        for case, name, fixture, suffix in cases:
            check()
            path = None
            if name:
                path = root / "crates/posix/tests" / (name + ".rs")
                with path.open("xb") as f:
                    f.write(fixture)
            try:
                test_tree = TREE
                if path is not None:
                    with tempfile.TemporaryDirectory(prefix="r301-index-") as tmp:
                        idx = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
                        git("read-tree", "HEAD", env=idx)
                        git("add", "--", str(path.relative_to(root)), env=idx)
                        test_tree = git("write-tree", env=idx)
                argv = COMMON + suffix
                record = {"case": case, "base": BASE, "source_tree": TREE,
                          "test_tree": test_tree, "argv": argv,
                          "fixture_sha256": None if fixture is None else hashlib.sha256(fixture).hexdigest()}
                print(json.dumps(record, sort_keys=True), flush=True)
                try:
                    result = subprocess.run(argv, cwd=root, env=env, timeout=600)
                    record.update(exit_code=result.returncode, status="COMPLETED")
                except subprocess.TimeoutExpired:
                    record.update(exit_code=None, status="TIMEOUT_UNKNOWN")
                except OSError as e:
                    record.update(exit_code=None, status="EXECUTION_ERROR", error=str(e))
                print(json.dumps(record, sort_keys=True), flush=True)
                results.append(record)
            finally:
                if path is not None:
                    path.unlink()
                check()
    print(json.dumps({"results": results, "source_after": BASE,
                      "tree_after": TREE, "formal_verdict": False}, sort_keys=True), flush=True)
    return 0 if all(r["exit_code"] == 0 for r in results) else 1

if __name__ == "__main__":
    sys.exit(main())
