"""Activar y desactivar en Windows, con un registro de mentira y una carpeta de Inicio de verdad."""

import sys
import types

import pytest

from bootscout import apply, lnk
from bootscout import scan_windows as sw
from bootscout.entry import Entry
from bootscout.winreg_source import RegKey, Source

ENV = {"APPDATA": r"C:\Users\Ana\AppData\Roaming", "PROGRAMDATA": r"C:\ProgramData", "SystemRoot": r"C:\Windows"}
MINE = r"C:\Users\Ana\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup"
COMMON = r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Startup"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
OLD = "Desactivados por boot-scout"
OFF = b"\x03" + b"\x00" * 11
ON = b"\x02" + b"\x00" * 11


@pytest.fixture
def registry(monkeypatch):
    """Un winreg que solo apunta lo que le escriben: {(rama, clave, nombre): valor}."""
    written = {}

    class Key:
        def __init__(self, hive, sub):
            self.where = (hive, sub)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER="HKCU",
        HKEY_LOCAL_MACHINE="HKLM",
        REG_BINARY=3,
        CreateKey=Key,
        SetValueEx=lambda key, name, _reserved, _type, value: written.__setitem__((*key.where, name), value),
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)
    return written


def shortcut(path):
    return Entry(id="x", name=path.stem, when="", where="", toggle={"kind": "startup-file", "file": str(path)})


def state(registry, name):
    return registry.get(("HKCU", f"{APPROVED}\\StartupFolder", name))


def test_disabling_a_shortcut_leaves_it_in_place_and_marks_it_like_task_manager(tmp_path, registry):
    # Una subcarpeta dentro de Inicio se abre sola en cada arranque: no se puede dejar ninguna ahí.
    link = tmp_path / "Steam.lnk"
    link.write_bytes(b"x")
    apply.set_enabled(shortcut(link), False)
    assert [p.name for p in tmp_path.iterdir()] == ["Steam.lnk"]
    assert state(registry, "Steam.lnk") == OFF


def test_enabling_a_shortcut_marks_it_as_enabled(tmp_path, registry):
    link = tmp_path / "Steam.lnk"
    link.write_bytes(b"x")
    apply.set_enabled(shortcut(link), True)
    assert state(registry, "Steam.lnk") == ON


def test_enabling_one_empties_the_old_subfolder_and_keeps_the_rest_disabled(tmp_path, registry):
    old = tmp_path / OLD
    old.mkdir()
    (old / "Steam.lnk").write_bytes(b"steam")
    (old / "Mega.lnk").write_bytes(b"mega")
    apply.set_enabled(shortcut(tmp_path / "Steam.lnk"), True)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Mega.lnk", "Steam.lnk"]
    assert (tmp_path / "Mega.lnk").read_bytes() == b"mega"
    assert state(registry, "Steam.lnk") == ON
    assert state(registry, "Mega.lnk") == OFF


def test_a_shortcut_that_came_back_is_not_overwritten_by_the_old_copy(tmp_path, registry):
    # El programa volvió a crear su acceso directo después de desactivarlo.
    old = tmp_path / OLD
    old.mkdir()
    (old / "Steam.lnk").write_bytes(b"viejo")
    (tmp_path / "Steam.lnk").write_bytes(b"nuevo")
    apply.set_enabled(shortcut(tmp_path / "Steam.lnk"), False)
    assert (tmp_path / "Steam.lnk").read_bytes() == b"nuevo"
    assert (old / "Steam.lnk").read_bytes() == b"viejo"
    assert state(registry, "Steam.lnk") == OFF


def startup_source(hive, folder, data):
    files = {f"{folder}\\Steam.lnk": lnk.build(r"C:\Steam\steam.exe", ""), r"C:\Steam\steam.exe": b"x"}
    return Source(
        registry={f"{hive}\\{APPROVED}\\StartupFolder": RegKey(values={"steam.lnk": data})}, files=files, env=ENV
    )


@pytest.mark.parametrize("hive, folder", [("HKCU", MINE), ("HKLM", COMMON)])
def test_a_shortcut_turned_off_in_task_manager_shows_as_disabled(hive, folder):
    (off,) = sw.startup_folder_entries(startup_source(hive, folder, OFF))
    (on,) = sw.startup_folder_entries(startup_source(hive, folder, ON))
    assert off.enabled is False and on.enabled is True


def test_a_32_bit_program_turned_off_in_task_manager_shows_as_disabled():
    # Los de 32 bits van en «Run32», no en «Run».
    reg = {
        r"HKLM\Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Run": RegKey(values={"X": r"C:\x.exe"}),
        f"HKLM\\{APPROVED}\\Run": RegKey(values={"X": ON}),
        f"HKLM\\{APPROVED}\\Run32": RegKey(values={"X": OFF}),
    }
    (entry,) = sw.run_key_entries(Source(registry=reg, files={r"c:\x.exe": b"x"}, env=ENV))
    assert entry.enabled is False


@pytest.mark.skipif(sys.platform != "win32", reason="usa el registro de Windows de verdad")
def test_with_the_real_registry_what_is_written_is_read_back(tmp_path):
    import winreg

    link = tmp_path / "boot-scout-prueba.lnk"
    link.write_bytes(b"x")
    key = f"{APPROVED}\\StartupFolder"
    try:
        for enabled, value in ((False, OFF), (True, ON)):
            apply.set_enabled(shortcut(link), enabled)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                assert winreg.QueryValueEx(handle, link.name) == (value, winreg.REG_BINARY)
    finally:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.DeleteValue(handle, link.name)
