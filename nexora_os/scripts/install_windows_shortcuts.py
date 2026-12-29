"""Restore current-user Aeris shortcuts, respecting redirected Desktop folders."""
from pathlib import Path
import ctypes
import os
import win32com.client
from win32com.propsys import propsys, pscon
import pythoncom
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "venv/Scripts/pythonw.exe"


def install():
    if not EXE.is_file():
        raise FileNotFoundError(EXE)
    shell = win32com.client.Dispatch("WScript.Shell")
    icon = Path(os.environ["LOCALAPPDATA"]) / "Aeris" / "Aeris-Ember.ico"
    icon.parent.mkdir(parents=True, exist_ok=True)
    sizes = [(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)]
    with Image.open(ROOT / "frontend/public/aeris-512.png") as logo:
        logo.save(icon, format="ICO", sizes=sizes)
    with Image.open(icon) as saved:
        assert set(sizes) == saved.ico.sizes()
    for folder in ("Desktop", "Programs"):
        path = Path(shell.SpecialFolders.Item(folder)) / "Aeris.lnk"
        existed = path.exists()
        link = shell.CreateShortcut(str(path))
        if existed and Path(link.TargetPath) not in (ROOT.parent / "Aeris.exe", EXE):
            raise ValueError(f"Unrelated shortcut at {path}")
        link.TargetPath = str(EXE)
        link.Arguments = f'-E -s "{ROOT / "aeris_windows.py"}"'
        link.WorkingDirectory = str(ROOT)
        link.IconLocation = f"{icon},0"
        link.Description = "Open Aeris"
        link.WindowStyle = 1
        link.Save()
        properties = propsys.SHGetPropertyStoreFromParsingName(str(path), None, 2, propsys.IID_IPropertyStore)
        properties.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType("Aeris.Windows.Assistant", pythoncom.VT_LPWSTR))
        properties.Commit()
        del properties
        saved = shell.CreateShortcut(str(path))
        assert Path(saved.TargetPath) == EXE and saved.IconLocation == f"{icon},0"
        # Notify Explorer of just the changed item, without resetting other icons.
        ctypes.windll.shell32.SHChangeNotify(0x2000 if existed else 2, 5, ctypes.c_wchar_p(str(path)), None)
        print("Updated" if existed else "Created", path)


if __name__ == "__main__":
    install()
