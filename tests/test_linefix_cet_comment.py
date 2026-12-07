"""LA-1566 pins: CET documentation matches the debug-directory parser."""

import inspect

import obfuscator.native_harden as native_harden
from tests.test_native_harden import PE_HARDENED, _pe_with_debug_ext


def test_check_comment_names_type20_not_optional_header_bit():
    source = inspect.getsource(native_harden.check)
    assert "DEBUG-DIRECTORY TYPE-20" in source
    assert "IMAGE_DEBUG_TYPE_EX_DLLCHARACTERISTICS" in source
    assert "0x8000 bit is TERMINAL_SERVER_AWARE" in source
    assert "CET COMPAT IS A DllCharacteristics BIT" not in source


def test_optional_header_8000_still_does_not_parse_as_cet():
    report = native_harden.verify_pe_bytes(
        _pe_with_debug_ext(0, dll=PE_HARDENED | 0x8000))
    assert report["terminal_server_aware"] is True
    assert report["cet_compat"] is False


def test_type20_cet_payload_still_parses_as_cet():
    report = native_harden.verify_pe_bytes(
        _pe_with_debug_ext(native_harden.IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT))
    assert report["cet_compat"] is True
    assert report["ex_dllcharacteristics"] == 1
