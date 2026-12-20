import struct

from htmod.errors import PEError, StateError
from htmod.patch import BinaryMod, PatchState
from htmod.pe import align

PAUSE_TOGGLE_VA = 0x10071120
GENERAL_CANCEL_CALL_VA = 0x1006BECB
GENERAL_CANCEL_RETURN_VA = 0x1006BED0
GENERAL_SETTER_VA = 0x10071190
INP_SET_ACTIVE_VA = 0x407E40
INP_SET_MOUSE_STATE_VA = 0x407070
HOOKS = (
    (0x1006BF3F, bytes.fromhex("e9dc510000")),
    (0x1006BF5F, bytes.fromhex("e9bc510000")),
    (GENERAL_CANCEL_CALL_VA, bytes.fromhex("e8c0520000")),
)
BUILD_CODE_SHIFT = {0x3E1A8D0A: -0x110}
NEWSEC_NAME = ".htwci"
NEWSEC_SIZE = 0x1000
NEWSEC_FLAGS = 0x60000020


def i_branch(opcode, src_va, dst_va):
    return opcode + struct.pack("<i", dst_va - (src_va + 5))


def i_call(src_va, dst_va):
    return i_branch(b"\xe8", src_va, dst_va)


def input_call(target_va):
    return b"\xb8" + struct.pack("<I", target_va) + b"\xff\xd0"


def build_shift(image):
    return BUILD_CODE_SHIFT.get(image.timestamp, 0)


def original_hooks(shift=0):
    return tuple(
        (address, i_branch(
            original[:1], address,
            address + 5 + struct.unpack("<i", original[1:])[0] + shift,
        ))
        for address, original in HOOKS
    )


def build_wrappers(base_va, shift=0):
    pause = bytearray()
    pause += bytes.fromhex("538bd9")
    pause += i_call(base_va + len(pause), PAUSE_TOGGLE_VA + shift)
    pause += bytes.fromhex("5081bb48010000020000007521")
    pause += bytes.fromhex("6a01") + input_call(INP_SET_ACTIVE_VA)
    pause += bytes.fromhex("83c4040fb683f002000083f00150")
    pause += input_call(INP_SET_MOUSE_STATE_VA)
    pause += bytes.fromhex("83c404585bc3")

    general_base = base_va + len(pause)
    general = bytearray()
    general += bytes.fromhex("e8000000005a81ea")
    general += struct.pack("<I", general_base + 5)
    general += bytes.fromhex("8b042429d03d")
    general += struct.pack("<I", GENERAL_CANCEL_RETURN_VA)
    general += bytes.fromhex("753f538bd9ff742408")
    general += i_call(general_base + len(general), GENERAL_SETTER_VA + shift)
    general += bytes.fromhex("5081bb48010000020000007521")
    general += bytes.fromhex("6a01") + input_call(INP_SET_ACTIVE_VA)
    general += bytes.fromhex("83c4040fb683f002000083f00150")
    general += input_call(INP_SET_MOUSE_STATE_VA)
    general += bytes.fromhex("83c404585bc20400")
    general += i_branch(b"\xe9", general_base + len(general), GENERAL_SETTER_VA + shift)
    return bytes(), bytes(pause), bytes(general)


class WindowsCursorInputMod(BinaryMod):
    def __init__(self):
        super().__init__("windows_cursor_input", "game/sys/game.dll", ())

    @staticmethod
    def _hook_offset(image, address, size):
        offset = image.va_to_offset(address, size)
        if offset is None:
            raise PEError("Windows cursor input hook is not mapped")
        return offset

    def _write_hooks(self, image, original):
        base = None if original else image.image_base + image.section(NEWSEC_NAME).virtual_address
        shift = build_shift(image)
        startup, pause, general = build_wrappers(base, shift) if base is not None else (None, None, None)
        for address, original_bytes in original_hooks(shift):
            if original:
                replacement = original_bytes
            else:
                opcode = original_bytes[:1]
                destination = base + len(pause) if address == GENERAL_CANCEL_CALL_VA else base + len(startup)
                replacement = i_branch(opcode, address, destination)
                replacement += bytes(len(original_bytes) - len(replacement))
            offset = self._hook_offset(image, address, len(original_bytes))
            image.data[offset:offset + len(replacement)] = replacement

    @staticmethod
    def _valid_section(image):
        section = image.validate_appended_tail(NEWSEC_NAME)
        if (section.virtual_size, section.raw_size, section.flags) != (
            NEWSEC_SIZE, NEWSEC_SIZE, NEWSEC_FLAGS
        ):
            return False
        base = image.image_base + section.virtual_address
        wrapper = b"".join(build_wrappers(base, build_shift(image)))
        expected = wrapper + bytes(NEWSEC_SIZE - len(wrapper))
        return image.data[section.raw_offset:section.raw_offset + NEWSEC_SIZE] == expected

    def inspect(self, image):
        try:
            present = any(section.name == NEWSEC_NAME for section in image.sections)
            base = image.image_base + image.section(NEWSEC_NAME).virtual_address if present else None
            shift = build_shift(image)
            startup, pause, general = build_wrappers(base, shift) if present else (None, None, None)
            for address, original in original_hooks(shift):
                offset = self._hook_offset(image, address, len(original))
                if present:
                    opcode = original[:1]
                    destination = base + len(pause) if address == GENERAL_CANCEL_CALL_VA else base + len(startup)
                    expected = i_branch(opcode, address, destination)
                    expected += bytes(len(original) - len(expected))
                else:
                    expected = original
                if image.data[offset:offset + len(expected)] != expected:
                    return PatchState.FOREIGN
            if not present:
                return PatchState.ORIGINAL
            return PatchState.PATCHED if self._valid_section(image) else PatchState.FOREIGN
        except (PEError, struct.error):
            return PatchState.FOREIGN

    def apply(self, image):
        if self.inspect(image) != PatchState.ORIGINAL:
            raise StateError("windows_cursor_input is not ORIGINAL; refusing apply")
        working = bytearray(image.data)
        candidate = type(image).parse(working)
        base = candidate.image_base + candidate.next_section_layout(NEWSEC_SIZE)[0]
        wrapper = b"".join(build_wrappers(base, build_shift(candidate)))
        candidate.append_section(NEWSEC_NAME, wrapper + bytes(NEWSEC_SIZE - len(wrapper)), NEWSEC_FLAGS)
        self._write_hooks(candidate, original=False)
        if self.inspect(candidate) != PatchState.PATCHED:
            raise StateError("windows_cursor_input failed post-apply verification")
        image.data[:] = working

    def restore(self, image):
        if self.inspect(image) == PatchState.ORIGINAL and self.allow_original_restore:
            return
        if self.inspect(image) != PatchState.PATCHED:
            raise StateError("windows_cursor_input is not PATCHED; refusing restore")
        working = bytearray(image.data)
        candidate = type(image).parse(working)
        section = candidate.section(NEWSEC_NAME)
        candidate.remove_section(
            NEWSEC_NAME,
            original_eof=section.raw_offset,
            original_image_size=align(section.virtual_address, candidate.section_alignment),
        )
        self._write_hooks(candidate, original=True)
        if self.inspect(candidate) != PatchState.ORIGINAL:
            raise StateError("windows_cursor_input failed post-restore verification")
        image.data[:] = working


MOD = WindowsCursorInputMod()


def main():
    from htmod.patch import legacy_main
    return legacy_main(MOD)


if __name__ == "__main__":
    raise SystemExit(main())
