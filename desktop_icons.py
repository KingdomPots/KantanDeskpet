"""Read Explorer desktop icon bounds without invoking icon actions."""
import ctypes as ct
from ctypes import wintypes as wt
import sys
from threading import Event, Thread


def read_icons(client):
    client.gen_dir = None
    uia = client.GetModule("UIAutomationCore.dll")
    automation = client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
    user = ct.WinDLL("user32")
    user.FindWindowExW.argtypes = (wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    user.FindWindowExW.restype = wt.HWND
    find = user.FindWindowExW
    desktop_roots = [find(None, None, "Progman", None)]
    worker = find(None, None, "WorkerW", None)
    while worker:
        desktop_roots.append(worker)
        worker = find(None, worker, "WorkerW", None)
    condition = automation.CreatePropertyCondition(uia.UIA_ControlTypePropertyId, uia.UIA_ListItemControlTypeId)
    for root in filter(None, desktop_roots):
        shell = find(root, None, "SHELLDLL_DefView", None)
        if not shell:
            continue
        view = find(shell, None, "SysListView32", None)
        if view:
            icons = automation.ElementFromHandle(view).FindAll(uia.TreeScope_Children, condition)
            result = []
            for index in range(min(icons.Length, 512)):
                icon = icons.GetElement(index)
                rect = icon.CurrentBoundingRectangle
                if not icon.CurrentIsOffscreen and rect.left < rect.right and rect.top < rect.bottom:
                    result.append((("icon", tuple(icon.GetRuntimeId())),
                                   (rect.left, rect.top, rect.right, rect.bottom)))
            return result
    return []


class IconScanner:
    def __init__(self):
        self.stop()

    def start(self):
        self.stop()
        if sys.platform == "win32":
            stopping = Event()
            self.stopping = stopping
            Thread(target=self.scan, args=(stopping,), daemon=True).start()

    def stop(self):
        if getattr(self, "stopping", None) is not None:
            self.stopping.set()
        self.stopping = None
        self.icons = []

    def scan(self, stopping):
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except (ImportError, OSError):
            return
        try:
            while not stopping.is_set():
                try:
                    icons = read_icons(comtypes.client)
                except (OSError, AttributeError, TypeError, comtypes.COMError):
                    icons = []
                if not stopping.is_set():
                    self.icons = icons
                stopping.wait(0.8)
        finally:
            comtypes.CoUninitialize()
