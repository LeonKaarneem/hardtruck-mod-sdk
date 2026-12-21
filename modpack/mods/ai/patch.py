import struct

from htmod.errors import PatchError, SignatureError
from htmod.patch import Anchor, BinaryMod, BytePatch, PatchState


UI_VTABLE = 0x100B1730
SLOT93_OFF = 0x174
REMOVE_ME = 0x1004AA10
UI_STUB = 0x10050AF0
LOG_CALL_OFF = 0x10
LOG_CALL = b"\xff\x15"
LOG_SKIP = b"\xeb\x04"
NEIGHBOR_SLOTS = {
    0x164: 0x10049140,
    0x168: 0x10050AB0,
    0x16C: 0x10049500,
    0x170: 0x10050E00,
}
STUB_BYTES = bytes.fromhex("6804b60c1051c781d407000000000000ff1528b20a1083c408c3")
REMOVE_ME_BYTES = bytes.fromhex("568bf18b8608080000")
BUILDS = {
    0x3E1A8D0A: (0x100B1720, bytes.fromhex("6804b60c1051c781d407000000000000ff151cb20a1083c408c3")),
}


class AIMod(BinaryMod):
    """Silence the stock ``ui_ai_car`` removal stub.

    Scripted menu and demo traffic cars never enter the traffic pool, so their
    removal slot must stay on the stock stub. The patch skips only the stub's
    log call, with a short jump over the relocated call operand.
    """

    def __init__(self):
        super().__init__("ai", "game/sys/game.dll", ())

    @staticmethod
    def _sites(image):
        vtable, stub_bytes = BUILDS.get(image.timestamp, (UI_VTABLE, STUB_BYTES))
        slot = image.va_to_offset(vtable + SLOT93_OFF, 4)
        if slot is None:
            raise SignatureError("ui_ai_car vfn[93] is not mapped to file bytes")
        anchors = []
        for offset, pointer in NEIGHBOR_SLOTS.items():
            neighbor = image.va_to_offset(vtable + offset, 4)
            if neighbor is None:
                raise SignatureError(f"ui_ai_car neighbor slot {offset:#x} is not mapped")
            anchors.append(Anchor(neighbor, struct.pack("<I", pointer)))
        stub = image.va_to_offset(UI_STUB, len(stub_bytes))
        remove_me = image.va_to_offset(REMOVE_ME, len(REMOVE_ME_BYTES))
        if stub is None or remove_me is None:
            raise SignatureError("ui error stub or ai_car remove_me is not mapped to file bytes")
        anchors.append(Anchor(stub, stub_bytes[:LOG_CALL_OFF]))
        anchors.append(Anchor(stub + LOG_CALL_OFF + 2, stub_bytes[LOG_CALL_OFF + 2:]))
        anchors.append(Anchor(remove_me, REMOVE_ME_BYTES))
        return slot, stub, tuple(anchors)

    def patches_for(self, image):
        slot, stub, anchors = self._sites(image)
        return (BytePatch(
            "ui_ai_car removal log",
            stub + LOG_CALL_OFF,
            LOG_CALL,
            LOG_SKIP,
            anchors + (Anchor(slot, struct.pack("<I", UI_STUB)),),
        ),)

    def upgrade_legacy(self, image):
        """Rewrite the 0.3.5 slot redirect in place as the current state."""
        try:
            slot, stub, anchors = self._sites(image)
        except PatchError:
            return False
        legacy = BytePatch(
            "ui_ai_car vfn[93]",
            slot,
            struct.pack("<I", UI_STUB),
            struct.pack("<I", REMOVE_ME),
            anchors + (Anchor(stub + LOG_CALL_OFF, LOG_CALL),),
        )
        if legacy.state(image.data) != PatchState.PATCHED:
            return False
        image.data[slot:slot + 4] = legacy.original
        image.data[stub + LOG_CALL_OFF:stub + LOG_CALL_OFF + 2] = LOG_SKIP
        return True


MOD = AIMod()


def main():
    from htmod.patch import legacy_main
    return legacy_main(MOD)
