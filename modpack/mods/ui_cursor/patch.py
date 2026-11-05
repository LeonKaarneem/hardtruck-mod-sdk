import hashlib
import struct

from htmod.errors import PEError, StateError
from htmod.patch import BinaryMod, PatchState
from htmod.pe import PEImage, align

X_HOOK_VA = 0x407611
X_ORIGINAL = bytes.fromhex('d84508518d54241c')
X_RESUME_VA = 0x407619
Y_HOOK_VA = 0x40762B
Y_ORIGINAL = bytes.fromhex('d8450cd91d24d54800')
Y_RESUME_VA = 0x407634
SENSITIVITY_VA = 0x440F54
CURSOR_Y_VA = 0x48D524
PRISTINE_SHA256 = '5a8f94da924b05620e2a69daa09682dae3cab6b301ddc463b54f5750b514bddd'
CAP_SHA256 = '38bd905e7493326788d5e02ff790ce92eac43c7b533b1f9e8dc185ae5de92a63'
CURSOR_SHA256 = '59a05761b0eebcdcef4485340ebbd62e42c880244d90a948c8a438fe212f31e2'
CAP_CURSOR_SHA256 = 'de6b549c74f4120d8a4b886c618e560ac6044a27390b98fd63e2c70001c5593b'
NEWSEC_NAME = '.htcur'
NEWSEC_SIZE = 0x1000
NEWSEC_FLAGS = 0xE0000020


def i_jmp(src_va, dst_va):
    return b'\xe9' + struct.pack('<i', dst_va - (src_va + 5))


def build_wrappers(base_va):
    sensitivity = b'\xd8\x0d' + struct.pack('<I', SENSITIVITY_VA)
    x_scale = b'\xd9\x45\x08' + sensitivity + b'\xde\xc1'
    x = x_scale + X_ORIGINAL[3:] + i_jmp(base_va + len(x_scale) + len(X_ORIGINAL[3:]), X_RESUME_VA)
    y_offset = len(x)
    y_scale = b'\xd9\x45\x0c' + sensitivity + b'\xde\xc1'
    y = y_scale + Y_ORIGINAL[3:] + i_jmp(
        base_va + y_offset + len(y_scale) + len(Y_ORIGINAL[3:]), Y_RESUME_VA
    )
    return x, y


class UICursorMod(BinaryMod):
    def __init__(self):
        super().__init__('ui_cursor', 'prism3d.exe', ())

    @staticmethod
    def _hook_offset(image, address, size):
        offset = image.va_to_offset(address, size)
        if offset is None:
            raise PEError('software-cursor hook is not mapped')
        return offset

    def _write_hooks(self, image, original):
        if original:
            replacements = ((X_HOOK_VA, X_ORIGINAL), (Y_HOOK_VA, Y_ORIGINAL))
        else:
            base = image.image_base + image.section(NEWSEC_NAME).virtual_address
            replacements = (
                (X_HOOK_VA, i_jmp(X_HOOK_VA, base) + bytes(len(X_ORIGINAL) - 5)),
                (Y_HOOK_VA, i_jmp(Y_HOOK_VA, base + len(build_wrappers(base)[0])) + bytes(len(Y_ORIGINAL) - 5)),
            )
        for address, replacement in replacements:
            offset = self._hook_offset(image, address, len(replacement))
            image.data[offset:offset + len(replacement)] = replacement

    @staticmethod
    def _valid_section(image):
        section = image.validate_appended_tail(NEWSEC_NAME)
        if (section.virtual_size, section.raw_size, section.flags) != (
            NEWSEC_SIZE, NEWSEC_SIZE, NEWSEC_FLAGS
        ):
            return False
        base = image.image_base + section.virtual_address
        wrapper = b''.join(build_wrappers(base))
        expected = wrapper + bytes(NEWSEC_SIZE - len(wrapper))
        return image.data[section.raw_offset:section.raw_offset + NEWSEC_SIZE] == expected

    def inspect(self, image):
        try:
            digest = hashlib.sha256(image.data).hexdigest()
            if not any(section.name == NEWSEC_NAME for section in image.sections):
                if digest not in {PRISTINE_SHA256, CAP_SHA256}:
                    return PatchState.FOREIGN
                for address, original in ((X_HOOK_VA, X_ORIGINAL), (Y_HOOK_VA, Y_ORIGINAL)):
                    offset = self._hook_offset(image, address, len(original))
                    if image.data[offset:offset + len(original)] != original:
                        return PatchState.FOREIGN
                return PatchState.ORIGINAL
            if CAP_CURSOR_SHA256 is not None and digest not in {CURSOR_SHA256, CAP_CURSOR_SHA256}:
                return PatchState.FOREIGN
            base = image.image_base + image.section(NEWSEC_NAME).virtual_address
            x_wrapper, _ = build_wrappers(base)
            expected = (
                (X_HOOK_VA, i_jmp(X_HOOK_VA, base) + bytes(len(X_ORIGINAL) - 5)),
                (Y_HOOK_VA, i_jmp(Y_HOOK_VA, base + len(x_wrapper)) + bytes(len(Y_ORIGINAL) - 5)),
            )
            for address, hook in expected:
                offset = self._hook_offset(image, address, len(hook))
                if image.data[offset:offset + len(hook)] != hook:
                    return PatchState.FOREIGN
            return PatchState.PATCHED if self._valid_section(image) else PatchState.FOREIGN
        except (PEError, struct.error):
            return PatchState.FOREIGN

    def apply(self, image):
        if self.inspect(image) != PatchState.ORIGINAL:
            raise StateError('ui_cursor is not ORIGINAL; refusing apply')
        working = bytearray(image.data)
        candidate = type(image).parse(working)
        base = candidate.image_base + candidate.next_section_layout(NEWSEC_SIZE)[0]
        wrapper = b''.join(build_wrappers(base))
        candidate.append_section(NEWSEC_NAME, wrapper + bytes(NEWSEC_SIZE - len(wrapper)), NEWSEC_FLAGS)
        self._write_hooks(candidate, original=False)
        if self.inspect(candidate) != PatchState.PATCHED:
            raise StateError('ui_cursor failed post-apply verification')
        image.data[:] = working

    def restore(self, image):
        if self.inspect(image) == PatchState.ORIGINAL and self.allow_original_restore:
            return
        if self.inspect(image) != PatchState.PATCHED:
            raise StateError('ui_cursor is not PATCHED; refusing restore')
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
            raise StateError('ui_cursor failed post-restore verification')
        image.data[:] = working


MOD = UICursorMod()


def main(argv=None):
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description='Apply, inspect, or restore the software-cursor sensitivity component')
    parser.add_argument('exe', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--restore', action='store_true')
    args = parser.parse_args(argv)
    data = bytearray(args.exe.read_bytes())
    if args.check:
        print(MOD.inspect_bytes(data).value)
        return 0
    image = PEImage.parse(data)
    if args.apply:
        MOD.apply(image)
    else:
        MOD.restore(image)
    args.exe.write_bytes(image.data)
    print(MOD.inspect_bytes(image.data).value)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
