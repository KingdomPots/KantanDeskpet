"""Local word suggestions through the Windows Spell Checking API."""
from contextlib import contextmanager
import ctypes as ct
import os
from uuid import UUID
from localization import tr

Pointer = ct.c_void_p


def method(obj, slot, result, *types):
    vtable = ct.cast(obj, ct.POINTER(ct.POINTER(Pointer))).contents
    return ct.WINFUNCTYPE(result, Pointer, *types)(vtable[slot])


def check_result(result):
    if result < 0:
        raise OSError(tr("Windows spelling service error ({code}).").format(code=f"0x{result & 0xffffffff:08x}"))


@contextmanager
def owned(obj):
    try:
        yield obj
    finally:
        if obj:
            method(obj, 2, ct.c_ulong)(obj)  # IUnknown::Release


def spelling(word, language):
    """Return (flagged, suggestions) for one committed word."""
    if os.name != "nt":
        raise OSError(tr("Windows spelling is unavailable."))
    ole = ct.OleDLL("ole32")
    # The UI thread already has COM initialized by Qt on Windows.
    clsid = UUID("7AB36653-1796-484B-BDFA-E74F1DB7C1DC").bytes_le
    iid = UUID("8E018A9D-2415-4677-BF08-794EA61F94BB").bytes_le
    factory = Pointer()
    try:
        ole.CoCreateInstance(clsid, None, ct.c_ulong(1), iid, ct.byref(factory))
        with owned(factory):
            checker = Pointer()
            # ISpellCheckerFactory::CreateSpellChecker
            check_result(method(factory, 5, ct.c_long, ct.c_wchar_p, ct.POINTER(Pointer))(
                factory, language, ct.byref(checker)
            ))
            with owned(checker):
                return check_word(checker, word)
    except OSError as exc:
        raise OSError(tr("Windows spelling is unavailable for {language}.").format(language=language)) from exc


def check_word(checker, word):
    errors, error = Pointer(), Pointer()
    # ISpellChecker::Check and IEnumSpellingError::Next
    check_result(method(checker, 4, ct.c_long, ct.c_wchar_p, ct.POINTER(Pointer))(
        checker, word, ct.byref(errors)
    ))
    with owned(errors):
        check_result(method(errors, 3, ct.c_long, ct.POINTER(Pointer))(errors, ct.byref(error)))
    with owned(error):
        if not error:
            return False, []
    suggestions = Pointer()
    check_result(method(checker, 5, ct.c_long, ct.c_wchar_p, ct.POINTER(Pointer))(
        checker, word, ct.byref(suggestions)
    ))
    choices = []
    with owned(suggestions):
        next_string = method(suggestions, 3, ct.c_long, ct.c_ulong, ct.POINTER(Pointer), Pointer)
        for _ in range(3):
            value = Pointer()
            if next_string(suggestions, 1, ct.byref(value), None) != 0:
                break
            try:
                choices.append(ct.wstring_at(value))
            finally:
                ct.windll.ole32.CoTaskMemFree(value)
    return True, choices
