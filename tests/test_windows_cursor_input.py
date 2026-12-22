import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))

from htmod import load_release
from htmod.lifecycle import Lifecycle, inspect_status
from htmod.manifest import Selection
from htmod.migration import load_catalog, normalize_to_pristine
from htmod.patch import PatchRunner, PatchState, StateError
from htmod.pe import PEImage
from htmod.runner import load_binary_mods
from tools import build_windows_release

TARGET = "game/sys/game.dll"
GAME_COMPONENTS = ("camera", "physics", "ai", "ui_keyboard", "windows_cursor_input")


def pristine_game():
    return build_windows_release.default_test_base_file(Path(TARGET)).read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class WindowsCursorInputTestCase(unittest.TestCase):
    def patch_module(self):
        try:
            return importlib.import_module("modpack.mods.windows_cursor_input.patch")
        except ModuleNotFoundError as error:
            self.fail(f"windows_cursor_input handler is missing: {error}")

    def mod(self):
        try:
            return load_binary_mods(load_release(ROOT), ("windows_cursor_input",))[0]
        except Exception as error:
            self.fail(f"windows_cursor_input is not registered: {error}")


class WindowsCursorInputBinaryTests(WindowsCursorInputTestCase):
    def test_manifest_is_default_enabled_and_windows_cursor_requires_it(self):
        release = load_release(ROOT)
        self.assertIn("windows_cursor_input", release.mods)
        manifest = release.mods["windows_cursor_input"]
        self.assertEqual(manifest.kind, "binary")
        self.assertEqual(manifest.target, TARGET)
        self.assertEqual(manifest.handler, "windows_cursor_input")
        self.assertEqual(manifest.version, "0.3.7")
        self.assertTrue(manifest.setup["default"])
        self.assertEqual(manifest.requires, ())
        self.assertEqual(release.mods["windows_cursor"].requires, ("config", "windows_cursor_input"))
        Selection(("config", "windows_cursor_input", "windows_cursor")).validate(release.mods)
        with self.assertRaisesRegex(Exception, "windows_cursor_input"):
            Selection(("config", "windows_cursor")).validate({
                key: value for key, value in release.mods.items()
                if key != "windows_cursor_input"
            })

    def test_wrapper_layout_hooks_and_exact_restore(self):
        cursor = self.patch_module()
        original = pristine_game()
        mod = self.mod()
        self.assertEqual(mod.inspect_bytes(original), PatchState.ORIGINAL)
        image = PEImage.parse(original)
        for address, expected in cursor.HOOKS:
            offset = image.va_to_offset(address, len(expected))
            self.assertEqual(original[offset:offset + len(expected)], expected, hex(address))
        self.assertEqual(dict(cursor.HOOKS), {
            0x1006BF3F: bytes.fromhex("e9dc510000"),
            0x1006BF5F: bytes.fromhex("e9bc510000"),
            0x1006BECB: bytes.fromhex("e8c0520000"),
        })

        patched = bytearray(original)
        PatchRunner({TARGET: patched}).apply([mod])
        patched_image = PEImage.parse(patched)
        self.assertEqual(patched_image.data_directory(5), image.data_directory(5))
        section = patched_image.section(".htwci")
        self.assertEqual((section.virtual_size, section.raw_size, section.flags), (0x1000, 0x1000, 0x60000020))
        base = patched_image.image_base + section.virtual_address
        startup, pause, general = cursor.build_wrappers(base)
        self.assertEqual(len(startup), 0)
        self.assertEqual(len(pause), 57)
        self.assertEqual(len(general), 92)
        self.assertIn(bytes.fromhex("538bd9"), pause)
        self.assertIn(bytes.fromhex("5081bb48010000020000007521"), pause)
        self.assertIn(bytes.fromhex("0fb683f002000083f00150"), pause)
        self.assertIn(bytes.fromhex("6a01b8407e4000ffd0"), pause)
        self.assertIn(bytes.fromhex("50b870704000ffd0"), pause)
        self.assertTrue(pause.endswith(bytes.fromhex("83c404585bc3")))
        self.assertIn(bytes.fromhex("e8000000005a81ea"), general)
        self.assertIn(bytes.fromhex("8b042429d03dd0be0610753f538bd9ff742408"), general)
        self.assertIn(bytes.fromhex("5081bb48010000020000007521"), general)
        general_pause_offset = patched_image.va_to_offset(0x1007119F, 5)
        self.assertEqual(
            patched[general_pause_offset:general_pause_offset + 5],
            bytes.fromhex("e87cffffff"),
            "general pause API must remain stock",
        )
        self.assertEqual(mod.inspect_bytes(patched), PatchState.PATCHED)
        PatchRunner({TARGET: patched}).restore([mod])
        self.assertEqual(patched, original)

    def test_foreign_states_refuse_mutation(self):
        cursor = self.patch_module()
        original = pristine_game()
        mod = self.mod()
        patched = bytearray(original)
        PatchRunner({TARGET: patched}).apply([mod])
        cases = []
        for address, hook in cursor.HOOKS:
            candidate = bytearray(original)
            candidate[PEImage.parse(candidate).va_to_offset(address)] ^= 1
            cases.append((f"original-hook-{address:x}", candidate))
        cases.append(("trailing", patched + b"foreign"))
        section = PEImage.parse(patched).section(".htwci")
        payload = bytearray(patched)
        payload[section.raw_offset + 7] ^= 1
        cases.append(("wrapper", payload))
        padding = bytearray(patched)
        padding[section.raw_offset + 0x100] = 1
        cases.append(("padding", padding))
        for name, candidate in cases:
            with self.subTest(case=name):
                before = candidate[:]
                self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
                with self.assertRaises(StateError):
                    PatchRunner({TARGET: candidate}).restore([mod])
                self.assertEqual(candidate, before)

    def test_all_32_curated_states_compose_and_reverse_restore(self):
        release = load_release(ROOT)
        self.assertEqual(list(release.game_variants), [f"{number:05b}" for number in range(32)])
        golden = json.loads((ROOT / "tests/golden/v3.json").read_text(encoding="utf-8"))
        original = pristine_game()
        mods = load_binary_mods(release, GAME_COMPONENTS)
        hashes = set()
        for number in range(32):
            name = f"{number:05b}"
            expected_components = tuple(
                component for bit, component in enumerate(GAME_COMPONENTS)
                if number & (1 << bit)
            )
            with self.subTest(variant=name):
                self.assertEqual(release.game_variants[name].components, expected_components)
                selected = [mod for mod in mods if mod.id in expected_components]
                images = {TARGET: bytearray(original)}
                runner = PatchRunner(images)
                if selected:
                    runner.apply(selected)
                states = runner.check(mods)
                for mod in mods:
                    self.assertEqual(
                        states[mod.id],
                        PatchState.PATCHED if mod in selected else PatchState.ORIGINAL,
                    )
                digest = sha(images[TARGET])
                hashes.add(digest)
                self.assertEqual(digest, golden["game_variants"][name]["sha256"])
                if number & 16 and number & 8:
                    sections = PEImage.parse(images[TARGET]).sections
                    self.assertEqual(sections[-1].name, ".htwci")
                    self.assertIn(".uitab", [section.name for section in sections[:-1]])
                if selected:
                    runner.restore(selected)
                self.assertEqual(images[TARGET], original)
        self.assertEqual(len(hashes), 32)

    def test_migration_retains_all_old_sources_and_covers_new_states(self):
        release = load_release(ROOT)
        variants = build_windows_release.build_game_variants(
            build_windows_release.default_test_base_file(Path(TARGET))
        )
        self.assertEqual(len(variants), 32)
        catalog = load_catalog(ROOT / "modpack/migrations.json")
        sources = catalog["targets"][TARGET]["sources"]
        old_golden = {
            "eb01589a2f6c05e67623a26994b0167df20536e976012f0d470ed526e54292e3",
            "42fd32de8059823bc13361948cbc7edfb7da561b67e1968889bf5739434a81d2",
            "223f59301cdff7bd30f1b544b2c6581381347b6c6a353bd1a2bc41f39097e516",
        } | set(release.legacy_game_sha256)
        self.assertFalse(old_golden - set(sources))
        for record in variants.values():
            self.assertIn(record["sha256"], sources)
        build_windows_release.validate_migration_catalog(
            catalog, release,
            build_windows_release.default_test_base_file(Path(TARGET)),
            build_windows_release.default_test_base_file(Path("sys/dx8.dll")),
            variants,
            build_windows_release.build_dx8_payloads(
                build_windows_release.default_test_base_file(Path("sys/dx8.dll"))
            ),
            build_windows_release.build_prism3d_payloads(
                build_windows_release.default_test_base_file(Path("prism3d.exe"))
            ),
            build_windows_release.default_test_base_file(Path("prism3d.exe")),
        )

    @unittest.skipUnless(
        shutil.which("i686-w64-mingw32-gcc") and shutil.which("wine"),
        "i686-w64-mingw32-gcc and Wine are required",
    )
    def test_emitted_wrappers_execute_with_register_and_stack_guards(self):
        cursor = self.patch_module()
        original = bytearray(pristine_game())
        mod = self.mod()
        PatchRunner({TARGET: original}).apply([mod])
        image = PEImage.parse(original)
        base = image.image_base + image.section(".htwci").virtual_address
        startup, pause, general = cursor.build_wrappers(base)
        relocation_delta = -0x05BC0000
        relocated_base = base + relocation_delta
        constants = {
            "STARTUP_WRAPPER": base,
            "PAUSE_WRAPPER": base + len(startup),
            "GENERAL_WRAPPER": base + len(startup) + len(pause),
            "RELOCATED_GENERAL_WRAPPER": relocated_base + len(startup) + len(pause),
        }
        definitions = "".join(f"#define {name} 0x{value:X}u\n" for name, value in constants.items())
        wrapper = startup + pause + general
        relocated_wrapper = wrapper
        rows = [
            ", ".join(f"0x{byte:02x}" for byte in wrapper[offset:offset + 12])
            for offset in range(0, len(wrapper), 12)
        ]
        relocated_rows = [
            ", ".join(f"0x{byte:02x}" for byte in relocated_wrapper[offset:offset + 12])
            for offset in range(0, len(relocated_wrapper), 12)
        ]
        assembly = f""".section .input,\"xr\"
.org 0x{cursor.INP_SET_MOUSE_STATE_VA - 0x407000:x}
.global _inp_set_mouse_state
_inp_set_mouse_state:
mov 4(%esp), %eax
mov %eax, _last_mode
mov _sequence_count, %edx
movl $2, _sequence(,%edx,4)
incl _sequence_count
incl _input_calls
mov $0xdeadbeef, %eax
mov $0x11111111, %ecx
mov $0x22222222, %edx
ret
.org 0x{cursor.INP_SET_ACTIVE_VA - 0x407000:x}
.global _inp_set_active
_inp_set_active:
mov 4(%esp), %eax
mov %eax, _last_mode
mov _sequence_count, %edx
movl $1, _sequence(,%edx,4)
incl _sequence_count
incl _input_calls
mov $0xdeadbeef, %eax
mov $0x11111111, %ecx
mov $0x22222222, %edx
ret
.section .mode,\"rw\"
.org 0xf51
.global _input_flag
_input_flag:
.byte 0
.section .game,\"xr\"
.org 0x{cursor.GENERAL_CANCEL_RETURN_VA - 0x10060000:x}
.global _general_return
_general_return:
ret
.org 0x{cursor.PAUSE_TOGGLE_VA - 0x10060000:x}
.global _original_pause
_original_pause:
mov %ecx, _pause_object
mov _sequence_count, %edx
movl $0, _sequence(,%edx,4)
incl _sequence_count
xorb $1, 0x2f0(%ecx)
mov $0x89abcdef, %eax
ret
.org 0x{cursor.GENERAL_SETTER_VA - 0x10060000:x}
.global _original_general
_original_general:
mov %ecx, _pause_object
mov _sequence_count, %edx
movl $0, _sequence(,%edx,4)
incl _sequence_count
mov 4(%esp), %eax
mov %al, 0x2f0(%ecx)
mov $0x89abcdef, %eax
ret $4
.org 0x{0x100729BC - 0x10060000:x}
.global _cleanup_return
_cleanup_return:
ret
.section .game_relocated,\"xr\"
.org 0x{cursor.GENERAL_CANCEL_RETURN_VA - 0x10060000:x}
.global _relocated_general_return
_relocated_general_return:
ret
.org 0x{cursor.GENERAL_SETTER_VA - 0x10060000:x}
.global _relocated_original_general
_relocated_original_general:
mov %ecx, _pause_object
mov _sequence_count, %edx
movl $0, _sequence(,%edx,4)
incl _sequence_count
mov 4(%esp), %eax
mov %al, 0x2f0(%ecx)
mov $0x89abcdef, %eax
ret $4
.org 0x{0x100729BC - 0x10060000:x}
.global _relocated_cleanup_return
_relocated_cleanup_return:
ret
.section .wrapper,\"xr\"
"""
        assembly += "\n".join(".byte " + row for row in rows) + "\n"
        assembly += ".section .wrapper_relocated,\"xr\"\n"
        assembly += "\n".join(".byte " + row for row in relocated_rows) + "\n"
        assembly += """.section .bss
.align 4
.global _input_calls
.global _last_mode
.global _sequence_count
.global _sequence
.global _pause_object
_input_calls:
.space 4
_last_mode:
.space 4
_sequence_count:
.space 4
_sequence:
.space 64
_pause_object:
.space 4
"""
        with tempfile.TemporaryDirectory(prefix="ht-windows-cursor-input-") as temporary:
            root = Path(temporary)
            (root / "windows_cursor_input_wrapper.h").write_text(definitions, encoding="ascii")
            stubs = root / "windows_cursor_input_stubs.S"
            stubs.write_text(assembly, encoding="ascii")
            executable = root / "windows_cursor_input_wrapper_harness.exe"
            compiled = subprocess.run(
                [
                    "i686-w64-mingw32-gcc", "-std=c99", "-O0", "-Wall", "-Wextra", "-Werror",
                    "-Wl,--image-base,0x400000", "-Wl,--section-start,.text=0x600000",
                    "-Wl,--section-start,.input=0x407000",
                    "-Wl,--section-start,.mode=0x440000",
                    "-Wl,--section-start,.game=0x10060000",
                    "-Wl,--section-start,.game_relocated=0xa4a0000",
                    f"-Wl,--section-start,.wrapper=0x{base:x}",
                    f"-Wl,--section-start,.wrapper_relocated=0x{relocated_base:x}",
                    "-I", str(root), str(ROOT / "tests/windows_cursor_input_wrapper_harness.c"),
                    str(ROOT / "tests/windows_cursor_input_invoke.S"), str(stubs),
                    "-o", str(executable),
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
                ["wine", str(executable)], text=True, capture_output=True,
                timeout=120, env=environment,
            )
            self.assertEqual(executed.returncode, 0, executed.stdout + executed.stderr)
            self.assertIn("machine-code-executed scenarios=11", executed.stdout)
            self.assertIn("eax-preserved=11 ebx-preserved=11 stack-balanced=11", executed.stdout)
            self.assertIn("relocated-general=1 relocated-cleanup-bypass=1", executed.stdout)
            print(executed.stdout.strip())


class WindowsCursorInputLifecycleTests(WindowsCursorInputTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.game = Path(self.temporary.name) / "installation"
        (self.game / "game/sys").mkdir(parents=True)
        (self.game / "sys").mkdir()
        self.release = load_release(ROOT)
        self.catalog = load_catalog(ROOT / "modpack/migrations.json")
        (self.game / TARGET).write_bytes(pristine_game())
        (self.game / "prism3d.exe").write_bytes(
            build_windows_release.default_test_base_file(Path("prism3d.exe")).read_bytes()
        )
        (self.game / "sys/dx8.dll").write_bytes(
            build_windows_release.default_test_base_file(Path("sys/dx8.dll")).read_bytes()
        )

    def test_windows_cursor_dependency_installs_binary_and_restores_exact_incoming(self):
        self.mod()
        service = Lifecycle(self.release, self.game, self.catalog)
        result = service.apply(requested=("windows_cursor",), exact=True)
        self.assertEqual(result.status, "installed", result.errors)
        report = inspect_status(self.release, self.game, self.catalog)
        target = next(item for item in report.targets if item.target == TARGET)
        self.assertIn("windows_cursor_input", target.components)
        self.assertEqual(self.component_state(report, "windows_cursor"), "matching")
        removed = service.remove(all=True)
        self.assertEqual(removed.status, "removed", removed.errors)
        self.assertEqual((self.game / TARGET).read_bytes(), pristine_game())

    def test_estonian_windows_cursor_upgrade_restores_exact_incoming(self):
        from tests.estonian_variants import ESTONIAN_GAME_CHANGES, invert_splices
        estonian = invert_splices(pristine_game(), ESTONIAN_GAME_CHANGES)
        (self.game / TARGET).write_bytes(estonian)
        service = Lifecycle(self.release, self.game, self.catalog)
        result = service.apply(requested=("windows_cursor",), exact=True)
        self.assertEqual(result.status, "installed", result.errors)
        removed = service.remove(all=True)
        self.assertEqual(removed.status, "removed", removed.errors)
        self.assertEqual((self.game / TARGET).read_bytes(), estonian)

    def test_unselected_windows_cursor_does_not_install_input_handler(self):
        self.mod()
        service = Lifecycle(self.release, self.game, self.catalog)
        result = service.apply(requested=("config", "ui_cursor"), exact=True)
        self.assertEqual(result.status, "installed", result.errors)
        report = inspect_status(self.release, self.game, self.catalog)
        target = next(item for item in report.targets if item.target == TARGET)
        self.assertNotIn("windows_cursor_input", target.components)
        self.assertEqual((self.game / TARGET).read_bytes(), pristine_game())

    @staticmethod
    def component_state(report, mod_id):
        return next(item for item in report.components if item.id == mod_id).state


if __name__ == "__main__":
    unittest.main(verbosity=2)
