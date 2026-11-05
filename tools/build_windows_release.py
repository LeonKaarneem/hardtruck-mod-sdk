#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "sdk"))

from htmod import PatchError, Selection, load_release
from htmod.migration import load_catalog
from htmod.patch import PatchRunner, PatchState
from htmod.runner import load_binary_mods, materialize_data, verify_pristine_images
from tools.build_windows_patcher import BuildError as PatcherBuildError, verify_pe64

TEMPLATE_ROOT = PROJECT_ROOT / "tools/templates"
PRISTINE_GAME_SHA256 = "eb01589a2f6c05e67623a26994b0167df20536e976012f0d470ed526e54292e3"
PRISTINE_DX8_SHA256 = "7dcdca3c8c01dd03650507da1264d5322f8d8f3587f731201dc0e0e49dbbd66c"
PRISTINE_PRISM3D_SHA256 = "5a8f94da924b05620e2a69daa09682dae3cab6b301ddc463b54f5750b514bddd"
ESTONIAN_PRISM3D_SHA256 = "4f7b19abd89dca5c993300f3fa94063e4bfd7ac7cc80f15d8a15d6189311c16e"
ESTONIAN_GAME_SHA256 = "d943600154c27be3f6ea8162e375c69bc27c477ab5bfc29c7ceebc8221c17653"
ESTONIAN_DX8_SHA256 = "7452e60974df84e533709fd80187931fa5a201073916e79fa1a22fb512665070"


class BuildError(Exception):
    pass


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_game_variants(source):
    release = load_release(PROJECT_ROOT)
    game_components = tuple(
        mod_id for mod_id, mod in release.mods.items()
        if mod.kind == "binary" and mod.target == "game/sys/game.dll"
    )
    non_game_components = tuple(
        mod_id for mod_id in release.mods
        if mod_id not in game_components
        and not any(required in game_components for required in release.mods[mod_id].requires)
    )
    pristine = source.read_bytes()
    verify_pristine_images(release, {"game/sys/game.dll": pristine})
    game_mods = load_binary_mods(release, game_components)
    variants = {}
    hashes = set()
    pristine_hash = hashlib.sha256(pristine).hexdigest()

    for name, variant in release.game_variants.items():
        selected = variant.components
        Selection(selected + non_game_components).validate(release.mods)
        selected_mods = [mod for mod in game_mods if mod.id in selected]
        images = {"game/sys/game.dll": bytearray(pristine)}
        runner = PatchRunner(images)
        if selected_mods:
            runner.apply(selected_mods)

        states = runner.check(game_mods)
        for mod in game_mods:
            expected = PatchState.PATCHED if mod.id in selected else PatchState.ORIGINAL
            if states[mod.id] != expected:
                raise BuildError(f"game variant {name} has unexpected {mod.id} state {states[mod.id].value}")
        payload_hash = hashlib.sha256(images["game/sys/game.dll"]).hexdigest()
        hashes.add(payload_hash)
        variants[name] = {"sha256": payload_hash, "components": list(selected)}

        if selected_mods:
            runner.restore(selected_mods)
        if hashlib.sha256(images["game/sys/game.dll"]).hexdigest() != pristine_hash:
            raise BuildError(f"game variant {name} did not restore to pristine bytes")

    if len(hashes) != len(release.game_variants):
        raise BuildError("curated game variant payloads are not distinct")
    return variants


def build_dx8_payloads(source):
    release = load_release(PROJECT_ROOT)
    pristine = source.read_bytes()
    verify_pristine_images(release, {"sys/dx8.dll": pristine})
    mod = load_binary_mods(release, ("dx8_vsync",))[0]
    images = {"sys/dx8.dll": bytearray(pristine)}
    runner = PatchRunner(images)
    if runner.check([mod])[mod.id] != PatchState.ORIGINAL:
        raise BuildError("DX8 stock payload failed original-state verification")
    runner.apply([mod])
    if runner.check([mod])[mod.id] != PatchState.PATCHED:
        raise BuildError("DX8 vsync payload failed patched-state verification")
    vsync_hash = hashlib.sha256(images["sys/dx8.dll"]).hexdigest()
    runner.restore([mod])
    if images["sys/dx8.dll"] != pristine:
        raise BuildError("DX8 vsync patch did not restore to pristine bytes")
    return {
        "stock": {"sha256": hashlib.sha256(pristine).hexdigest()},
        "vsync": {"sha256": vsync_hash},
    }


def build_prism3d_payloads(source):
    release = load_release(PROJECT_ROOT)
    pristine = source.read_bytes()
    verify_pristine_images(release, {"prism3d.exe": pristine})
    mods = load_binary_mods(release, ("frame_cap", "ui_cursor"))
    selections = (
        ("stock", ()),
        ("cap", ("frame_cap",)),
        ("cursor", ("ui_cursor",)),
        ("cap_cursor", ("frame_cap", "ui_cursor")),
    )
    payloads = {}
    for name, selected in selections:
        images = {"prism3d.exe": bytearray(pristine)}
        runner = PatchRunner(images)
        selected_mods = [mod for mod in mods if mod.id in selected]
        if selected_mods:
            runner.apply(selected_mods)
        states = runner.check(mods)
        for mod in mods:
            expected = PatchState.PATCHED if mod.id in selected else PatchState.ORIGINAL
            if states[mod.id] != expected:
                raise BuildError(f"prism3d {name} payload has unexpected {mod.id} state {states[mod.id].value}")
        payloads[name] = {"sha256": hashlib.sha256(images["prism3d.exe"]).hexdigest()}
        if selected_mods:
            runner.restore(selected_mods)
        if images["prism3d.exe"] != pristine:
            raise BuildError(f"prism3d {name} payload did not restore to pristine bytes")
    return payloads


def validate_migration_catalog(catalog, release, game_dll, dx8_dll, game_variants, dx8, prism3d, prism3d_exe):
    expected_targets = {"game/sys/game.dll", "sys/dx8.dll", "prism3d.exe"}
    if set(catalog["targets"]) != expected_targets:
        raise BuildError("migration catalog must contain exactly all canonical targets")
    for target, source in (
        ("game/sys/game.dll", game_dll),
        ("sys/dx8.dll", dx8_dll),
        ("prism3d.exe", prism3d_exe),
    ):
        record = catalog["targets"][target]
        if record["pristine_length"] != source.stat().st_size:
            raise BuildError(f"migration target '{target}' pristine length does not match build input")
        if record["pristine_sha256"] != sha256(source):
            raise BuildError(f"migration target '{target}' pristine SHA-256 does not match build input")
    required = {
        "game/sys/game.dll": (
            {record["sha256"] for record in game_variants.values()}
            | set(release.legacy_game_sha256)
            | {ESTONIAN_GAME_SHA256}
        ),
        "sys/dx8.dll": {record["sha256"] for record in dx8.values()} | {ESTONIAN_DX8_SHA256},
        "prism3d.exe": (
            {record["sha256"] for record in prism3d.values()}
            | {ESTONIAN_PRISM3D_SHA256}
        ),
    }
    for target, hashes in required.items():
        missing = hashes - set(catalog["targets"][target]["sources"])
        if missing:
            raise BuildError(f"migration target '{target}' missing required source coverage: {sorted(missing)[0]}")


def copy_data(release, payload):
    return materialize_data(release, payload)


def build_payload_manifest(release, payload, game_variants, dx8, prism3d, game_dll, dx8_dll, prism3d_exe):
    components = {}
    data_components = {}
    for mod in release.mods.values():
        components[mod.id] = {
            "version": mod.version,
            "label": mod.setup["label"],
            "description": mod.setup["description"],
            "default": mod.setup["default"],
            "requires": list(mod.requires),
            "conflicts": list(mod.conflicts),
            "new_profile": mod.new_profile,
            "kind": mod.kind,
            "target": mod.target,
        }
        if mod.kind == "data":
            data_components[mod.id] = [
                "data/" + record.destination.removeprefix("game/usr/")
                for record in mod.files
            ]
    payloads = {
        path.relative_to(payload).as_posix(): sha256(path)
        for path in sorted(payload.rglob("*"))
        if path.is_file()
    }
    return {
        "schema_version": 3,
        "components": components,
        "sources": {
            "game_dll": {
                "path": "game/sys/game.dll",
                "sha256": sha256(game_dll),
            },
            "dx8_dll": {
                "path": "sys/dx8.dll",
                "sha256": sha256(dx8_dll),
            },
            "prism3d_exe": {
                "path": "prism3d.exe",
                "sha256": sha256(prism3d_exe),
            },
        },
        "game_variants": game_variants,
        "dx8": dx8,
        "prism3d": prism3d,
        "data_components": data_components,
        "payloads": payloads,
    }


def build_shell_manifest(release, payload, game_variants, dx8, prism3d):
    records = []

    def add(kind, relative, expected):
        if any(character in relative for character in ("\t", "\r", "\n")):
            raise BuildError(f"shell manifest path is not representable: {relative!r}")
        records.append("\t".join((kind, relative, expected)))

    for name, variant in game_variants.items():
        add("variant", f"game-{name}.dll", variant["sha256"])
    for legacy_hash in release.legacy_game_sha256:
        add("legacy-game", "-", legacy_hash)
    game_components = tuple(
        mod_id for mod_id, mod in release.mods.items()
        if mod.kind == "binary" and mod.target == "game/sys/game.dll"
    )
    install_all = [
        name for name, variant in game_variants.items()
        if tuple(variant["components"]) == game_components
    ]
    if len(install_all) != 1:
        raise BuildError("shell installer requires one curated all-game-components variant")
    add("install-game", "game/sys/game.dll", game_variants[install_all[0]]["sha256"])
    add("install-dx8", "sys/dx8.dll", dx8["vsync"]["sha256"])
    add("install-prism3d", "prism3d.exe", prism3d["cap_cursor"]["sha256"])
    add("install-mods", "-", " ".join(tuple(release.mods)))
    add("stock-dx8", "sys/dx8.dll", dx8["stock"]["sha256"])
    add("stock-prism3d", "prism3d.exe", prism3d["stock"]["sha256"])
    add("patcher", "htmod.exe", sha256(payload / "htmod.exe"))
    add("migrations", "migrations.json", sha256(payload / "migrations.json"))
    for mod in release.mods.values():
        for record in mod.files:
            relative = record.destination.removeprefix("game/usr/")
            add("data", "data/" + relative, sha256(payload / "data" / relative))
    return "\n".join(records) + "\n"


def default_test_base_file(relative):
    candidates = [PROJECT_ROOT / "test-base" / relative]
    if PROJECT_ROOT.parent.name == ".worktrees":
        candidates.append(PROJECT_ROOT.parent.parent / "test-base" / relative)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Build the Hard Truck Modern DLL-free payload")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--patcher-exe", required=True, type=Path)
    parser.add_argument("--migrations", type=Path, default=PROJECT_ROOT / "modpack/migrations.json")
    parser.add_argument(
        "--game-dll",
        type=Path,
        default=default_test_base_file(Path("game/sys/game.dll")),
    )
    parser.add_argument(
        "--dx8-dll",
        type=Path,
        default=default_test_base_file(Path("sys/dx8.dll")),
    )
    parser.add_argument(
        "--prism3d-exe",
        type=Path,
        default=default_test_base_file(Path("prism3d.exe")),
    )
    return parser.parse_args(argv)


def build(args):
    release = load_release(PROJECT_ROOT)
    if not args.game_dll.is_file():
        raise BuildError(f"pristine game DLL not found: {args.game_dll}")
    if not args.dx8_dll.is_file():
        raise BuildError(f"pristine DX8 DLL not found: {args.dx8_dll}")
    if not args.prism3d_exe.is_file():
        raise BuildError(f"pristine prism3d executable not found: {args.prism3d_exe}")
    verify_pe64(args.patcher_exe)
    catalog = load_catalog(args.migrations)
    for path, expected, label in (
        (args.game_dll, PRISTINE_GAME_SHA256, "game DLL"),
        (args.dx8_dll, PRISTINE_DX8_SHA256, "DX8 DLL"),
        (args.prism3d_exe, PRISTINE_PRISM3D_SHA256, "prism3d executable"),
    ):
        actual = sha256(path)
        if actual != expected:
            raise BuildError(
                f"{label} SHA-256 mismatch for {path}: expected {expected}, got {actual}"
            )
    variants = build_game_variants(args.game_dll)
    dx8 = build_dx8_payloads(args.dx8_dll)
    prism3d = build_prism3d_payloads(args.prism3d_exe)
    validate_migration_catalog(
        catalog, release, args.game_dll, args.dx8_dll, variants, dx8, prism3d, args.prism3d_exe,
    )
    for template in (
        TEMPLATE_ROOT / "Setup.bat",
        TEMPLATE_ROOT / "CrashReport.bat",
        TEMPLATE_ROOT / "Setup.ps1",
        TEMPLATE_ROOT / "INSTALL.sh",
        TEMPLATE_ROOT / "README.md",
    ):
        if not template.is_file():
            raise BuildError(f"installer template not found: {template}")

    output = args.output
    if output.exists() and not output.is_dir():
        raise BuildError(f"release output is not a directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{output.name}.build-", dir=output.parent) as release_temporary:
        release_temporary = Path(release_temporary)
        release_staging = release_temporary / "release"
        release_staging.mkdir()

        installer = release_staging / "installer"
        installer.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEMPLATE_ROOT / "Setup.bat", release_staging / "Setup.bat")
        shutil.copyfile(TEMPLATE_ROOT / "CrashReport.bat", release_staging / "CrashReport.bat")
        shutil.copyfile(TEMPLATE_ROOT / "Setup.ps1", installer / "Setup.ps1")
        shutil.copyfile(TEMPLATE_ROOT / "INSTALL.sh", release_staging / "INSTALL.sh")
        (release_staging / "INSTALL.sh").chmod(0o755)
        shutil.copyfile(TEMPLATE_ROOT / "README.md", release_staging / "README.md")
        with tempfile.TemporaryDirectory(prefix=".payload-build-", dir=installer) as temporary:
            temporary = Path(temporary)
            staging = temporary / "payload"
            staging.mkdir()

            copy_data(release, staging)
            shutil.copyfile(args.patcher_exe, staging / "htmod.exe")
            shutil.copyfile(args.migrations, staging / "migrations.json")
            dll_payloads = [path for path in staging.rglob("*") if path.is_file() and path.suffix.lower() == ".dll"]
            if dll_payloads:
                raise BuildError(f"refusing DLL payload in DLL-free release: {dll_payloads[0]}")
            manifest = build_payload_manifest(
                release,
                staging,
                game_variants=variants,
                dx8=dx8,
                prism3d=prism3d,
                game_dll=args.game_dll,
                dx8_dll=args.dx8_dll,
                prism3d_exe=args.prism3d_exe,
            )
            (staging / "manifest.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            (staging / "install-manifest.tsv").write_text(
                build_shell_manifest(release, staging, variants, dx8, prism3d),
                encoding="utf-8",
            )

            destination = installer / "payload"
            if destination.exists():
                shutil.rmtree(destination)
            staging.replace(destination)

        previous = release_temporary / "previous"
        try:
            if output.exists():
                output.replace(previous)
            release_staging.replace(output)
        except OSError as replacement_error:
            if previous.exists() and not output.exists():
                try:
                    previous.replace(output)
                except OSError as rollback_error:
                    recovery_root = Path(tempfile.mkdtemp(
                        prefix=f".{output.name}.recovery-",
                        dir=output.parent.resolve(),
                    ))
                    recovery = recovery_root / "release"
                    previous.replace(recovery)
                    raise BuildError(
                        f"release replacement failed ({replacement_error}); "
                        f"previous release restore failed ({rollback_error}); "
                        f"previous release preserved at {recovery}"
                    ) from rollback_error
            raise replacement_error

    game_component_count = sum(
        mod.kind == "binary" and mod.target == "game/sys/game.dll"
        for mod in release.mods.values()
    )
    print(f"Built {output / 'installer/payload'}")
    print(
        f"Verified {len(variants)} distinct game variants, "
        f"{len(variants) * game_component_count} game checks, "
        f"{len(variants)} restore cycles, 2 DX8 checks, and 8 prism3d checks"
    )


def main():
    args = parse_args()
    try:
        build(args)
    except (BuildError, PatcherBuildError, PatchError, OSError) as error:
        raise SystemExit(f"error: {error}") from error


if __name__ == "__main__":
    main()
