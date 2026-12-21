import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))

from htmod import load_release
from htmod.lifecycle import Lifecycle, build_plan, inspect_status
from htmod.migration import load_catalog, normalize_to_pristine
from htmod.patch import PatchRunner, PatchState, StateError
from htmod.pe import PEImage
from htmod.runner import load_binary_mods
from tools import build_windows_release

TARGET = "prism3d.exe"
PRISTINE = "5a8f94da924b05620e2a69daa09682dae3cab6b301ddc463b54f5750b514bddd"
ESTONIAN = "4f7b19abd89dca5c993300f3fa94063e4bfd7ac7cc80f15d8a15d6189311c16e"
SELECTIONS = {
    "stock": (),
    "cap": ("frame_cap",),
    "cursor": ("ui_cursor",),
    "cap_cursor": ("frame_cap", "ui_cursor"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prism_source():
    return build_windows_release.default_test_base_file(Path(TARGET)).read_bytes()


def estonian_prism_source():
    from tests.test_frame_cap_sdk import estonian_prism_source as source
    return source()


def make_prism(selected):
    release = load_release(ROOT)
    mods = load_binary_mods(release, ("frame_cap", "ui_cursor"))
    images = {TARGET: bytearray(prism_source())}
    chosen = [mod for mod in mods if mod.id in selected]
    if chosen:
        PatchRunner(images).apply(chosen)
    return bytes(images[TARGET])


class UICursorBinaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = load_release(ROOT)
        cls.original = prism_source()

    def apply(self, data=None):
        mod = load_binary_mods(self.release, ("ui_cursor",))[0]
        images = {TARGET: bytearray(self.original if data is None else data)}
        PatchRunner(images).apply([mod])
        return images[TARGET]

    def test_manifest_is_independent_and_default_enabled(self):
        self.assertIn("ui_cursor", self.release.mods)
        manifest = self.release.mods["ui_cursor"]
        self.assertEqual(manifest.version, "0.3.6")
        self.assertEqual(manifest.kind, "binary")
        self.assertEqual(manifest.target, TARGET)
        self.assertEqual(manifest.handler, "ui_cursor")
        self.assertEqual(manifest.source_sha256, PRISTINE)
        self.assertTrue(manifest.setup["default"])
        self.assertEqual(manifest.requires, ())
        self.assertEqual(manifest.conflicts, ())
        self.assertNotEqual(manifest.id, "frame_cap")
        self.assertNotEqual(manifest.id, "ui_keyboard")

    def test_binary_layout_preserves_absolute_cursor_camera_and_event_instructions(self):
        from modpack.mods.ui_cursor import patch as cursor
        mod = load_binary_mods(self.release, ("ui_cursor",))[0]
        self.assertEqual(mod.inspect_bytes(self.original), PatchState.ORIGINAL)
        image = PEImage.parse(self.original)
        x_offset = image.va_to_offset(cursor.X_HOOK_VA, len(cursor.X_ORIGINAL))
        y_offset = image.va_to_offset(cursor.Y_HOOK_VA, len(cursor.Y_ORIGINAL))
        self.assertEqual(self.original[x_offset:x_offset + len(cursor.X_ORIGINAL)], cursor.X_ORIGINAL)
        self.assertEqual(self.original[y_offset:y_offset + len(cursor.Y_ORIGINAL)], cursor.Y_ORIGINAL)
        self.assertEqual(cursor.X_ORIGINAL, bytes.fromhex("d84508518d54241c"))
        self.assertEqual(cursor.Y_ORIGINAL, bytes.fromhex("d8450cd91d24d54800"))

        patched = self.apply()
        patched_image = PEImage.parse(patched)
        section = patched_image.section(".htcur")
        self.assertEqual((section.virtual_size, section.raw_size, section.flags), (0x1000, 0x1000, 0xE0000020))
        base = patched_image.image_base + section.virtual_address
        x_wrapper, y_wrapper = cursor.build_wrappers(base)
        self.assertEqual(len(x_wrapper), 21)
        self.assertEqual(len(y_wrapper), 22)
        self.assertIn(bytes.fromhex("d94508d80d540f4400dec1"), x_wrapper)
        self.assertIn(cursor.X_ORIGINAL[3:], x_wrapper)
        self.assertIn(bytes.fromhex("d9450cd80d540f4400dec1"), y_wrapper)
        self.assertIn(cursor.Y_ORIGINAL[3:], y_wrapper)
        self.assertEqual(mod.inspect_bytes(patched), PatchState.PATCHED)

        for address, size in ((0x4075E1, 27), (0x407721, 28), (0x407607, 6), (0x407624, 7)):
            offset = image.va_to_offset(address, size)
            self.assertEqual(patched[offset:offset + size], self.original[offset:offset + size], hex(address))
        PatchRunner({TARGET: patched}).restore([mod])
        self.assertEqual(patched, self.original)

    def test_foreign_states_refuse_mutation(self):
        mod = load_binary_mods(self.release, ("ui_cursor",))[0]
        patched = self.apply()
        cases = []
        for address in (0x407611, 0x40762B, 0x4075E1):
            candidate = bytearray(self.original)
            candidate[PEImage.parse(candidate).va_to_offset(address)] ^= 1
            cases.append(candidate)
        cases.append(patched + b"foreign")
        payload = bytearray(patched)
        payload[PEImage.parse(payload).section(".htcur").raw_offset + 3] ^= 1
        cases.append(payload)
        unrelated = bytearray(patched)
        unrelated[PEImage.parse(unrelated).va_to_offset(0x401000)] ^= 1
        cases.append(unrelated)
        for candidate in cases:
            with self.subTest(sha256=sha(candidate)):
                before = candidate[:]
                self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
                with self.assertRaises(StateError):
                    PatchRunner({TARGET: candidate}).restore([mod])
                self.assertEqual(candidate, before)

    def test_all_four_states_compose_in_order_and_reverse_restore_exactly(self):
        mods = load_binary_mods(self.release, ("frame_cap", "ui_cursor"))
        golden = json.loads((ROOT / "tests/golden/v3.json").read_text(encoding="utf-8"))["prism3d"]
        for name, selected in SELECTIONS.items():
            with self.subTest(state=name):
                images = {TARGET: bytearray(self.original)}
                chosen = [mod for mod in mods if mod.id in selected]
                if chosen:
                    PatchRunner(images).apply(chosen)
                self.assertEqual(sha(images[TARGET]), golden[name])
                states = PatchRunner(images).check(mods)
                for mod in mods:
                    self.assertEqual(states[mod.id], PatchState.PATCHED if mod in chosen else PatchState.ORIGINAL)
                if name == "cap_cursor":
                    image = PEImage.parse(images[TARGET])
                    self.assertEqual([section.name for section in image.sections[-2:]], [".htfps", ".htcur"])
                    before = images[TARGET][:]
                    with self.assertRaises(Exception):
                        PatchRunner(images).restore([mods[0]])
                    self.assertEqual(images[TARGET], before)
                if chosen:
                    PatchRunner(images).restore(chosen)
                self.assertEqual(images[TARGET], self.original)

    @unittest.skipUnless(
        shutil.which("i686-w64-mingw32-gcc") and shutil.which("wine"),
        "i686-w64-mingw32-gcc and Wine are required",
    )
    def test_emitted_wrappers_execute_and_scale_only_accumulation(self):
        from modpack.mods.ui_cursor import patch as cursor
        patched = self.apply()
        image = PEImage.parse(patched)
        section = image.section(".htcur")
        base = image.image_base + section.virtual_address
        x_wrapper, y_wrapper = cursor.build_wrappers(base)
        constants = {
            "WRAPPER_BASE": base,
            "X_WRAPPER_SIZE": len(x_wrapper),
            "Y_WRAPPER_SIZE": len(y_wrapper),
            "SENSITIVITY_VA": cursor.SENSITIVITY_VA,
            "CURSOR_Y_VA": cursor.CURSOR_Y_VA,
        }
        definitions = "".join(f"#define {name} 0x{value:X}u\n" for name, value in constants.items())
        byte_rows = []
        wrapper = x_wrapper + y_wrapper
        for offset in range(0, len(wrapper), 12):
            byte_rows.append(", ".join(f"0x{byte:02x}" for byte in wrapper[offset:offset + 12]))
        engine_base = cursor.X_RESUME_VA & ~0xFFF
        assembly = f""".section .engine,\"xr\"
.org 0x{cursor.X_RESUME_VA - engine_base:x}
add $4, %esp
ret
.org 0x{cursor.Y_RESUME_VA - engine_base:x}
ret
.section .sensitivity,\"rw\"
.org 0x{cursor.SENSITIVITY_VA - (cursor.SENSITIVITY_VA & ~0xFFF):x}
.global _sensitivity_storage
_sensitivity_storage:
.long 0
.section .cursor,\"rw\"
.org 0x{cursor.CURSOR_Y_VA - (cursor.CURSOR_Y_VA & ~0xFFF):x}
.global _cursor_y_storage
_cursor_y_storage:
.long 0
.section .wrapper,\"xr\"
"""
        assembly += "\n".join(".byte " + row for row in byte_rows) + "\n"
        with tempfile.TemporaryDirectory(prefix="ht-ui-cursor-wrapper-") as temporary:
            root = Path(temporary)
            (root / "ui_cursor_wrapper.h").write_text(definitions, encoding="ascii")
            stubs = root / "ui_cursor_stubs.S"
            stubs.write_text(assembly, encoding="ascii")
            executable = root / "ui_cursor_wrapper_harness.exe"
            compiled = subprocess.run(
                [
                    "i686-w64-mingw32-gcc", "-std=c99", "-O0", "-Wall", "-Wextra", "-Werror",
                    "-Wl,--image-base,0x400000", "-Wl,--section-start,.text=0x600000",
                    f"-Wl,--section-start,.engine=0x{engine_base:x}",
                    f"-Wl,--section-start,.sensitivity=0x{cursor.SENSITIVITY_VA & ~0xFFF:x}",
                    f"-Wl,--section-start,.cursor=0x{cursor.CURSOR_Y_VA & ~0xFFF:x}",
                    f"-Wl,--section-start,.wrapper=0x{base:x}",
                    "-I", str(root), str(ROOT / "tests/ui_cursor_wrapper_harness.c"),
                    str(ROOT / "tests/ui_cursor_invoke.S"), str(stubs), "-o", str(executable),
                ],
                text=True, capture_output=True, timeout=60,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            environment = os.environ.copy()
            environment.update({
                "WINEPREFIX": str(root / "wineprefix"), "WINEARCH": "win64",
                "WINEDLLOVERRIDES": "mscoree,mshtml=", "WINEDEBUG": "-all",
            })
            executed = subprocess.run(
                ["wine", str(executable)], text=True, capture_output=True, timeout=120, env=environment,
            )
            self.assertEqual(executed.returncode, 0, executed.stdout + executed.stderr)
            self.assertIn("machine-code-executed scenarios=10", executed.stdout)
            self.assertIn("event-payload-unchanged=10", executed.stdout)
            print(executed.stdout.strip())


class UICursorLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.game = Path(self.temporary.name) / "game"
        (self.game / "game/sys").mkdir(parents=True)
        (self.game / "sys").mkdir()
        self.release = load_release(ROOT)
        self.catalog = load_catalog(ROOT / "modpack/migrations.json")
        self.golden = json.loads((ROOT / "tests/golden/v3.json").read_text(encoding="utf-8"))

    def write_sources(self, executable):
        (self.game / TARGET).write_bytes(executable)
        (self.game / "game/sys/game.dll").write_bytes(
            build_windows_release.default_test_base_file(Path("game/sys/game.dll")).read_bytes()
        )
        (self.game / "sys/dx8.dll").write_bytes(
            build_windows_release.default_test_base_file(Path("sys/dx8.dll")).read_bytes()
        )

    def test_lifecycle_recognizes_four_states_and_restores_exact_incoming(self):
        for name, selected in SELECTIONS.items():
            with self.subTest(status=name):
                self.write_sources(make_prism(selected))
                report = inspect_status(self.release, self.game, self.catalog)
                target = next(item for item in report.targets if item.target == TARGET)
                self.assertEqual((target.state, target.variant, target.components), ("current", name, selected))
        for name in ("cursor", "cap_cursor"):
            selected = SELECTIONS[name]
            for lineage, source in (("canonical", prism_source()), ("estonian", estonian_prism_source())):
                with self.subTest(restore=name, lineage=lineage):
                    shutil.rmtree(self.game)
                    (self.game / "game/sys").mkdir(parents=True)
                    (self.game / "sys").mkdir()
                    self.write_sources(source)
                    service = Lifecycle(self.release, self.game, self.catalog)
                    applied = service.apply(requested=selected, exact=True)
                    self.assertEqual(applied.status, "installed")
                    self.assertEqual(sha((self.game / TARGET).read_bytes()), self.golden["prism3d"][name])
                    removed = service.remove(all=True)
                    self.assertEqual(removed.status, "removed")
                    self.assertEqual((self.game / TARGET).read_bytes(), source)

    def test_exact_plan_and_apply_cover_each_combination(self):
        for name, selected in SELECTIONS.items():
            with self.subTest(state=name):
                shutil.rmtree(self.game)
                (self.game / "game/sys").mkdir(parents=True)
                (self.game / "sys").mkdir()
                self.write_sources(prism_source())
                plan = build_plan(self.release, self.game, self.catalog, selected, exact=True)
                if selected:
                    change = next(item for item in plan.binary_changes if item.target == TARGET)
                    self.assertEqual((change.variant, change.components), (name, selected))
                result = Lifecycle(self.release, self.game, self.catalog).apply(plan)
                self.assertEqual(sha((self.game / TARGET).read_bytes()), self.golden["prism3d"][name])
                self.assertEqual(result.status, "no_op" if name == "stock" else "installed")

    def test_release_builder_and_catalog_cover_all_four_states_and_released_cap(self):
        payloads = build_windows_release.build_prism3d_payloads(
            build_windows_release.default_test_base_file(Path(TARGET))
        )
        self.assertEqual(set(payloads), set(SELECTIONS))
        self.assertEqual(payloads["cap"]["sha256"], "38bd905e7493326788d5e02ff790ce92eac43c7b533b1f9e8dc185ae5de92a63")
        sources = self.catalog["targets"][TARGET]["sources"]
        for name, record in payloads.items():
            with self.subTest(state=name):
                self.assertIn(record["sha256"], sources)
                data = make_prism(SELECTIONS[name])
                self.assertEqual(normalize_to_pristine(data, TARGET, self.catalog), prism_source())
        build_windows_release.validate_migration_catalog(
            self.catalog, self.release,
            build_windows_release.default_test_base_file(Path("game/sys/game.dll")),
            build_windows_release.default_test_base_file(Path("sys/dx8.dll")),
            build_windows_release.build_game_variants(build_windows_release.default_test_base_file(Path("game/sys/game.dll"))),
            build_windows_release.build_dx8_payloads(build_windows_release.default_test_base_file(Path("sys/dx8.dll"))),
            payloads, build_windows_release.default_test_base_file(Path(TARGET)),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
