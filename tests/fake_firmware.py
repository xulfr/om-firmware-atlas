"""A made-up update file for testing the workbench end to end: a few hand-written MN103 instructions in a
real container layout. It holds nothing from any camera."""
import struct

from tests.test_workbench import oe_component

BASE = 0x60021020
ENTRY, SPLIT, INNER, SHARED, TAIL, STRING = 0x00, 0x40, 0x60, 0x80, 0xb0, 0x1000
MESSAGE = b'made-up assert: buffer too small'


def image(constant):
    """image_entry calls SPLIT and INNER; SPLIT branches over the others to TAIL; INNER calls SHARED, which uses
    MESSAGE. CONSTANT differs between bodies, as addresses do in real firmware."""
    code = bytearray(b'\xcb' * 0x2000)  # nop

    def put(at, *parts):
        for part in parts:
            code[at:at + len(part)] = part
            at += len(part)
        return at

    def call(at, to):
        return put(at, b'\xcd' + struct.pack('<h', to - at) + b'\0\0')

    ret = b'\xdf\0\0'
    put(call(call(ENTRY, SPLIT), INNER), ret)
    put(SPLIT, b'\x40\x44', bytes((0xc8, TAIL - (SPLIT + 2))), ret)  # inc d0; inc d1; beq TAIL
    put(TAIL, b'\x48\x4c', ret)
    put(call(INNER, SHARED), ret)
    put(SHARED, b'\xfc\xdc' + struct.pack('<I', BASE + STRING), b'\xfc\xcc' + struct.pack('<I', constant),
        bytes((0xe1, 0xe2, 0xe4, 0xe6, 0xe8, 0xe9, 0xeb, 0xe3, 0xe7, 0xed)), ret)  # mov string,a0; mov K,d0; adds
    put(STRING, MESSAGE + b'\0')
    return bytes(code)


def update_file(constant):
    return oe_component(image(constant))
