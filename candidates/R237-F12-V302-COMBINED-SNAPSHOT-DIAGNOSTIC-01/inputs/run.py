import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

SOURCE = "f5be6f1036f5e84fec1766994f09cae052dec847"
TREE = "eef0f5348c58661125833406f286b457bdbf5b7e"
TARGET = "x86_64-unknown-linux-gnu"
def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

def main():
    fixture = pathlib.Path(__file__).with_name("combined_snapshot.rs").resolve()
    assert git("rev-parse", "HEAD") == SOURCE
    assert git("rev-parse", "HEAD^{tree}") == TREE
    assert not git("status", "--porcelain", "--untracked-files=no")
    print("SOURCE", SOURCE, TREE, "FIXTURE_SHA256",
          hashlib.sha256(fixture.read_bytes()).hexdigest(), flush=True)
    subprocess.run(["rustc", "+1.95.0", "--version"], check=True)
    subprocess.run(["cargo", "+1.95.0", "--version"], check=True)
    with tempfile.TemporaryDirectory(prefix="f12-r237-") as tmp:
        target_dir = pathlib.Path(tmp) / "target"
        env = dict(os.environ, CARGO_TARGET_DIR=str(target_dir), CARGO_NET_OFFLINE="true")
        command = ["cargo", "+1.95.0", "build", "--locked", "--offline",
                   "-p", "cyxia-kernel-core", "--features", "v0301-candidate,v0302-candidate",
                   "--target", TARGET, "--message-format=json-render-diagnostics"]
        print("BUILD_ARGV", json.dumps(command), flush=True)
        run = subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True)
        print(run.stdout, end="", flush=True)
        print("BUILD_EXIT", run.returncode, flush=True)
        if run.returncode:
            return run.returncode
        libs = {}
        for line in run.stdout.splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("reason") != "compiler-artifact":
                continue
            name = record["target"]["name"]
            if name not in ("cyxia_kernel_core", "cyxia_contracts"):
                continue
            for filename in record["filenames"]:
                if filename.endswith(".rlib"):
                    libs[name] = filename
        assert set(libs) == {"cyxia_kernel_core", "cyxia_contracts"}, libs
        binary = pathlib.Path(tmp) / "combined_snapshot_test"
        compile_argv = ["rustc", "+1.95.0", "--edition=2024", "--test", str(fixture),
                        "--target", TARGET, "-L",
                        "dependency=" + str(target_dir / TARGET / "debug" / "deps"),
                        "-o", str(binary)]
        for name, path in sorted(libs.items()):
            compile_argv.extend(["--extern", name + "=" + path])
        print("FIXTURE_COMPILE_ARGV", json.dumps(compile_argv), flush=True)
        rc = subprocess.run(compile_argv, env=env).returncode
        print("FIXTURE_COMPILE_EXIT", rc, flush=True)
        if rc:
            return rc
        rc = subprocess.run([str(binary), "--nocapture", "--test-threads=1"], env=env).returncode
        print("FIXTURE_TEST_EXIT", rc, flush=True)
        assert not git("status", "--porcelain", "--untracked-files=no")
        return rc
if __name__ == "__main__":
    sys.exit(main())
