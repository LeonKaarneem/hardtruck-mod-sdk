import dataclasses
import hashlib
import importlib
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk"))
sys.path.insert(0, str(ROOT))

from htmod import lifecycle
from htmod.manifest import load_release
from htmod.patch import PatchState
from htmod.pe import PEImage
from htmod.runner import adaptive_base
from tests.legacy_variants import release_035_image, release_036_image
from tests.release_fixtures import current_binary_images
from tools import build_windows_release

TARGET = "game/sys/game.dll"
JANUARY_2003 = 0x3E1A8D0A


def pristine_game():
    return build_windows_release.default_test_base_file(Path(TARGET)).read_bytes()


def with_timestamp(data, timestamp):
    image = PEImage.parse(bytearray(data))
    struct.pack_into("<I", image.data, image.coff + 4, timestamp)
    return image


def patch_module(name):
    return importlib.import_module(f"modpack.mods.{name}.patch")


class GameBuildTests(unittest.TestCase):
    def test_timestamp_is_read_from_the_coff_header(self):
        self.assertEqual(with_timestamp(pristine_game(), JANUARY_2003).timestamp, JANUARY_2003)

    def test_physics_follows_shifted_constants_of_the_january_2003_build(self):
        physics = patch_module("physics")
        original = pristine_game()
        image = with_timestamp(original, JANUARY_2003)
        self.assertEqual(physics.MOD.inspect(image), PatchState.FOREIGN)
        shift = physics.BUILD_CONSTANT_SHIFT[JANUARY_2003]
        for record in physics.PATCHES:
            site = image.rva_to_offset(record["site"], 4)
            struct.pack_into("<I", image.data, site, record["orig"] + shift)
            target = image.va_to_offset(record["patch"] + shift, 4)
            struct.pack_into("<f", image.data, target, record["patch_val_check"])
        build = bytes(image.data)
        self.assertEqual(physics.MOD.inspect(image), PatchState.ORIGINAL)
        physics.MOD.apply(image)
        self.assertEqual(physics.MOD.inspect(image), PatchState.PATCHED)
        for record in physics.PATCHES:
            site = image.rva_to_offset(record["site"], 4)
            self.assertEqual(struct.unpack_from("<I", image.data, site)[0], record["patch"] + shift)
        physics.MOD.restore(image)
        self.assertEqual(bytes(image.data), build)

    def test_cursor_input_hooks_follow_the_moved_functions(self):
        cursor = patch_module("windows_cursor_input")
        self.assertEqual(cursor.original_hooks(), cursor.HOOKS)
        self.assertEqual(dict(cursor.original_hooks(cursor.BUILD_CODE_SHIFT[JANUARY_2003])), {
            0x1006BF3F: bytes.fromhex("e9cc500000"),
            0x1006BF5F: bytes.fromhex("e9ac500000"),
            0x1006BECB: bytes.fromhex("e8b0510000"),
        })
        image = with_timestamp(pristine_game(), JANUARY_2003)
        self.assertEqual(cursor.build_shift(image), -0x110)
        self.assertEqual(cursor.MOD.inspect(image), PatchState.FOREIGN)

    def test_keyboard_layout_follows_the_build(self):
        keyboard = patch_module("ui_keyboard")
        original = PEImage.parse(bytearray(pristine_game()))
        self.assertEqual(keyboard.build_layout(original), (0, keyboard.CONTROLS_SCALE_ORIGINAL, 0))
        image = with_timestamp(pristine_game(), JANUARY_2003)
        self.assertEqual(keyboard.build_layout(image), (-0x110, struct.pack("<I", 0x100AC3A4), -0x200))
        self.assertEqual(keyboard.MOD.inspect(image), PatchState.FOREIGN)
        base = 0x100FB000
        wrapper = keyboard.build_wrapper(base, -0x110)
        self.assertEqual(struct.unpack_from("<i", wrapper, 0x45)[0], 0x10070D8E - (base + 0x49))
        self.assertEqual(struct.unpack_from("<i", wrapper, 0x4A)[0], 0x10070D17 - (base + 0x4E))

    def test_ai_uses_the_moved_vtable_of_the_january_2003_build(self):
        ai = patch_module("ai")
        vtable, stub = ai.BUILDS[JANUARY_2003]
        self.assertEqual(vtable, ai.UI_VTABLE - 0x10)
        self.assertEqual(len(stub), len(ai.STUB_BYTES))
        image = with_timestamp(pristine_game(), JANUARY_2003)
        self.assertEqual(ai.MOD.inspect(image), PatchState.FOREIGN)


def highlow_relocations(image):
    directory, size = struct.unpack_from("<II", image.data, image.optional_offset + 96 + 5 * 8)
    offset = image.rva_to_offset(directory, size)
    end = offset + size
    sites = set()
    while offset < end:
        page, block = struct.unpack_from("<II", image.data, offset)
        if block == 0:
            break
        for index in range((block - 8) // 2):
            entry = struct.unpack_from("<H", image.data, offset + 8 + 2 * index)[0]
            if entry >> 12 == 3:
                sites.add(page + (entry & 0xFFF))
        offset += block
    return sites


class ScriptedTrafficTests(unittest.TestCase):
    def test_removal_slot_stays_on_the_stock_stub_and_only_its_log_call_is_skipped(self):
        ai = patch_module("ai")
        image = PEImage.parse(bytearray(pristine_game()))
        slot = image.va_to_offset(ai.UI_VTABLE + ai.SLOT93_OFF, 4)
        stub = image.va_to_offset(ai.UI_STUB, len(ai.STUB_BYTES))
        ai.MOD.apply(image)
        self.assertEqual(ai.MOD.inspect(image), PatchState.PATCHED)
        self.assertEqual(struct.unpack_from("<I", image.data, slot)[0], ai.UI_STUB)
        expected = bytearray(ai.STUB_BYTES)
        expected[ai.LOG_CALL_OFF:ai.LOG_CALL_OFF + 2] = b"\xeb\x04"
        self.assertEqual(bytes(image.data[stub:stub + len(expected)]), bytes(expected))
        self.assertEqual(expected[ai.LOG_CALL_OFF + 2 + 4:], b"\x83\xc4\x08\xc3")

    def test_patched_bytes_do_not_overlap_a_relocated_operand(self):
        ai = patch_module("ai")
        image = PEImage.parse(bytearray(pristine_game()))
        stub_rva = ai.UI_STUB - image.image_base
        relocated = {
            site + index for site in highlow_relocations(image) for index in range(4)
        }
        self.assertIn(stub_rva + ai.LOG_CALL_OFF + 2, relocated)
        patched = {stub_rva + ai.LOG_CALL_OFF, stub_rva + ai.LOG_CALL_OFF + 1}
        self.assertFalse(patched & relocated)


class Release035UpgradeTests(unittest.TestCase):
    def test_ai_rewrites_the_released_slot_redirect_as_the_current_state(self):
        ai = patch_module("ai")
        game, _ = current_binary_images()
        image = PEImage.parse(release_035_image(ROOT / "missing-payload", "00100"))
        self.assertEqual(ai.MOD.inspect(image), PatchState.FOREIGN)
        self.assertTrue(ai.MOD.upgrade_legacy(image))
        self.assertEqual(bytes(image.data), game["00100"])
        self.assertFalse(ai.MOD.upgrade_legacy(image))

    def test_camera_rewrites_the_released_camera_2_orbit_as_the_current_state(self):
        camera = patch_module("camera")
        game, _ = current_binary_images()
        for name in ("00001", "11111"):
            with self.subTest(variant=name):
                image = PEImage.parse(release_035_image(ROOT / "missing-payload", name))
                self.assertEqual(camera.MOD.inspect(image), PatchState.FOREIGN)
                self.assertTrue(camera.MOD.upgrade_legacy(image))
                self.assertEqual(camera.MOD.inspect(image), PatchState.PATCHED)
                self.assertFalse(camera.MOD.upgrade_legacy(image))
        image = PEImage.parse(release_035_image(ROOT / "missing-payload", "00001"))
        camera.MOD.upgrade_legacy(image)
        self.assertEqual(bytes(image.data), game["00001"])

    def test_every_released_035_state_resolves_to_its_base_and_components(self):
        release = load_release(ROOT)
        pristine = pristine_game()
        for name, variant in release.game_variants.items():
            with self.subTest(variant=name):
                source = bytes(release_035_image(ROOT / "missing-payload", name))
                base, components = adaptive_base(release, TARGET, source)
                self.assertEqual(base, pristine)
                self.assertEqual(set(components), set(variant.components))


class EmptyListSelectionTests(unittest.TestCase):
    def test_entry_returns_for_an_empty_list_and_keeps_the_report_for_a_bad_index(self):
        keyboard = patch_module("ui_keyboard")
        image = PEImage.parse(bytearray(pristine_game()))
        patch = keyboard.list_select_patch(image)
        self.assertEqual(patch.state(image.data), PatchState.ORIGINAL)
        keyboard.MOD.apply(image)
        image = PEImage.parse(image.data)
        self.assertEqual(patch.state(image.data), PatchState.PATCHED)
        entry = bytes(image.data[patch.offset:patch.offset + 20])
        self.assertEqual(entry[:8], bytes.fromhex("8b87a801000085c0"))
        self.assertEqual(entry[8], 0x74)
        silent = patch.offset + 10 + entry[9]
        self.assertEqual(bytes(image.data[silent:silent + 5]), bytes.fromhex("5f5ec20800"))
        self.assertEqual(entry[10:14], bytes.fromhex("3bf00f83"))
        report = patch.offset + 18 + struct.unpack_from("<i", entry, 14)[0]
        self.assertEqual(report, patch.offset + 20 + len(keyboard.LIST_SELECT_TAIL) - 1)
        self.assertEqual(image.data[report], 0x68)
        self.assertEqual(entry[18:], b"\x90\x90")
        keyboard.MOD.restore(image)
        self.assertEqual(bytes(image.data), pristine_game())

    def test_patched_bytes_do_not_overlap_a_relocated_operand(self):
        keyboard = patch_module("ui_keyboard")
        image = PEImage.parse(bytearray(pristine_game()))
        patch = keyboard.list_select_patch(image)
        rva = image.raw_to_rva(patch.offset)
        relocated = {
            site + index for site in highlow_relocations(image) for index in range(4)
        }
        self.assertFalse(set(range(rva, rva + len(patch.patched))) & relocated)

    def test_routine_is_found_at_the_moved_address_of_the_january_2003_build(self):
        keyboard = patch_module("ui_keyboard")
        image = with_timestamp(pristine_game(), JANUARY_2003)
        stock = keyboard.LIST_SELECT_OFFSET
        size = len(keyboard.LIST_SELECT_HEAD) + 20 + len(keyboard.LIST_SELECT_TAIL)
        routine = bytes(image.data[stock - 8:stock - 8 + size])
        image.data[stock - 8:stock - 8 + size] = bytes(size)
        self.assertEqual(keyboard.list_select_patch(image).state(image.data), PatchState.FOREIGN)
        image.data[stock - 0x208:stock - 0x208 + size] = routine
        patch = keyboard.list_select_patch(image)
        self.assertEqual(patch.offset, stock - 0x200)
        self.assertEqual(patch.state(image.data), PatchState.ORIGINAL)


class Release036UpgradeTests(unittest.TestCase):
    def test_keyboard_adds_the_list_patch_to_a_released_036_install(self):
        keyboard = patch_module("ui_keyboard")
        game, _ = current_binary_images()
        for name in ("01000", "11111"):
            with self.subTest(variant=name):
                image = PEImage.parse(release_036_image(ROOT / "missing-payload", name))
                self.assertEqual(keyboard.MOD.inspect(image), PatchState.FOREIGN)
                self.assertTrue(keyboard.MOD.upgrade_legacy(image))
                self.assertEqual(bytes(image.data), game[name])
                self.assertFalse(keyboard.MOD.upgrade_legacy(image))

    def test_keyboard_leaves_an_install_without_the_component_alone(self):
        keyboard = patch_module("ui_keyboard")
        image = PEImage.parse(bytearray(pristine_game()))
        self.assertFalse(keyboard.MOD.upgrade_legacy(image))
        self.assertEqual(bytes(image.data), pristine_game())

    def test_every_released_036_state_resolves_to_its_base_and_components(self):
        release = load_release(ROOT)
        pristine = pristine_game()
        for name, variant in release.game_variants.items():
            with self.subTest(variant=name):
                source = bytes(release_036_image(ROOT / "missing-payload", name))
                base, components = adaptive_base(release, TARGET, source)
                self.assertEqual(base, pristine)
                self.assertEqual(set(components), set(variant.components))


class VerifiedEditionTests(unittest.TestCase):
    def test_release_lists_the_tested_polish_edition_files(self):
        release = load_release(ROOT)
        self.assertEqual(release.verified_edition_sha256, (
            "0c5474cbaab3bbf7ffd74fb1b0f03df3e3a0e987db6f3377b1ab24f3e8ebe875",
            "cf1098c78a60e98cd5581dca109897ea1758c453094cc4a72f4391e8b40b2126",
        ))

    def test_only_listed_bases_are_named_verified(self):
        release = load_release(ROOT)
        listed = b"listed base"
        patched = dataclasses.replace(
            release, verified_edition_sha256=(hashlib.sha256(listed).hexdigest(),),
        )
        self.assertEqual(lifecycle._adaptive_variant(patched, listed), "verified")
        self.assertEqual(lifecycle._adaptive_variant(patched, b"other base"), "adaptive")


if __name__ == "__main__":
    unittest.main()
