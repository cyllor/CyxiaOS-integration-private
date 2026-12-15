#!/usr/bin/env python3
import hashlib
import json
import pathlib
import shutil
import sys

EXPECTED = {
    "a64", "sve", "sme", "sme-fa64", "neon-shared", "neon-dp", "neon-ls",
    "vfp", "vfp-uncond", "m-nocp", "mve", "a32", "a32-uncond", "t32", "t16"
}
EXPECTED = {"decode-" + name + ".c.inc" for name in EXPECTED}

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return {"sha256": h.hexdigest(), "bytes": path.stat().st_size}

def collect(build, dest):
    files = [f for f in sorted(build.rglob("decode-*.c.inc")) if f.name in EXPECTED]
    found = {f.name for f in files}
    assert found == EXPECTED, sorted(EXPECTED - found)
    result = {}
    for f in files:
        rel = f.relative_to(build)
        target = dest / "generated" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)
        result[str(rel)] = digest(target)
    (dest / "manifest.json").write_text(json.dumps({
        "generated": result,
        "binary": digest(dest / "qemu-system-aarch64"),
        "text": digest(dest / "qemu.text.bin"),
        "applied_patch": digest(dest / "applied.patch"),
    }, indent=2, sort_keys=True) + "\n")

if sys.argv[1] == "--collect":
    collect(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]))
else:
    root = pathlib.Path(sys.argv[1])
    first, second = [json.loads((root / ("seed-" + s) / "manifest.json").read_text()) for s in ("1", "42")]
    for seed, manifest in (("1", first), ("42", second)):
        dest = root / ("seed-" + seed)
        for rel, record in manifest["generated"].items():
            assert digest(dest / "generated" / rel) == record
        assert digest(dest / "qemu-system-aarch64") == manifest["binary"]
        assert digest(dest / "qemu.text.bin") == manifest["text"]
        assert digest(dest / "applied.patch") == manifest["applied_patch"]
    result = {
        "scope": "HOST_TOOLCHAIN_DIAGNOSTIC_ONLY",
        "guest_executed": False,
        "formal_verdict": False,
        "seeds": [1, 42],
        "generated_match": first["generated"] == second["generated"],
        "same_applied_patch": first["applied_patch"] == second["applied_patch"],
        "text_match": first["text"] == second["text"],
        "full_binary_match": first["binary"] == second["binary"],
        "first": first, "second": second
    }
    (root / "comparison.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    if not (result["same_applied_patch"] and result["generated_match"] and result["full_binary_match"]):
        sys.exit(1)
