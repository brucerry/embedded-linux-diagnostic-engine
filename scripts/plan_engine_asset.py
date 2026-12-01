"""Compare Engine asset metadata with reported target facts. Never deploy."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from check_hub_evidence import check, parse, read_bounded
from release_manifest import MAX_ASSET, MAX_MANIFEST, TARGETS, identity, open_regular

ASSETS = {arch: (name, triple, libc) for name, arch, triple, libc, _ in TARGETS}
LOADER = "/lib64/ld-linux-x86-64.so.2"
LIB_NAME = re.compile(r"[A-Za-z0-9._+-]{1,64}")
VERSION = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,4}){1,2}")


def version(value):
    check(type(value) is str and VERSION.fullmatch(value), "invalid glibc version")
    parts = [int(p) for p in value.split(".")]
    return tuple(parts + [0] * (3 - len(parts)))


def asset_preview(manifest, os_target, arch, glibc=None, loader=None, libraries=()):
    check(type(manifest) is dict and type(manifest.get("schema_version")) is int
          and manifest["schema_version"] == 1
          and manifest.get("project") == "embedded-linux-diagnostic-engine"
          and type(manifest.get("source_commit")) is str
          and re.fullmatch(r"[0-9a-f]{40}", manifest["source_commit"])
          and type(manifest.get("version")) is str
          and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?",
                           manifest["version"]) and len(manifest["version"]) <= 64,
          "unsupported Engine manifest")
    rows = manifest.get("assets")
    check(type(rows) is list and len(rows) == len(ASSETS), "invalid asset collection")
    assets = {}
    for row in rows:
        check(type(row) is dict and type(row.get("architecture")) is str
              and row["architecture"] in ASSETS and row["architecture"] not in assets,
              "invalid or repeated asset architecture")
        machine = row["architecture"]
        name, triple, libc = ASSETS[machine]
        check(row.get("file") == name and row.get("executable") == "eld-engine"
              and row.get("os") == "linux" and row.get("declared_rust_target") == triple
              and row.get("declared_build_libc") == libc
              and type(row.get("bytes")) is int and 0 < row["bytes"] <= MAX_ASSET
              and type(row.get("sha256")) is str and re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
              and row.get("verification") == "binary_inspected"
              and row.get("qualified_targets") == [], "invalid inspected asset entry")
        needed = row.get("needed")
        check(type(needed) is list and len(needed) <= 32
              and all(type(n) is str and LIB_NAME.fullmatch(n) for n in needed)
              and len(set(needed)) == len(needed), "invalid direct library list")
        if machine == "aarch64":
            check(row.get("linkage") == "static" and row.get("interpreter") is None
                  and row.get("min_direct_glibc") is None and row.get("runtime_libc") is None
                  and not needed, "invalid static asset metadata")
        else:
            check(row.get("linkage") == "dynamic" and row.get("interpreter") == LOADER
                  and row.get("runtime_libc") == "glibc" and "libc.so.6" in needed,
                  "invalid dynamic asset metadata")
            version(row.get("min_direct_glibc"))
        assets[machine] = row

    result = {"preview_schema_version": 1, "execution": "none", "provenance": "not_verified",
              "qualification": "not_declared", "deployment": "not_authorized", "asset": None}
    reason = None
    if os_target != "linux" or arch not in assets:
        reason = "unsupported_target"
    elif arch == "x86_64":
        row = assets[arch]
        if not glibc or not loader:
            reason = "missing_runtime_facts"
        elif loader != LOADER:
            reason = "incompatible_loader"
        elif version(glibc) < version(row["min_direct_glibc"]):
            reason = "glibc_below_direct_floor"
        elif not set(row["needed"]).issubset(libraries):
            reason = "missing_direct_library_confirmation"
    if reason:
        return {**result, "status": reason}
    row = assets[arch]
    return {**result, "status": "metadata_candidate",
            "asset": {k: row[k] for k in ("file", "sha256", "bytes")}}


def staging_preview(asset, facts):
    """Evaluate supplied staging observations, not their trustworthiness."""
    check(type(facts) is dict and set(facts) == {
        "private", "writable", "mount_executable", "available_bytes"
    }, "invalid staging observations")
    for key in ("private", "writable", "mount_executable"):
        check(facts[key] is None or type(facts[key]) is bool, "invalid " + key)
    free = facts["available_bytes"]
    check(free is None or (type(free) is int and 0 <= free <= (1 << 63) - 1),
          "invalid available_bytes")
    if asset is None:
        return "no_metadata_candidate"
    for key, reason in (("private", "not_private"), ("writable", "not_writable"),
                        ("mount_executable", "noexec_mount")):
        if facts[key] is False:
            return reason
    if free is not None and free < asset["bytes"]:
        return "insufficient_space_for_asset"
    if any(value is None for value in facts.values()):
        return "missing_staging_facts"
    return "observed_staging_requirements_met"


def selected_input(raw, expected_sha256, maximum, label):
    check(type(raw) is bytes and 0 < len(raw) <= maximum, f"invalid {label} byte size")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None:
        check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
              f"expected lowercase {label} SHA-256")
        check(digest == expected_sha256, f"{label} differs from selected SHA-256")
    return parse(raw), {
        "sha256": digest,
        "digest_selection": "matched" if expected_sha256 is not None else "unbound",
    }


def selected_manifest(raw, expected_sha256=None):
    return selected_input(raw, expected_sha256, MAX_MANIFEST, "manifest")


def verify_selected_release(manifest, expected_version, expected_commit):
    check(type(expected_version) is str and 1 <= len(expected_version) <= 64,
          "invalid independently selected release version")
    check(type(expected_commit) is str and re.fullmatch(r"[0-9a-f]{40}", expected_commit),
          "expected independently selected full source commit")
    check(manifest.get("version") == expected_version and manifest.get("source_commit") == expected_commit,
          "manifest differs from selected release version or source commit")


def verify_selected_binary(path, asset):
    """Match selected local bytes without executing, staging, or granting provenance."""
    check(asset is not None, "no compatible metadata candidate for local binary")
    path = Path(path)
    check(path.name == asset["file"], "local binary name differs from selected asset")
    stream, before = open_regular(path, MAX_ASSET)
    with stream:
        check(before.st_size == asset["bytes"], "local binary length differs from selected asset")
        sha, n = hashlib.sha256(), 0
        while data := stream.read(1024 * 1024):
            n += len(data)
            check(n <= before.st_size, "local binary grew while reading")
            sha.update(data)
        check(n == before.st_size and identity(before) == identity(os.fstat(stream.fileno()))
              == identity(path.lstat()), "local binary changed while reading")
        check(sha.hexdigest() == asset["sha256"], "local binary digest differs from selected asset")
    return {"status": "matches_selected_bytes", "bytes": n, "sha256": sha.hexdigest(),
            "execution": "none", "provenance": "not_verified", "deployment": "not_authorized"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--manifest", required=True)
    cli.add_argument("--manifest-sha256", help="independently selected manifest SHA-256")
    cli.add_argument("--expected-version", help="independently selected release tag, paired with commit")
    cli.add_argument("--expected-source-commit", help="independently selected exact 40-digit commit")
    cli.add_argument("--asset-file", help="optionally read and verify the exact local candidate bytes")
    cli.add_argument("--target-os", required=True)
    cli.add_argument("--target-arch", required=True)
    cli.add_argument("--glibc")
    cli.add_argument("--loader")
    cli.add_argument("--library", action="append", default=[])
    cli.add_argument("--staging-facts", help="optional JSON observations for the selected staging directory")
    cli.add_argument("--staging-facts-sha256", help="independently selected staging observation SHA-256")
    args = cli.parse_args()
    if (args.expected_version is None) != (args.expected_source_commit is None):
        cli.error("--expected-version and --expected-source-commit must be used together")
    if args.expected_source_commit is not None and args.manifest_sha256 is None:
        cli.error("release selection requires --manifest-sha256")
    if args.expected_source_commit is not None and not re.fullmatch(r"[0-9a-f]{40}", args.expected_source_commit):
        cli.error("expected independently selected full source commit")
    if args.asset_file is not None and args.expected_source_commit is None:
        cli.error("--asset-file requires an independently selected release, source, and manifest digest")
    if args.staging_facts_sha256 is not None and args.staging_facts is None:
        cli.error("--staging-facts-sha256 requires --staging-facts")
    for flag, value in (("--manifest-sha256", args.manifest_sha256),
                        ("--staging-facts-sha256", args.staging_facts_sha256)):
        if value is not None and not re.fullmatch(r"[0-9a-f]{64}", value):
            cli.error(f"{flag} requires 64 lowercase hexadecimal digits")
    try:
        manifest, selection = selected_manifest(read_bounded(args.manifest), args.manifest_sha256)
        if args.expected_source_commit is not None:
            verify_selected_release(manifest, args.expected_version, args.expected_source_commit)
            selection["release_selection"] = "matched"
        result = asset_preview(manifest, args.target_os, args.target_arch,
                               args.glibc, args.loader, args.library)
        result["manifest"] = selection
        blocked_payload = args.asset_file is not None and result["asset"] is None
        if blocked_payload:
            result["asset_payload"] = {
                "status": "not_checked_incompatible_target", "execution": "none",
                "provenance": "not_verified", "deployment": "not_authorized",
            }
        elif args.asset_file is not None:
            result["asset_payload"] = verify_selected_binary(args.asset_file, result["asset"])
        if args.staging_facts:
            facts, selection = selected_input(read_bounded(args.staging_facts),
                                              args.staging_facts_sha256, 4096,
                                              "staging observations")
            result["staging_status"] = staging_preview(result["asset"], facts)
            result["staging_facts"] = selection
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"invalid asset metadata: {exc}\n")
    print(json.dumps(result, sort_keys=True))
    return 1 if blocked_payload else 0


if __name__ == "__main__":
    raise SystemExit(main())
