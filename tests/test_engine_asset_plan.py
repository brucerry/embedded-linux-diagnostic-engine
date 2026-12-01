import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plan_engine_asset import ASSETS, LOADER, open_regular, asset_preview, staging_preview, verify_selected_binary, verify_selected_release


def fixture():
    rows = []
    for arch, (name, triple, libc) in ASSETS.items():
        dynamic = arch == "x86_64"
        rows.append({
            "architecture": arch, "file": name, "os": "linux", "executable": "eld-engine",
            "bytes": 1024, "sha256": "a" * 64, "verification": "binary_inspected",
            "qualified_targets": [], "declared_rust_target": triple, "declared_build_libc": libc,
            "linkage": "dynamic" if dynamic else "static", "runtime_libc": "glibc" if dynamic else None,
            "interpreter": LOADER if dynamic else None, "min_direct_glibc": "2.34" if dynamic else None,
            "needed": ["libc.so.6", "libgcc_s.so.1"] if dynamic else [],
        })
    return {"schema_version": 1, "project": "embedded-linux-diagnostic-engine",
            "source_commit": "f" * 40, "version": "v0.3.0", "assets": rows}


class AssetPreview(unittest.TestCase):
    def test_static_metadata_is_not_qualification(self):
        result = asset_preview(fixture(), "linux", "aarch64")
        self.assertEqual(result["status"], "metadata_candidate")
        self.assertEqual(result["asset"]["file"], "eld-engine-linux-aarch64-musl")
        self.assertEqual(result["provenance"], "not_verified")
        self.assertEqual(result["deployment"], "not_authorized")
        self.assertEqual(result["qualification"], "not_declared")

    def test_local_payload_matches_bytes_only_and_rejects_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "eld-engine-linux-aarch64-musl"
            other = Path(tmp) / "target-data"
            raw = b"inert diagnostic input"
            a = {"file": p.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            p.write_bytes(raw)
            r = verify_selected_binary(p, a)
            self.assertEqual((r["status"], r["execution"], r["deployment"]),
                             ("matches_selected_bytes", "none", "not_authorized"))
            p.write_bytes(raw[:-1] + b"x")
            with self.assertRaises(ValueError):
                verify_selected_binary(p, a)
            p.rename(other)
            p.symlink_to(other)
            with self.assertRaises(OSError):
                verify_selected_binary(p, a)

    def test_local_payload_rejects_name_replacement_during_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "eld-engine-linux-aarch64-musl"
            raw = b"inert immutable input"
            path.write_bytes(raw)
            asset = {"file": path.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

            def switch_after_open(candidate, size):
                stream, before = open_regular(candidate, size)
                candidate.rename(root / "held-original")
                candidate.write_bytes(raw)
                return stream, before

            with patch("plan_engine_asset.open_regular", side_effect=switch_after_open):
                with self.assertRaisesRegex(ValueError, "changed while reading"):
                    verify_selected_binary(path, asset)

    def test_local_payload_cli_refuses_nonregular_inputs_without_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            data = fixture()
            manifest.write_text(json.dumps(data))
            name = ASSETS["aarch64"][0]
            command = [sys.executable, "-B",
                       str(Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"),
                       "--manifest", str(manifest),
                       "--manifest-sha256", hashlib.sha256(manifest.read_bytes()).hexdigest(),
                       "--expected-version", data["version"],
                       "--expected-source-commit", data["source_commit"],
                       "--target-os", "linux", "--target-arch", "aarch64"]
            for case in ("fifo", "directory", "symlink"):
                with self.subTest(file_type=case):
                    parent = root / case
                    parent.mkdir()
                    path = parent / name
                    if case == "fifo":
                        os.mkfifo(path)
                    elif case == "directory":
                        path.mkdir()
                    else:
                        path.symlink_to(manifest)
                    result = subprocess.run(command + ["--asset-file", str(path)],
                                            timeout=3, capture_output=True)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertIn(b"invalid asset metadata:", result.stderr)
                    if case != "symlink":
                        self.assertIn(b"expected a bounded regular file", result.stderr)

    def test_independent_release_identity_rejects_stale_and_wrong_commit(self):
        data = fixture()
        verify_selected_release(data, "v0.3.0", "f" * 40)
        for version, commit in (("v0.2.9", "f" * 40), ("v0.3.0", "a" * 40), ("v0.3.0", "ffff")):
            with self.assertRaises(ValueError):
                verify_selected_release(data, version, commit)

    def test_dynamic_requires_confirmed_facts_and_numeric_floor(self):
        data = fixture()
        libs = ["libc.so.6", "libgcc_s.so.1"]
        for glibc, loader, available, expect in (
            (None, LOADER, libs, "missing_runtime_facts"),
            ("2.9", LOADER, libs, "glibc_below_direct_floor"),
            ("2.34.0", "/lib/ld-musl-x86_64.so.1", libs, "incompatible_loader"),
            ("2.34.0", LOADER, libs[:1], "missing_direct_library_confirmation"),
            ("2.34.0", LOADER, libs, "metadata_candidate"),
        ):
            with self.subTest(expect=expect):
                result = asset_preview(data, "linux", "x86_64", glibc, loader, available)
                self.assertEqual(result["status"], expect)
                self.assertEqual(result["asset"] is None, expect != "metadata_candidate")
        self.assertEqual(asset_preview(data, "darwin", "aarch64")["status"], "unsupported_target")

    def test_glibc_floor_compares_numeric_components_and_preserves_preview_boundary(self):
        for observed, required, status in (
            ("2.9", "2.34", "glibc_below_direct_floor"),
            ("2.34", "2.34", "metadata_candidate"),
            ("2.100", "2.34", "metadata_candidate"),
        ):
            with self.subTest(observed=observed, required=required):
                manifest = fixture()
                row = next(asset for asset in manifest["assets"]
                           if asset["architecture"] == "x86_64")
                row["min_direct_glibc"] = required
                outcome = asset_preview(manifest, "linux", "x86_64", observed,
                                        LOADER, libraries=row["needed"])
                self.assertEqual(outcome["status"], status)
                self.assertEqual(outcome["execution"], "none")
                self.assertEqual(outcome["deployment"], "not_authorized")
                self.assertEqual(outcome["asset"] is not None, status == "metadata_candidate")

    def test_rejects_invalid_entries(self):
        for key, value in (("file", "../eld-engine"), ("bytes", True),
                           ("qualified_targets", ["unreviewed-board"]),
                           ("runtime_libc", "musl"), ("sha256", "?")):
            with self.subTest(field=key), self.assertRaises(ValueError):
                data = fixture()
                data["assets"][0][key] = value
                asset_preview(data, "linux", "aarch64")
        data = fixture()
        data["assets"][1] = copy.deepcopy(data["assets"][0])
        with self.assertRaises(ValueError):
            asset_preview(data, "linux", "aarch64")

    def test_staging_status_only_evaluates_observed_facts(self):
        preview = asset_preview(fixture(), "linux", "aarch64")
        asset = preview["asset"]
        ready = dict(private=True, writable=True, mount_executable=True, available_bytes=1024)
        for patch, expected in (
            ({}, "observed_staging_requirements_met"),
            ({"private": False}, "not_private"),
            ({"writable": False}, "not_writable"),
            ({"mount_executable": False}, "noexec_mount"),
            ({"available_bytes": 1023}, "insufficient_space_for_asset"),
            ({"available_bytes": None}, "missing_staging_facts"),
            ({"mount_executable": None}, "missing_staging_facts"),
            ({"private": None, "mount_executable": False}, "noexec_mount"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(staging_preview(asset, {**ready, **patch}), expected)
        self.assertEqual(staging_preview(None, ready), "no_metadata_candidate")
        self.assertEqual(preview["deployment"], "not_authorized")

    def test_rejects_invalid_staging_observations(self):
        asset = asset_preview(fixture(), "linux", "aarch64")["asset"]
        ready = dict(private=True, writable=True, mount_executable=True, available_bytes=1024)
        for patch in ({"private": 1}, {"writable": "yes"}, {"available_bytes": True},
                      {"available_bytes": -1}, {"available_bytes": 1 << 63}, {"extra": False}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                staging_preview(asset, {**ready, **patch})

class AssetPreviewCli(unittest.TestCase):
    def test_incompatible_local_asset_preserves_the_target_refusal(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "manifest.json"
            raw = json.dumps(fixture()).encode()
            manifest.write_bytes(raw)
            script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
            rejected = subprocess.run(
                [sys.executable, "-B", str(script), "--manifest", str(manifest),
                 "--manifest-sha256", hashlib.sha256(raw).hexdigest(),
                 "--expected-version", "v0.3.0", "--expected-source-commit", "f" * 40,
                 "--target-os", "linux", "--target-arch", "x86_64",
                 "--glibc", "2.1", "--loader", "/lib64/ld-linux-x86-64.so.2",
                 "--asset-file", str(root / "missing-asset")],
                capture_output=True, text=True,
            )
            self.assertEqual(rejected.returncode, 1)
            self.assertEqual(rejected.stderr, "")
            record = json.loads(rejected.stdout)
            self.assertEqual(record["status"], "glibc_below_direct_floor")
            self.assertIsNone(record["asset"])
            self.assertEqual(record["asset_payload"]["status"], "not_checked_incompatible_target")
            self.assertEqual(record["deployment"], "not_authorized")

    def test_cli_local_binary_verification_checks_bytes_without_deployment(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            manifest = root / "asset-manifest.json"
            binary = root / "eld-engine-linux-aarch64-musl"
            data = b"inert file which must not be executed"
            binary.write_bytes(data)
            published = fixture()
            row = next(x for x in published["assets"] if x["architecture"] == "aarch64")
            row.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            saved = json.dumps(published).encode()
            manifest.write_bytes(saved)
            pin = hashlib.sha256(saved).hexdigest()
            script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
            common = [sys.executable, "-B", str(script), "--manifest", str(manifest),
                      "--manifest-sha256", pin, "--target-os", "linux",
                      "--target-arch", "aarch64", "--asset-file", str(binary)]
            selections = ["--expected-version", "v0.3.0", "--expected-source-commit", "f"*40]
            no_source = subprocess.run(common, capture_output=True, text=True)
            self.assertNotEqual(no_source.returncode, 0)
            self.assertEqual(no_source.stdout, "")
            good = subprocess.run([*common, *selections], capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            payload = json.loads(good.stdout)["asset_payload"]
            self.assertEqual(payload["sha256"], row["sha256"])
            self.assertEqual(payload["status"], "matches_selected_bytes")
            self.assertEqual(payload["execution"], "none")
            self.assertEqual(payload["deployment"], "not_authorized")
            binary.write_bytes(data[:-1] + b"!")
            wrong = subprocess.run([*common, *selections], capture_output=True, text=True)
            self.assertNotEqual(wrong.returncode, 0)
            self.assertEqual(wrong.stdout, "")

    def test_release_identity_checks_cli_fail_closed_before_selection(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "manifest.json"
            raw = json.dumps(fixture()).encode()
            path.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
            base = [sys.executable, "-B", str(script), "--manifest", str(path),
                    "--target-os", "linux", "--target-arch", "aarch64"]
            pin = ["--manifest-sha256", digest]
            identity = ["--expected-version", "v0.3.0", "--expected-source-commit", "f"*40]
            good = subprocess.run([*base, *pin, *identity], capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            result = json.loads(good.stdout)
            self.assertEqual(result["manifest"]["release_selection"], "matched")
            self.assertEqual(result["status"], "metadata_candidate")
            self.assertEqual(result["deployment"], "not_authorized")
            for args in (identity, [*pin, *identity[:2]], [*pin, *identity[:3], "a"*40],
                         [*pin, "--expected-version", "v0.2.1", *identity[2:]],
                         ["--manifest-sha256", "0"*64, *identity]):
                with self.subTest(args=args):
                    bad = subprocess.run([*base, *args], capture_output=True, text=True)
                    self.assertNotEqual(bad.returncode, 0)
                    self.assertEqual(bad.stdout, "")

    def test_empty_supplied_commit_cannot_skip_pre_io_release_selection_gate(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp) / "never-read"
            run = subprocess.run(
                [sys.executable, "-B", str(script), "--manifest", str(absent),
                 "--expected-version", "v0.3.0", "--expected-source-commit", "",
                 "--target-os", "linux", "--target-arch", "aarch64"],
                capture_output=True, text=True, timeout=5,
            )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("release selection requires --manifest-sha256", run.stderr)
        self.assertNotIn("No such file", run.stderr)

    def test_abbreviated_release_commit_refuses_before_manifest_read(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp) / "never-read"
            run = subprocess.run(
                [sys.executable, "-B", str(script), "--manifest", str(absent),
                 "--manifest-sha256", "a" * 64, "--expected-version", "v0.3.0",
                 "--expected-source-commit", "f" * 12,
                 "--target-os", "linux", "--target-arch", "aarch64"],
                capture_output=True, text=True, timeout=5,
            )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("expected independently selected full source commit", run.stderr)
        self.assertNotIn("No such file", run.stderr)

    def test_malformed_digests_refuse_before_opening_inputs(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = [sys.executable, "-B", str(script),
                    "--manifest", str(root / "unread-manifest"),
                    "--staging-facts", str(root / "unread-staging"),
                    "--target-os", "linux", "--target-arch", "aarch64"]
            for flag in ("--manifest-sha256", "--staging-facts-sha256"):
                for value in ("", "c" * 63, "A" * 64):
                    with self.subTest(flag=flag, length=len(value)):
                        run = subprocess.run([*base, flag, value], timeout=3,
                                             capture_output=True, text=True)
                        self.assertEqual(run.returncode, 2)
                        self.assertEqual(run.stdout, "")
                        self.assertIn(f"{flag} requires 64 lowercase hexadecimal digits",
                                      run.stderr)
                        self.assertNotIn("No such file", run.stderr)

    def test_staged_facts_and_manifest_bound_as_separate_cli_inputs(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            manifest, staging = root / "manifest.json", root / "staging.json"

            def write(path, value):
                raw = json.dumps(value).encode()
                path.write_bytes(raw)
                return hashlib.sha256(raw).hexdigest()

            mh = write(manifest, fixture())
            sh = write(staging, {"private": True, "writable": True,
                                 "mount_executable": False, "available_bytes": 2048})
            script = Path(__file__).resolve().parents[1] / "scripts" / "plan_engine_asset.py"
            cli = [sys.executable, "-B", str(script), "--manifest", str(manifest),
                   "--target-os", "linux", "--target-arch", "aarch64",
                   "--manifest-sha256", mh]

            def run(*extra):
                return subprocess.run([*cli, *extra], check=False, capture_output=True, text=True)

            result = run("--staging-facts", str(staging), "--staging-facts-sha256", sh)
            self.assertEqual(result.returncode, 0, result.stderr)
            r = json.loads(result.stdout)
            self.assertEqual(r["manifest"], {"digest_selection": "matched", "sha256": mh})
            self.assertEqual(r["staging_facts"], {"digest_selection": "matched", "sha256": sh})
            self.assertEqual(r["staging_status"], "noexec_mount")
            self.assertEqual(r["deployment"], "not_authorized")
            for extra in (("--staging-facts-sha256", sh),
                          ("--staging-facts", str(staging), "--staging-facts-sha256", mh)):
                with self.subTest(extra=extra):
                    invalid = run(*extra)
                    self.assertNotEqual(invalid.returncode, 0)
                    self.assertEqual(invalid.stdout, "")
