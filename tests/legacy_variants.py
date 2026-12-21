import hashlib
import json
from pathlib import Path
import struct

from htmod.pe import PEImage


ROOT = Path(__file__).resolve().parents[1]
LEGACY_GAME_SHA256 = {
    "0000": "eb01589a2f6c05e67623a26994b0167df20536e976012f0d470ed526e54292e3",
    "0001": "30fa4d5fa1d28bb4278973eec4272d5a25886a16b020e9879a4d266ab8c7d3a2",
    "0010": "b27816cfec9d99f877db3da33081b5b059d736ba3a4aad223da9536291e6c6e9",
    "0011": "701d27b7b41b27d89e59657ec928a23fb962f0c6ffd9593a6f5358088f16ee2a",
    "0100": "b24dd16859d02ba13e022399ad3d11ac7174c734fdc0b052da854dc715c02432",
    "0101": "1d1d434f925d0cbbdfe3f63d68be5755376d6ce5a088fe1c4eef70e7c872068f",
    "0110": "a98cb455f390e426054bf092799db6185f0721e6a3781cbf3e55f472f262ab97",
    "0111": "fff9a0b9ece1110f3516f5010405b1e65f2bd11e340fc18aad60020c31877b85",
    "1000": "c4d445c785f1dca932c40248606d8a5ff8a1b2c1a061426378c52bf39cbcf438",
    "1001": "1df051a43cb033aea893bffda7b27263285b93c501b3801710d703a7c9888bc4",
    "1010": "a9cff2a548efd32b94cc447f6a58691abe208bf9bb8732cf66286780e1c98232",
    "1011": "e75ed1b0f2d2562275d2eda21bb1651047af888c993b3cea3adc99f35932e9c9",
    "1100": "b53c85e37cc700f8cccaaf3761b164384b4134d27421e7f9252a33bca39c811c",
    "1101": "93d627ff4d05e7bd5eb12ce6725fd16321fa47a601e973340cf7b2f4dc680450",
    "1110": "0c44694c264b0074f963753413b6f52b2c328c273c36355b5f88175173bcbd79",
    "1111": "ba2bcb61f28751b464bf2c8a675c5fd5dfe92e10bcbc605ea4b0fb7205e8a374",
}
FIXED_EYE_GAME_SHA256 = {
    "0001": "b160648068fc3c6894dde0c097f3c8778f848edd529d0dc5f0248a623172d36e",
    "0011": "d6a570c2506b28c9a9adbcfd6a90141816e02ddda84dcdfac38e5b8912e4883e",
    "0101": "f621a87583c48c4f64484634c3a0a3e8c4dab99ffdbbddb604e980701824af6a",
    "0111": "e3ed2d3f7759acb9f0575fc9f28cdfb9aeea74fd29245e7e1992e1ba7b6e44f3",
    "1001": "3606b520e0958acced418909bd16fa307fe81e0dea8ac81227280c09b4f4c413",
    "1011": "ddd77b97e419488b4acb96f2c464abae1aeaa1ba3a3ca13fe400515a795f4c77",
    "1101": "6bd78d97e9bbf112581125d32bd1a93016b0359d127f670d8d89ab2cee230184",
    "1111": "cf421034c41ecf1c0b794117d4b97bcd7decfa32c573b0478e3cc2d54aaedd18",
}
RELEASE_030_UI_GAME_SHA256 = {
    "1000": "c4d445c785f1dca932c40248606d8a5ff8a1b2c1a061426378c52bf39cbcf438",
    "1001": "c40ae1d0cc9276181629c03065e357979f3da9bf2528ec6e04c4a8fafe35cbd6",
    "1010": "a9cff2a548efd32b94cc447f6a58691abe208bf9bb8732cf66286780e1c98232",
    "1011": "c644891a377ae7643916ec76387ed0d382e632f5152c26d69d88891546ce596c",
    "1100": "b53c85e37cc700f8cccaaf3761b164384b4134d27421e7f9252a33bca39c811c",
    "1101": "74196190a626192c805aeccb75fd5bfd5decc4f3c2c1405ab8a3d7b4fc1e3f17",
    "1110": "0c44694c264b0074f963753413b6f52b2c328c273c36355b5f88175173bcbd79",
    "1111": "42fd32de8059823bc13361948cbc7edfb7da561b67e1968889bf5739434a81d2",
}
RELEASE_035_GAME_SHA256 = {
    "00001": "434d44bb5d354e46200f0f6db32fd723d9181a11bedc339261f0e89d4ffc8370",
    "00011": "e22b204f62a80115d5cd5a66152130da1dd50317499782acf34bc3843fc26f20",
    "00100": "b24dd16859d02ba13e022399ad3d11ac7174c734fdc0b052da854dc715c02432",
    "00101": "7d397bea5851fafc7e55ee59640d01044f7f4edaf01ddfffbfeabd945bdd3b5e",
    "00110": "a98cb455f390e426054bf092799db6185f0721e6a3781cbf3e55f472f262ab97",
    "00111": "8f91917465e7866066e89305ae21c7118c2199aa219218f380f81f187dd31eff",
    "01001": "3edfec132f8e5d287f4c97a58388781cd933d2bdd2a8b4023d4dce8de3c14666",
    "01011": "4e2f51d5c0526c7c484fb69f3ae099c31dd86c66bee6253b601828172964fd19",
    "01100": "146f1106906d87442b3a0eae794fc1db6c636e50ed08eb244fa6cfce47579b1c",
    "01101": "4500c25b1d1599091a952c20e12c98454f515938f6eecc1d1978cbfe50345716",
    "01110": "382d90eeb6690c03a8f118870fb832d01ca66697f43ae84a31b6549ffc6537ef",
    "01111": "223f59301cdff7bd30f1b544b2c6581381347b6c6a353bd1a2bc41f39097e516",
    "10001": "5bf0614a4a7982e052232042b767ef7d07f92b0d47e1f6693827bb0d39180835",
    "10011": "4191dcddb8365aeda953f52df2c7bb57ebbdc852f5fa6245f19635757c0e0621",
    "10100": "6c2788aea6aa9d671a1855d324c3a5cda94fe3befb0a97d8ce4d7ffd865682a4",
    "10101": "a6547b92a104bd6dd78cfac0fcc1037f901c76d450e45a8b3858a66b43fe1444",
    "10110": "b5ae45c793da79ded608ff62487d718bd73492d84cdd5336ca769ef812eef9a6",
    "10111": "1b7a7beb759b8079f80efbf02ed178a75739efa5bee79232d05ef97d3d5d8d0e",
    "11001": "17d1e1eb41c8c303e33f347437bf8bbb2edb3772682e8c3637b655d0f746652d",
    "11011": "3931c0ab84296ea440c57d3084093bb23057386d8da72d21242e3ef678dd1c78",
    "11100": "05fee405146ab355b3e49261d045be342a339a870d726776524fbfaf3342955a",
    "11101": "e5c6fe667a94088eeaf9e7950c3a48e04caed480f2322ea8d87c63ee8d41266c",
    "11110": "d50131e1409f79bb7dc097c6d22c27862c67817f983f5e233794cd2e9a971bbd",
    "11111": "0f7d5cf88052aafbb9c51a940eee8cc09d548bf6c1e02194d4c3a56504b1436d",
}
RELEASE_036_GAME_SHA256 = {
    "01000": "8229df5ef6f8833bc363bb6ab0484d7a73cd2a3dd63515bb7da32f7cd2c3f113",
    "01001": "88d698bfff233c301e1e69bf5471698095c42395d5b2f57e8ee2e37a5041cc8c",
    "01010": "75d6cc5a53ee1fc80439af0a33f70270b5773c2b6cb1449acf06078a877b102a",
    "01011": "944d5e3fd8024a29dddb13cae0ef48b00a7531bf8eeae7e602226141ff822dbb",
    "01100": "21238a29bbdf8d6f4aaf536b6cfa707441d98d3dc6a63e0618c72ae604c83f65",
    "01101": "97f3f237a4eb8db19d662f9edffe56e77c22525656652953e64daedf80b7069b",
    "01110": "7fa34251945ea5c48bc74698e793e582d3bc8cde66a050d0e51f9ce4dd692304",
    "01111": "a9e01130addb1b37677c2a2617f9bbed2f23d1e08b8dd332ea0f3a196d560014",
    "11000": "98207299363ea26cc5dd7e8045c543add980328b159844491c9697d4c3dd7229",
    "11001": "d8199e98c2b0be5271a4928c7c3d9c9fb77c6e4b1b49bdd9126dfbc20467c095",
    "11010": "7d2e8b3f1cbb5579f47d5977fbdce3f3fe48db9b4045566d55755455d9ee67ea",
    "11011": "15454dd59ab0e3429f3fcd66a38c4866945604c9f9ecfcf05d30a0ffb5ca162a",
    "11100": "3161b16927a60c2284279af5f6c79d8ca69f3f06127ace211cb0214e86dfc467",
    "11101": "5bfdf9263302886de47ca046b5ac02e9491f441a92a1cf647a64789c9bd0106c",
    "11110": "989e11bc043f0a0bbc13fd774a6445c2ae2a26d9693328f7f203d9f736f19e14",
    "11111": "a97f8c291e2f1863a2b980b63802b3b358a68da37c3cb3b2f0032c153e6926e0",
}
CURRENT_ALL_COMPONENTS_SHA256 = "8f3bd89e7d7b1cb74fcbf847a25f432b090b09c78437d6d4947f4492961e6128"


def apply_fixture(image, filename, replacement_field):
    fixture = json.loads((ROOT / "tests/fixtures" / filename).read_text(encoding="utf-8"))
    for change in fixture["changes"]:
        offset = change["offset"]
        current = bytes.fromhex(change["current_hex"])
        assert image[offset:offset + len(current)] == current
        image[offset:offset + len(current)] = bytes.fromhex(change[replacement_field])


def restore_030_controls(image):
    pe = PEImage.parse(image)
    section = pe.section(".uitab")
    scale = struct.pack("<I", pe.image_base + section.virtual_address + 0x50)
    assert image[0x1EBF8:0x1EBFC] == struct.pack("<I", 500)
    assert image[section.raw_offset + 0x50:section.raw_offset + 0x54] == struct.pack("<f", 100.0)
    for offset in (0x1E2DC, 0x1EC6F):
        assert image[offset:offset + 4] == scale
        image[offset:offset + 4] = struct.pack("<I", 0x100AC3B4)
    image[0x1EBF8:0x1EBFC] = struct.pack("<I", 50)
    image[section.raw_offset + 0x50:section.raw_offset + 0x54] = bytes(4)


def current_image(payload, name):
    path = Path(payload) / f"game-{name}.dll"
    if path.is_file():
        return path.read_bytes()
    from tests.release_fixtures import current_binary_images
    return current_binary_images()[0][name]


def release_036_image(payload, name):
    image = bytearray(current_image(payload, name))
    if int(name, 2) & 8:
        apply_fixture(image, "release_036_ui_delta.json", "release_036_hex")
    return image


def release_035_image(payload, name):
    image = release_036_image(payload, name)
    if int(name, 2) & 1:
        apply_fixture(image, "release_035_camera_delta.json", "release_035_hex")
    if int(name, 2) & 4:
        apply_fixture(image, "release_035_ai_delta.json", "release_035_hex")
    return image


def write_fixed_eye_variant(payload, name, destination):
    image = release_035_image(payload, name)
    apply_fixture(image, "fixed_eye_camera_delta.json", "fixed_eye_hex")
    if int(name, 2) & 8:
        restore_030_controls(image)
    assert hashlib.sha256(image).hexdigest() == FIXED_EYE_GAME_SHA256[name]
    Path(destination).write_bytes(image)


def write_legacy_variant(payload, name, destination):
    image = release_035_image(payload, name)
    if int(name, 2) & 1:
        apply_fixture(image, "fixed_eye_camera_delta.json", "fixed_eye_hex")
        apply_fixture(image, "legacy_camera_delta.json", "legacy_hex")
    if int(name, 2) & 8:
        restore_030_controls(image)
    digest = hashlib.sha256(image).hexdigest()
    assert digest == LEGACY_GAME_SHA256[name]
    Path(destination).write_bytes(image)
    return digest


def write_030_ui_variant(payload, name, destination):
    image = release_035_image(payload, name)
    restore_030_controls(image)
    digest = hashlib.sha256(image).hexdigest()
    assert digest == RELEASE_030_UI_GAME_SHA256[name]
    Path(destination).write_bytes(image)
    return digest


def write_035_variant(payload, name, destination):
    image = release_035_image(payload, name)
    digest = hashlib.sha256(image).hexdigest()
    assert digest == RELEASE_035_GAME_SHA256[name]
    Path(destination).write_bytes(image)
    return digest


def write_036_variant(payload, name, destination):
    image = release_036_image(payload, name)
    digest = hashlib.sha256(image).hexdigest()
    assert digest == RELEASE_036_GAME_SHA256[name]
    Path(destination).write_bytes(image)
    return digest
