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
        self.assertEqual(keyboard.build_layout(original), (0, keyboard.CONTROLS_SCALE_ORIGINAL))
        image = with_timestamp(pristine_game(), JANUARY_2003)
        self.assertEqual(keyboard.build_layout(image), (-0x110, struct.pack("<I", 0x100AC3A4)))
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
