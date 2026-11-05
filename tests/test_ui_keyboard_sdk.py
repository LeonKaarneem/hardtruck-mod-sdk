import hashlib
import importlib.util
import struct
import sys
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))
sys.path.insert(0, str(ROOT / "tests"))

from htmod.errors import StateError
from htmod.patch import PatchRunner, PatchState
from htmod.pe import PEImage
from htmod import load_release
from htmod.runner import load_binary_mods
from test_camera_sdk import pristine_game


LEGACY_HASHES = {
    "0000": "eb01589a2f6c05e67623a26994b0167df20536e976012f0d470ed526e54292e3",
    "0001": "434d44bb5d354e46200f0f6db32fd723d9181a11bedc339261f0e89d4ffc8370",
    "0010": "b27816cfec9d99f877db3da33081b5b059d736ba3a4aad223da9536291e6c6e9",
    "0011": "e22b204f62a80115d5cd5a66152130da1dd50317499782acf34bc3843fc26f20",
    "0100": "b24dd16859d02ba13e022399ad3d11ac7174c734fdc0b052da854dc715c02432",
    "0101": "7d397bea5851fafc7e55ee59640d01044f7f4edaf01ddfffbfeabd945bdd3b5e",
    "0110": "a98cb455f390e426054bf092799db6185f0721e6a3781cbf3e55f472f262ab97",
    "0111": "8f91917465e7866066e89305ae21c7118c2199aa219218f380f81f187dd31eff",
}
WRAPPER_SHA256 = "1c880a863afd349f3a00e0d4e1cf141baf2ef341ffc852e275b0ee8d0c5ea9ec"
RELEASE_030_UI_HASHES = {
    "1000": "c4d445c785f1dca932c40248606d8a5ff8a1b2c1a061426378c52bf39cbcf438",
    "1001": "c40ae1d0cc9276181629c03065e357979f3da9bf2528ec6e04c4a8fafe35cbd6",
    "1010": "a9cff2a548efd32b94cc447f6a58691abe208bf9bb8732cf66286780e1c98232",
    "1011": "c644891a377ae7643916ec76387ed0d382e632f5152c26d69d88891546ce596c",
    "1100": "b53c85e37cc700f8cccaaf3761b164384b4134d27421e7f9252a33bca39c811c",
    "1101": "74196190a626192c805aeccb75fd5bfd5decc4f3c2c1405ab8a3d7b4fc1e3f17",
    "1110": "0c44694c264b0074f963753413b6f52b2c328c273c36355b5f88175173bcbd79",
    "1111": "42fd32de8059823bc13361948cbc7edfb7da561b67e1968889bf5739434a81d2",
}
CONTROLS_MIN_OFFSET = 0x1EBF3
CONTROLS_MAX_OFFSET = 0x1EBF8
CONTROLS_SCALE_OPERANDS = {
    0x1E2DC: bytes.fromhex("d835"),
    0x1EC6F: bytes.fromhex("d80d"),
}
SHARED_TEN_OFFSET = 0xAC3B4
SHARED_TEN_OPERAND = struct.pack("<I", 0x100AC3B4)
SOUND_CVAR_OFFSETS = (0x231FC, 0x236DF, 0x23796, 0x23B08, 0x23BA4)
SOUND_CVAR_OPERAND = struct.pack("<I", 0x100C954C)


def load_ui_module():
    path = ROOT / "modpack/mods/ui_keyboard/patch.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("ui_keyboard_sdk_handler", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UIKeyboardContractTests(unittest.TestCase):
    def require_module(self):
        module = load_ui_module()
        self.assertIsNotNone(module, "ui_keyboard handler is missing")
        return module

    def test_wrapper_is_exact_78_bytes_with_dynamic_resume_addresses(self):
        module = self.require_module()
        base = 0x100FC000
        wrapper = module.build_wrapper(base)
        self.assertEqual(len(wrapper), 78)
        self.assertEqual(hashlib.sha256(wrapper).hexdigest(), WRAPPER_SHA256)
        self.assertEqual(wrapper[:5], bytes.fromhex("8b4c240456"))
        self.assertEqual(wrapper[0x20:0x25], bytes.fromhex("b840000000"))
        self.assertEqual(wrapper[0x39:0x3E], bytes.fromhex("b880000000"))
        self.assertEqual(
            struct.unpack_from("<i", wrapper, 0x45)[0],
            0x10070E9E - (base + 0x44 + 5),
        )
        self.assertEqual(
            struct.unpack_from("<i", wrapper, 0x4A)[0],
            0x10070E27 - (base + 0x49 + 5),
        )

    def test_manifest_has_independent_pause_input_and_release_has_32_variants(self):
        release = load_release(ROOT)
        game_components = [
            mod.id for mod in release.mods.values()
            if mod.kind == "binary" and mod.target == "game/sys/game.dll"
        ]
        self.assertEqual(game_components, ["camera", "physics", "ai", "ui_keyboard", "windows_cursor_input"])
        self.assertEqual(release.mods["ui_keyboard"].requires, ("config",))
        self.assertEqual(list(release.game_variants), [f"{number:05b}" for number in range(32)])
        for name, expected_hash in LEGACY_HASHES.items():
            with self.subTest(legacy_variant=name):
                record = release.game_variants["0" + name]
                self.assertNotIn("ui_keyboard", record.components)
                self.assertEqual(record.file, f"game-0{name}.dll")

    def test_all_variants_apply_check_restore_and_preserve_legacy_hashes(self):
        release = load_release(ROOT)
        for name, record in release.game_variants.items():
            with self.subTest(variant=name):
                mods = load_binary_mods(release, record.components)
                images = {"game/sys/game.dll": bytearray(pristine_game())}
                runner = PatchRunner(images)
                if mods:
                    runner.apply(mods)
                    self.assertEqual(runner.check(mods), {mod.id: PatchState.PATCHED for mod in mods})
                digest = hashlib.sha256(images["game/sys/game.dll"]).hexdigest()
                legacy_name = name[1:]
                if not name.startswith("1") and legacy_name in LEGACY_HASHES:
                    self.assertEqual(digest, LEGACY_HASHES[legacy_name])
                if not name.startswith("1") and legacy_name in RELEASE_030_UI_HASHES:
                    self.assertNotEqual(digest, RELEASE_030_UI_HASHES[legacy_name])
                    self.assertIn(RELEASE_030_UI_HASHES[legacy_name], release.legacy_game_sha256)
                if mods:
                    runner.restore(mods)
                self.assertEqual(images["game/sys/game.dll"], pristine_game())

    def test_controls_uses_owned_hundredths_scale_and_preserves_sound_and_shared_ten(self):
        mod = load_binary_mods(load_release(ROOT), ["ui_keyboard"])[0]
        pristine = pristine_game()
        patched = bytearray(pristine)
        self.assertEqual(struct.unpack_from("<I", pristine, CONTROLS_MIN_OFFSET)[0], 5)
        self.assertEqual(struct.unpack_from("<I", pristine, CONTROLS_MAX_OFFSET)[0], 50)
        self.assertEqual(pristine[SHARED_TEN_OFFSET:SHARED_TEN_OFFSET + 4], struct.pack("<f", 10.0))
        for offset, opcode in CONTROLS_SCALE_OPERANDS.items():
            self.assertEqual(pristine[offset - 2:offset], opcode)
            self.assertEqual(pristine[offset:offset + 4], SHARED_TEN_OPERAND)
        PatchRunner({mod.target: patched}).apply([mod])
        image = PEImage.parse(patched)
        section = image.section(".uitab")
        scale_va = image.image_base + section.virtual_address + 0x50
        self.assertEqual(struct.unpack_from("<I", patched, CONTROLS_MIN_OFFSET)[0], 5)
        self.assertEqual(struct.unpack_from("<I", patched, CONTROLS_MAX_OFFSET)[0], 500)
        self.assertEqual(patched[section.raw_offset + 0x50:section.raw_offset + 0x54], struct.pack("<f", 100.0))
        for offset, opcode in CONTROLS_SCALE_OPERANDS.items():
            with self.subTest(scale_operand=hex(offset)):
                self.assertEqual(patched[offset - 2:offset], opcode)
                self.assertEqual(struct.unpack_from("<I", patched, offset)[0], scale_va)
        self.assertEqual(patched[SHARED_TEN_OFFSET:SHARED_TEN_OFFSET + 4], struct.pack("<f", 10.0))
        for offset in SOUND_CVAR_OFFSETS:
            self.assertEqual(patched[offset:offset + 4], SOUND_CVAR_OPERAND)
        PatchRunner({mod.target: patched}).restore([mod])
        self.assertEqual(patched, pristine)

    def test_controls_rejects_each_foreign_original_or_patched_operand_without_mutation(self):
        mod = load_binary_mods(load_release(ROOT), ["ui_keyboard"])[0]
        offsets = (CONTROLS_MAX_OFFSET, *CONTROLS_SCALE_OPERANDS)
        for state in (PatchState.ORIGINAL, PatchState.PATCHED):
            for offset in offsets:
                with self.subTest(state=state, offset=hex(offset)):
                    candidate = bytearray(pristine_game())
                    runner = PatchRunner({mod.target: candidate})
                    if state == PatchState.PATCHED:
                        runner.apply([mod])
                    candidate[offset] ^= 0xFF
                    before = candidate[:]
                    self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
                    with self.assertRaises(StateError):
                        if state == PatchState.ORIGINAL:
                            runner.apply([mod])
                        else:
                            runner.restore([mod])
                    self.assertEqual(candidate, before)

    def test_camera_remains_patched_with_later_uitab_and_restores_after_ui(self):
        self.require_module()
        mods = load_binary_mods(load_release(ROOT), ["camera", "physics", "ai", "ui_keyboard"])
        images = {"game/sys/game.dll": bytearray(pristine_game())}
        runner = PatchRunner(images)
        runner.apply(mods)
        self.assertEqual(runner.check(mods), {mod.id: PatchState.PATCHED for mod in mods})
        image = PEImage.parse(images["game/sys/game.dll"])
        self.assertEqual(image.sections[-2].name, ".htcam")
        self.assertEqual(image.sections[-1].name, ".uitab")
        runner.restore(mods)
        self.assertEqual(images["game/sys/game.dll"], pristine_game())

    def test_cli_validates_data_dependency_but_loads_only_binary_handlers(self):
        from htmod import cli

        mods = load_binary_mods(load_release(ROOT), ["camera", "physics", "ai", "ui_keyboard"])
        with tempfile.TemporaryDirectory() as temporary:
            game = Path(temporary) / "game"
            target = game / "game/sys/game.dll"
            target.parent.mkdir(parents=True)
            images = {"game/sys/game.dll": bytearray(pristine_game())}
            PatchRunner(images).apply(mods)
            target.write_bytes(images["game/sys/game.dll"])
            result = cli.main([
                "--root", str(ROOT), "check", "--game-dir", str(game),
                "--mod", "config", "--mod", "camera", "--mod", "physics",
                "--mod", "ai", "--mod", "ui_keyboard",
            ])
        self.assertEqual(result, 0)

    def test_foreign_hook_section_and_later_data_are_refused_without_mutation(self):
        self.require_module()
        mod = load_binary_mods(load_release(ROOT), ["ui_keyboard"])[0]
        patched = bytearray(pristine_game())
        PatchRunner({mod.target: patched}).apply([mod])
        for mutation in ("hook", "wrapper", "trailing", "unknown-later-section"):
            with self.subTest(mutation=mutation):
                candidate = patched[:]
                image = PEImage.parse(candidate)
                if mutation == "hook":
                    offset = image.va_to_offset(0x10070E20)
                    candidate[offset] ^= 0xFF
                elif mutation == "wrapper":
                    section = image.section(".uitab")
                    candidate[section.raw_offset + 0x20] ^= 0xFF
                elif mutation == "trailing":
                    candidate += b"later data"
                else:
                    section = image.section(".uitab")
                    header = image.section_table + 40 * (len(image.sections) - 1)
                    candidate[header:header + 8] = b".other\0\0"
                before = candidate[:]
                self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
                with self.assertRaises(StateError):
                    PatchRunner({mod.target: candidate}).restore([mod])
                self.assertEqual(candidate, before)

    def test_noncanonical_section_va_is_refused_even_with_coordinated_hook_and_image_size(self):
        module = self.require_module()
        mod = load_binary_mods(load_release(ROOT), ["ui_keyboard"])[0]
        candidate = bytearray(pristine_game())
        PatchRunner({mod.target: candidate}).apply([mod])
        image = PEImage.parse(candidate)
        section = image.section(".uitab")
        noncanonical_va = section.virtual_address + 0x1000
        header = image.section_table + 40 * (len(image.sections) - 1)
        struct.pack_into("<I", candidate, header + 12, noncanonical_va)
        base_va = image.image_base + noncanonical_va
        offset = image.va_to_offset(0x10070E20)
        candidate[offset:offset + 5] = module.i_jmp(0x10070E20, base_va)
        candidate[section.raw_offset:section.raw_offset + 0x1000] = (
            module.build_wrapper(base_va) + bytes(0x1000 - len(module.WRAPPER))
        )
        struct.pack_into(
            "<I", candidate, image.optional_offset + 56,
            module.align(noncanonical_va + 0x1000, image.section_alignment),
        )
        before = candidate[:]
        self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
        with self.assertRaises(StateError):
            PatchRunner({mod.target: candidate}).restore([mod])
        self.assertEqual(candidate, before)

    def test_noncanonical_raw_offset_is_refused_without_mutation(self):
        mod = load_binary_mods(load_release(ROOT), ["ui_keyboard"])[0]
        candidate = bytearray(pristine_game())
        PatchRunner({mod.target: candidate}).apply([mod])
        image = PEImage.parse(candidate)
        section = image.section(".uitab")
        header = image.section_table + 40 * (len(image.sections) - 1)
        candidate[section.raw_offset:section.raw_offset] = b"\0"
        struct.pack_into("<I", candidate, header + 20, section.raw_offset + 1)
        before = candidate[:]
        self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
        with self.assertRaises(StateError):
            PatchRunner({mod.target: candidate}).restore([mod])
        self.assertEqual(candidate, before)

    def test_noncanonical_aligned_raw_offset_and_eof_are_refused_without_mutation(self):
        mod = load_binary_mods(load_release(ROOT), ["ui_keyboard"])[0]
        candidate = bytearray(pristine_game())
        PatchRunner({mod.target: candidate}).apply([mod])
        image = PEImage.parse(candidate)
        section = image.section(".uitab")
        header = image.section_table + 40 * (len(image.sections) - 1)
        candidate[section.raw_offset:section.raw_offset] = bytes(image.file_alignment)
        struct.pack_into("<I", candidate, header + 20, section.raw_offset + image.file_alignment)
        before = candidate[:]
        self.assertEqual(mod.inspect_bytes(candidate), PatchState.FOREIGN)
        with self.assertRaises(StateError):
            PatchRunner({mod.target: candidate}).restore([mod])
        self.assertEqual(candidate, before)

    def test_user_facing_text_separates_camera_and_virtual_cursor_display_behavior(self):
        release = load_release(ROOT)
        description = release.mods["ui_keyboard"].setup["description"]
        self.assertIn("0.05-5.00", description)
        self.assertIn("0.01 steps", description)
        self.assertNotIn("display DPI", description)
        for relative in ("README.md", "modpack/README.md", "tools/templates/README.md"):
            with self.subTest(document=relative):
                content = (ROOT / relative).read_text(encoding="utf-8")
                self.assertIn("0.05 through 5.00 in 0.01 steps", content)
                self.assertIn("By implementation, camera yaw uses relative device units without display-DPI", content)
                self.assertIn("native Windows scaling and physical high-DPI behavior remain pending verification", content)
                self.assertIn("relative virtual-cursor travel", content)
                self.assertIn("Absolute Windows pointer coordinates remain 1:1", content)

    def test_cli_rejects_data_only_selection(self):
        from htmod import cli

        result = cli.main(["--root", str(ROOT), "check", "--game-dir", str(ROOT), "--mod", "config"])
        self.assertEqual(result, 1)


if __name__ == "__main__":
    unittest.main()
