import struct

from htmod.errors import PEError, StateError
from htmod.patch import Anchor, BinaryMod, BytePatch, PatchState
from htmod.pe import align


HOOK_RVA = 0x70E20
HOOK_ORIGINAL = bytes.fromhex("8b4c240456")
POST_KEYBOARD = 0x10070E9E
ORIGINAL_RESUME = 0x10070E27
NEWSEC_NAME = ".uitab"
NEWSEC_SIZE = 0x1000
NEWSEC_FLAGS = 0x60000020
CONTROLS_MIN_OFFSET = 0x1EBF3
CONTROLS_MAX_OFFSET = 0x1EBF8
CONTROLS_SCALE_OFFSETS = (0x1E2DC, 0x1EC6F)
CONTROLS_MIN = struct.pack("<I", 5)
CONTROLS_MAX_ORIGINAL = struct.pack("<I", 50)
CONTROLS_MAX_PATCHED = struct.pack("<I", 500)
CONTROLS_SCALE_ORIGINAL = struct.pack("<I", 0x100AC3B4)
BUILDS = {0x3E1A8D0A: (-0x110, struct.pack("<I", 0x100AC3A4), -0x200)}
CONTROLS_SCALE_OFFSET = 0x50
CONTROLS_SCALE = struct.pack("<f", 100.0)
LIST_SELECT_OFFSET = 0x7C3F8
LIST_SELECT_HEAD = bytes.fromhex("568b742408578bf9")
LIST_SELECT_ORIGINAL = bytes.fromhex("3bb7a80100000f8d8e00000085f60f8c86000000")
LIST_SELECT_PATCHED = bytes.fromhex("8b87a801000085c0747c3bf00f83880000009090")
LIST_SELECT_TAIL = bytes.fromhex(
    "538a5c241484db750689b7c80100008b87c40100003bf07c108b8fac01000003c83bf17c1a3bf07d0356eb0c"
    "8b87ac0100008bd62bd042528bcfe8750000008b8fc40100008bbfb40100002bf185ff74118d49008bc64e85"
    "c074078b7f0485ff75f28b4f0884db5b740d8b11ff925c0100005f5ec208008b016a01ff90580100005f5ec2"
    "080068"
)
WRAPPER = bytes.fromhex(
    "8b4c2404568b3183fe0275348a510f84d275148079080074276683790c0f7520b840000000eb1d"
    "f6c203741480790800740e6683790c0f7507b880000000eb0431c0eb05e9554ef7ffe9d94df7ff"
)


def i_jmp(src_va, dst_va):
    return b"\xe9" + struct.pack("<i", dst_va - (src_va + 5))


def build_wrapper(base_va, shift=0):
    blob = bytearray(WRAPPER)
    struct.pack_into("<i", blob, 0x45, POST_KEYBOARD + shift - (base_va + 0x44 + 5))
    struct.pack_into("<i", blob, 0x4A, ORIGINAL_RESUME + shift - (base_va + 0x49 + 5))
    return bytes(blob)


def build_layout(image):
    return BUILDS.get(image.timestamp, (0, CONTROLS_SCALE_ORIGINAL, 0))


def list_select_patch(image):
    """Return the patch that lets the list control ignore a selection while it is empty.

    The stock routine reports ``bad index selected`` when a screen selects row 0
    of a list that has no rows, as the notebook Drivers page and the Load Game
    screen do. The patched entry returns for an empty list and keeps the report
    for an index outside a list that has rows.
    """
    offset = LIST_SELECT_OFFSET + build_layout(image)[2]
    return BytePatch(
        "empty list selection",
        offset,
        LIST_SELECT_ORIGINAL,
        LIST_SELECT_PATCHED,
        (
            Anchor(offset - len(LIST_SELECT_HEAD), LIST_SELECT_HEAD),
            Anchor(offset + len(LIST_SELECT_ORIGINAL), LIST_SELECT_TAIL),
        ),
    )


class UIKeyboardMod(BinaryMod):
    def __init__(self):
        super().__init__("ui_keyboard", "game/sys/game.dll", ())

    @staticmethod
    def _write_hook(image, original):
        hook_va = image.image_base + HOOK_RVA + build_layout(image)[0]
        offset = image.va_to_offset(hook_va, 5)
        if offset is None:
            raise PEError("ui_keyboard hook is not mapped")
        replacement = HOOK_ORIGINAL if original else i_jmp(
            hook_va,
            image.image_base + image.section(NEWSEC_NAME).virtual_address,
        )
        image.data[offset:offset + 5] = replacement

    @staticmethod
    def _hook_is_original(image):
        offset = image.va_to_offset(image.image_base + HOOK_RVA + build_layout(image)[0], 5)
        return offset is not None and image.data[offset:offset + 5] == HOOK_ORIGINAL

    @staticmethod
    def _scale_va(image):
        section = image.section(NEWSEC_NAME)
        return image.image_base + section.virtual_address + CONTROLS_SCALE_OFFSET

    @staticmethod
    def _controls_match(image, original):
        maximum = CONTROLS_MAX_ORIGINAL if original else CONTROLS_MAX_PATCHED
        if image.data[CONTROLS_MIN_OFFSET:CONTROLS_MIN_OFFSET + 4] != CONTROLS_MIN \
                or image.data[CONTROLS_MAX_OFFSET:CONTROLS_MAX_OFFSET + 4] != maximum:
            return False
        scale = build_layout(image)[1] if original else struct.pack("<I", UIKeyboardMod._scale_va(image))
        return all(
            image.data[offset:offset + 4] == scale
            for offset in CONTROLS_SCALE_OFFSETS
        )

    @staticmethod
    def _write_controls(image, original):
        maximum = CONTROLS_MAX_ORIGINAL if original else CONTROLS_MAX_PATCHED
        scale = build_layout(image)[1] if original else struct.pack("<I", UIKeyboardMod._scale_va(image))
        image.data[CONTROLS_MAX_OFFSET:CONTROLS_MAX_OFFSET + 4] = maximum
        for offset in CONTROLS_SCALE_OFFSETS:
            image.data[offset:offset + 4] = scale

    @staticmethod
    def _section_payload(base_va, shift=0):
        payload = bytearray(NEWSEC_SIZE)
        wrapper = build_wrapper(base_va, shift)
        payload[:len(wrapper)] = wrapper
        payload[CONTROLS_SCALE_OFFSET:CONTROLS_SCALE_OFFSET + 4] = CONTROLS_SCALE
        return bytes(payload)

    @staticmethod
    def _valid_section(image):
        section = image.validate_appended_tail(NEWSEC_NAME)
        if (section.virtual_size, section.raw_size, section.flags) != (
            NEWSEC_SIZE, NEWSEC_SIZE, NEWSEC_FLAGS
        ):
            return False
        base_va = image.image_base + section.virtual_address
        expected = UIKeyboardMod._section_payload(base_va, build_layout(image)[0])
        return image.data[section.raw_offset:section.raw_offset + NEWSEC_SIZE] == expected

    @staticmethod
    def _write_list_select(image, original):
        patch = list_select_patch(image)
        replacement = patch.original if original else patch.patched
        image.data[patch.offset:patch.offset + len(replacement)] = replacement

    def inspect(self, image):
        state = self._inspect_input(image)
        if state == list_select_patch(image).state(image.data):
            return state
        return PatchState.FOREIGN

    def _inspect_input(self, image):
        try:
            if not any(section.name == NEWSEC_NAME for section in image.sections):
                if self._hook_is_original(image) and self._controls_match(image, original=True):
                    return PatchState.ORIGINAL
                return PatchState.FOREIGN
            base_va = image.image_base + image.section(NEWSEC_NAME).virtual_address
            hook_va = image.image_base + HOOK_RVA + build_layout(image)[0]
            offset = image.va_to_offset(hook_va, 5)
            expected_hook = i_jmp(hook_va, base_va)
            if offset is not None and image.data[offset:offset + 5] == expected_hook \
                    and self._valid_section(image) and self._controls_match(image, original=False):
                return PatchState.PATCHED
            return PatchState.FOREIGN
        except (PEError, struct.error):
            return PatchState.FOREIGN

    def apply(self, image):
        if self.inspect(image) != PatchState.ORIGINAL:
            raise StateError("ui_keyboard is not ORIGINAL; refusing apply")
        working = bytearray(image.data)
        candidate = type(image).parse(working)
        base_va = candidate.image_base + candidate.next_section_layout(NEWSEC_SIZE)[0]
        candidate.append_section(
            NEWSEC_NAME, self._section_payload(base_va, build_layout(candidate)[0]), NEWSEC_FLAGS
        )
        self._write_hook(candidate, original=False)
        self._write_controls(candidate, original=False)
        self._write_list_select(candidate, original=False)
        if self.inspect(candidate) != PatchState.PATCHED:
            raise StateError("ui_keyboard failed post-apply verification")
        image.data[:] = working

    def restore(self, image):
        if self.inspect(image) == PatchState.ORIGINAL and self.allow_original_restore:
            return
        if self.inspect(image) != PatchState.PATCHED:
            raise StateError("ui_keyboard is not PATCHED; refusing restore")
        working = bytearray(image.data)
        candidate = type(image).parse(working)
        section = candidate.section(NEWSEC_NAME)
        candidate.remove_section(
            NEWSEC_NAME,
            original_eof=section.raw_offset,
            original_image_size=align(section.virtual_address, candidate.section_alignment),
        )
        self._write_hook(candidate, original=True)
        self._write_controls(candidate, original=True)
        self._write_list_select(candidate, original=True)
        if self.inspect(candidate) != PatchState.ORIGINAL:
            raise StateError("ui_keyboard failed post-restore verification")
        image.data[:] = working

    def upgrade_legacy(self, image):
        """Add the list selection patch to a 0.3.6 install of this component."""
        patch = list_select_patch(image)
        if self._inspect_input(image) != PatchState.PATCHED \
                or patch.state(image.data) != PatchState.ORIGINAL:
            return False
        self._write_list_select(image, original=False)
        return True


MOD = UIKeyboardMod()


def main():
    from htmod.patch import legacy_main
    return legacy_main(MOD)
