"""Clawd's windows on the Windows desktop.

Two see-through windows: one with him in it, which catches the mouse only
where he is, and one with what he says, which never does. Neither takes the
keyboard away from the window somebody is typing in. He sees where the other
windows are and where the mouse is, nothing else.
"""
from __future__ import annotations

import ctypes
import os
import time
import webbrowser
from ctypes import wintypes as w
from datetime import datetime
from threading import Thread
from typing import Callable

from app.clawd import art, bubble, pet as life
from app.utils.logging import get_logger

logger = get_logger(__name__)

APP_TITLE = "News Clipper"          # in the title of every page of the app
TICK = 33                           # milliseconds between two pictures
SIZES = {"s": 3, "m": 4, "l": 6}    # screen pixels to one of his, at 100 %

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("more", ctypes.c_int), ("each", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HANDLE),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                ("compression", w.DWORD), ("image", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG),
                ("used", w.DWORD), ("important", w.DWORD), ("colours", w.DWORD * 3)]


class BLEND(ctypes.Structure):
    _fields_ = [("op", w.BYTE), ("flags", w.BYTE), ("alpha", w.BYTE), ("format", w.BYTE)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("whole", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


def _bind(name: str, table: dict):
    """A Windows library with the types of its functions filled in."""
    dll = ctypes.WinDLL(name, use_last_error=True)
    for function, (result, *arguments) in table.items():
        try:
            f = getattr(dll, function)
        except AttributeError:              # not on this Windows
            continue
        f.restype, f.argtypes = result, arguments
    return dll


P = ctypes.POINTER
user32 = _bind("user32", {
    "RegisterClassW": (w.ATOM, P(WNDCLASS)),
    "CreateWindowExW": (w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4,
                        w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID),
    "DefWindowProcW": (LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
    "DestroyWindow": (w.BOOL, w.HWND), "ShowWindow": (w.BOOL, w.HWND, ctypes.c_int),
    "SetWindowPos": (w.BOOL, w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT),
    "UpdateLayeredWindow": (w.BOOL, w.HWND, w.HDC, P(w.POINT), P(w.SIZE), w.HDC, P(w.POINT), w.COLORREF, P(BLEND), w.DWORD),
    "GetMessageW": (w.BOOL, P(w.MSG), w.HWND, w.UINT, w.UINT), "TranslateMessage": (w.BOOL, P(w.MSG)),
    "DispatchMessageW": (LRESULT, P(w.MSG)), "PostQuitMessage": (None, ctypes.c_int),
    "PostMessageW": (w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
    "SetTimer": (ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID),
    "SetCapture": (w.HWND, w.HWND), "ReleaseCapture": (w.BOOL,),
    "GetCursorPos": (w.BOOL, P(w.POINT)), "SetCursor": (w.HANDLE, w.HANDLE), "LoadCursorW": (w.HANDLE, w.HINSTANCE, w.LPVOID),
    "GetDoubleClickTime": (w.UINT,), "GetAsyncKeyState": (ctypes.c_short, ctypes.c_int), "GetSystemMetrics": (ctypes.c_int, ctypes.c_int),
    "MonitorFromPoint": (w.HANDLE, w.POINT, w.DWORD), "GetMonitorInfoW": (w.BOOL, w.HANDLE, P(MONITORINFO)),
    "EnumWindows": (w.BOOL, ENUMPROC, w.LPARAM), "IsWindow": (w.BOOL, w.HWND), "IsWindowVisible": (w.BOOL, w.HWND),
    "IsIconic": (w.BOOL, w.HWND), "GetWindowRect": (w.BOOL, w.HWND, P(w.RECT)),
    "GetWindowLongW": (w.LONG, w.HWND, ctypes.c_int), "GetWindowTextLengthW": (ctypes.c_int, w.HWND),
    "GetWindowTextW": (ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int), "GetClassNameW": (ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
    "GetWindowThreadProcessId": (w.DWORD, w.HWND, P(w.DWORD)),
    "GetForegroundWindow": (w.HWND,), "SetForegroundWindow": (w.BOOL, w.HWND),
    "CreatePopupMenu": (w.HMENU,), "AppendMenuW": (w.BOOL, w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR),
    "TrackPopupMenu": (w.BOOL, w.HMENU, w.UINT, *[ctypes.c_int] * 3, w.HWND, w.LPVOID), "DestroyMenu": (w.BOOL, w.HMENU),
    "EndMenu": (w.BOOL,),
    "SystemParametersInfoW": (w.BOOL, w.UINT, w.UINT, w.LPVOID, w.UINT),
    "SetProcessDpiAwarenessContext": (w.BOOL, w.HANDLE), "SetProcessDPIAware": (w.BOOL,),
    "OpenInputDesktop": (w.HANDLE, w.DWORD, w.BOOL, w.DWORD), "CloseDesktop": (w.BOOL, w.HANDLE),
})
gdi32 = _bind("gdi32", {
    "CreateCompatibleDC": (w.HDC, w.HDC), "SelectObject": (w.HGDIOBJ, w.HDC, w.HGDIOBJ), "DeleteObject": (w.BOOL, w.HGDIOBJ),
    "CreateDIBSection": (w.HBITMAP, w.HDC, P(BITMAPINFO), w.UINT, P(ctypes.c_void_p), w.HANDLE, w.DWORD),
    "GdiFlush": (w.BOOL,), "GetDeviceCaps": (ctypes.c_int, w.HDC, ctypes.c_int),
})
kernel32 = _bind("kernel32", {"GetModuleHandleW": (w.HMODULE, w.LPCWSTR)})
shell32 = _bind("shell32", {"SHQueryUserNotificationState": (ctypes.c_long, P(ctypes.c_int))})
try:
    dwmapi = _bind("dwmapi", {"DwmGetWindowAttribute": (ctypes.c_long, w.HWND, w.DWORD, w.LPVOID, w.DWORD)})
except OSError:
    dwmapi = None
try:
    shcore = _bind("shcore", {"GetDpiForMonitor": (ctypes.c_long, w.HANDLE, ctypes.c_int, P(w.UINT), P(w.UINT)),
                              "SetProcessDpiAwareness": (ctypes.c_long, ctypes.c_int)})
except OSError:
    shcore = None

LAYERED, TOPMOST, TOOL, NO_ACTIVATE, CLICK_THROUGH = 0x80000, 0x8, 0x80, 0x8000000, 0x20
NEAREST = 2


def real_pixels() -> None:
    """Tell Windows that this program deals with every screen's scaling
    itself. Before the first window."""
    for ask in (lambda: user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)),
                lambda: shcore.SetProcessDpiAwareness(2) == 0, lambda: user32.SetProcessDPIAware()):
        try:
            if ask():
                return
        except (AttributeError, OSError):
            pass


def wants_movement() -> bool:
    """False when animations are turned off in Windows' accessibility settings."""
    on = w.BOOL(True)
    return bool(on.value) if user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0) else True


# --- what he sees -------------------------------------------------------------------------
class Desktop(life.World):
    def __init__(self):
        self._mine = os.getpid()
        self._monitors: dict[int, tuple[float, tuple[int, int, int, int], float]] = {}
        self._parts: dict[int, tuple[int, int]] = {}        # the visible part of each top edge
        self._scanned = -9.0
        self._tops: list[life.Ledge] = []

    # screens ----------------------------------------------------------------
    def _monitor(self, x: float, y: float) -> tuple[tuple[int, int, int, int], float]:
        handle = user32.MonitorFromPoint(w.POINT(round(x), round(y)), NEAREST)
        known = self._monitors.get(handle or 0)
        if known and time.monotonic() - known[0] < 0.7:
            return known[1:]
        info = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
        if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            return ((0, 0, 1280, 720), 1.0)
        r, zoom = info.work, 1.0
        across, down = w.UINT(96), w.UINT(96)
        if shcore and shcore.GetDpiForMonitor(handle, 0, ctypes.byref(across), ctypes.byref(down)) == 0:
            zoom = across.value / 96
        self._monitors[handle or 0] = (time.monotonic(), (r.left, r.top, r.right, r.bottom), zoom)
        return (r.left, r.top, r.right, r.bottom), zoom

    def area(self, x: float, y: float) -> tuple[int, int, int, int]:
        return self._monitor(x, y)[0]

    def zoom(self, x: float, y: float) -> float:
        return self._monitor(x, y)[1]

    def cursor(self) -> tuple[int, int]:
        p = w.POINT()
        return (p.x, p.y) if user32.GetCursorPos(ctypes.byref(p)) else (-9999, -9999)

    # the other windows --------------------------------------------------------
    @staticmethod
    def _frame(window) -> tuple[int, int, int, int]:
        """Where a window is to the eye: without the invisible border Windows adds."""
        r = w.RECT()
        if not dwmapi or dwmapi.DwmGetWindowAttribute(window, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            user32.GetWindowRect(window, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    @staticmethod
    def _hidden(window) -> bool:
        """Not to be seen: invisible, minimised, or on another virtual desktop."""
        if not user32.IsWindowVisible(window) or user32.IsIconic(window):
            return True
        cloaked = ctypes.c_int(0)
        return bool(dwmapi and dwmapi.DwmGetWindowAttribute(window, 14, ctypes.byref(cloaked), 4) == 0 and cloaked.value)

    def ledges(self) -> list[life.Ledge]:
        """The windows with a top edge to stand on, as far as it can be seen."""
        if time.monotonic() - self._scanned < 0.2:
            return self._tops
        above: list[tuple[int, int, int, int]] = []         # the windows in front of the next one
        tops: list[life.Ledge] = []

        def one(window, _):
            if self._hidden(window):
                return True
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            style = user32.GetWindowLongW(window, -20)
            if owner.value == self._mine or style & CLICK_THROUGH or (style & LAYERED and style & TOOL):
                return True                 # himself, or a sheet of glass over the screen
            left, top, right, bottom = self._frame(window)
            if right - left < 40 or bottom - top < 30:
                return True
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(window, name, 64)
            if name.value in ("Progman", "WorkerW"):        # the desktop itself
                return True
            if user32.GetWindowTextLengthW(window) and not style & TOOL and "TrayWnd" not in name.value:
                seen = longest_free(left, right, [(a, c) for a, b, c, d in above if b <= top + 2 < d])
                if seen:
                    tops.append(life.Ledge(window, *seen, top))
                    self._parts[window] = (seen[0] - left, right - seen[1])
            above.append((left, top, right, bottom))
            return True
        self._parts = {}
        user32.EnumWindows(ENUMPROC(one), 0)
        self._scanned, self._tops = time.monotonic(), tops
        return tops

    def ledge(self, number: int) -> life.Ledge | None:
        """Asked all the time while he stands on it, so only that one window is
        looked at; what covers it, a few times a second."""
        if time.monotonic() - self._scanned > 0.35:
            self.ledges()
        if number not in self._parts or not user32.IsWindow(number) or self._hidden(number):
            return None
        left, top, right, _ = self._frame(number)
        a, b = self._parts[number]
        return life.Ledge(number, left + a, right - b, top) if right - b > left + a else None

    # the person ------------------------------------------------------------------
    def watching(self) -> bool:
        """Is a page of the app in front?"""
        title = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(user32.GetForegroundWindow(), title, 300)
        return APP_TITLE in title.value

    @staticmethod
    def not_now() -> bool:
        """A film, a game or a presentation fills the screen, or the PC is locked."""
        state = ctypes.c_int(0)
        if shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
        if state.value == 1:                # nobody there: locked, or a screen saver
            desk = user32.OpenInputDesktop(0, False, 0x0100)
            if desk:
                user32.CloseDesktop(desk)
            return not desk
        return state.value in (2, 3, 4)

    def now(self) -> datetime:
        return datetime.now()


def longest_free(left: int, right: int, covered: list[tuple[int, int]]) -> tuple[int, int] | None:
    """The longest part of left..right that none of these stretches covers."""
    best, at = None, left
    for a, b in sorted(covered) + [(right, right)]:
        if min(a, right) - at > (best[1] - best[0] if best else 0):
            best = (at, min(a, right))
        at = max(at, b)
        if at >= right:
            break
    return best


# --- a see-through window -----------------------------------------------------------------------
class Layer:
    """A window that is exactly the picture it is given."""
    _classes: dict[str, WNDPROC] = {}

    def __init__(self, title: str, answer: Callable, more: int = 0):
        name = f"Clawd{len(Layer._classes)}"
        self._proc = WNDPROC(answer)                    # has to outlive the window
        Layer._classes[name] = self._proc
        here = kernel32.GetModuleHandleW(None)
        known = WNDCLASS(proc=self._proc, instance=here, name=name)
        user32.RegisterClassW(ctypes.byref(known))
        self.handle = user32.CreateWindowExW(LAYERED | TOPMOST | TOOL | NO_ACTIVATE | more, name, title,
                                             0x80000000, 0, 0, 1, 1, None, None, here, None)    # WS_POPUP
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._dc = gdi32.CreateCompatibleDC(None)
        self._bitmap, self._bits, self._size = None, ctypes.c_void_p(), (0, 0)
        self._at = (0, 0)
        self.shown = False

    def show(self, image, x: int, y: int) -> None:
        """This picture (premultiplied alpha), there."""
        if image.size != self._size:
            self._make(*image.size)
        data = image.tobytes("raw", "BGRa")
        gdi32.GdiFlush()
        ctypes.memmove(self._bits, data, len(data))
        user32.UpdateLayeredWindow(self.handle, None, ctypes.byref(w.POINT(x, y)), ctypes.byref(w.SIZE(*image.size)),
                                   self._dc, ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(BLEND(0, 0, 255, 1)), 2)
        self._at = (x, y)
        if not self.shown:
            self.shown = True
            user32.ShowWindow(self.handle, 4)                       # SW_SHOWNOACTIVATE
            self.raise_()

    def move(self, x: int, y: int) -> None:
        if (x, y) != self._at:
            self._at = (x, y)
            user32.SetWindowPos(self.handle, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010 | 0x0200)   # keep size, order; no activation

    def raise_(self) -> None:
        user32.SetWindowPos(self.handle, w.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0200)

    def hide(self) -> None:
        if self.shown:
            self.shown = False
            user32.ShowWindow(self.handle, 0)

    def _make(self, width: int, height: int) -> None:
        info = BITMAPINFO(size=40, width=width, height=-height, planes=1, bits=32)
        new = gdi32.CreateDIBSection(self._dc, ctypes.byref(info), 0, ctypes.byref(self._bits), None, 0)
        if not new:
            raise ctypes.WinError(ctypes.get_last_error())
        gdi32.SelectObject(self._dc, new)
        if self._bitmap:
            gdi32.DeleteObject(self._bitmap)
        self._bitmap, self._size = new, (width, height)


# --- the two together ------------------------------------------------------------------------------
class Stage:
    """Shows him, hands the mouse on to him, and lets time pass."""

    def __init__(self, preferences: dict, remember: Callable[..., None], errand_of: Callable,
                 open_app: Callable[[str], None]):
        self.world = Desktop()
        self._open_app = open_app
        self.pet = life.Pet(self.world, preferences, still=not wants_movement(),
                            double_ms=user32.GetDoubleClickTime(), remember=remember, open_page=self._open)
        self.errand = errand_of(self.pet)
        self.him = Layer("Clawd", self._answer)
        self.words = Layer("Clawd 말풍선", lambda *m: user32.DefWindowProcW(*m), CLICK_THROUGH)
        self._cursor = user32.LoadCursorW(None, ctypes.c_void_p(32649))         # a hand
        self._last = self._born = time.perf_counter()
        self._looked = self._checked = -9.0
        self._away = False
        self._down = False
        self._firm = 0.0                    # when the button was last known to be down
        self._been = False                  # has been out at all
        self._shown = self._said = None
        self._reach = 0.0
        self._ending = 0.0

    def run(self) -> None:
        user32.SetTimer(self.him.handle, 1, TICK, None)
        message = w.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))

    # messages --------------------------------------------------------------------
    def _answer(self, window, message, wparam, lparam):
        try:
            answer = self._on(message, wparam)
        except Exception as e:              # he stumbles, he does not fall
            logger.warning(f"[Clawd] {type(e).__name__}: {e}", exc_info=True)
            answer = 0
        return user32.DefWindowProcW(window, message, wparam, lparam) if answer is None else answer

    def _on(self, message: int, wparam: int):
        if message == 0x0113:                               # WM_TIMER
            self._beat()
        elif message == 0x0200:                             # WM_MOUSEMOVE
            (self.pet.drag if self._down else self.pet.hover)(*self.world.cursor())
            if self._down and time.perf_counter() - self._last > 0.012:
                self._beat()                # at the hand, not a step behind it
        elif message == 0x0201:                             # WM_LBUTTONDOWN
            self._down, self._firm = True, 0.0
            user32.SetCapture(self.him.handle)
            self.pet.press(*self.world.cursor())
        elif message in (0x0202, 0x0215):                   # WM_LBUTTONUP, WM_CAPTURECHANGED
            if self._down:
                self._down = False
                self.pet.release(*self.world.cursor())
                if message == 0x0202:
                    user32.ReleaseCapture()
        elif message == 0x0205:                             # WM_RBUTTONUP
            self._menu()
        elif message == 0x0021:                             # WM_MOUSEACTIVATE
            return 3                                        # the click counts, the focus stays
        elif message == 0x0020:                             # WM_SETCURSOR
            user32.SetCursor(self._cursor)
            return 1
        elif message == 0x0010:                             # WM_CLOSE
            self._leave_quickly()
        elif message == 0x0016 and wparam:                  # WM_ENDSESSION: Windows shuts down
            user32.DestroyWindow(self.him.handle)
        elif message == 0x0002:                             # WM_DESTROY
            user32.PostQuitMessage(0)
        else:
            return None
        return 0

    def _in_hand(self, now: float) -> None:
        """He goes where the hand goes, also over a window that keeps the mouse
        to itself, and is let go even when nobody tells him that it was done."""
        self.pet.drag(*self.world.cursor())
        if user32.GetAsyncKeyState(2 if user32.GetSystemMetrics(23) else 1) < 0:       # 23: the buttons are swapped
            self._firm = now
        elif self._firm and now - self._firm > 0.25:
            self._on(0x0202, 0)

    # a moment -----------------------------------------------------------------------
    def _beat(self) -> None:
        now = time.perf_counter()
        passed, self._last = (now - self._last) * 1000, now
        if now - self._looked > 0.2:
            self._looked = now
            if not self.errand.look():
                self._leave_quickly()
        if now - self._checked > 1.0:
            self._checked = now
            away, self._away = self._away, self.world.not_now()
            if away and not self._away:
                self._shown = self._said = None
        pet = self.pet
        if self._ending and now > self._ending:
            user32.DestroyWindow(self.him.handle)
            return
        if self._away:                      # his time stands still until he is seen again
            self.him.hide()
            self.words.hide()
            return
        if self._down:
            self._in_hand(now)
        self._fit()
        pet.tick(passed)
        if pet.state == "gone":
            self.him.hide()
            self.words.hide()
            # Nothing to come for within a few seconds of the start, or done.
            if self._been or now - self._born > 5:
                user32.DestroyWindow(self.him.handle)
            return
        self._been = True
        self._draw()

    def _leave_quickly(self) -> None:
        """The app closes, or its files are about to be replaced."""
        if not self._ending:
            self._ending = time.perf_counter() + 1.6
            user32.EndMenu()
            self.pet.leave("poof")

    def _fit(self) -> None:
        """As big as asked for, on the screen he is on."""
        x, y = (self.pet.middle, self.pet.ground - 8) if self.pet.state != "gone" else self.world.cursor()
        zoom = self.world.zoom(x, y)
        size = self.pet.prefs.get("size", "m")
        px = max(2, round(SIZES[size] * zoom))
        self._look = bubble.look(zoom * (1.25 if size == "l" else 1))
        if px != self.pet.px:
            self.pet.resize(px)

    def _draw(self) -> None:
        pet = self.pet
        pose, x, y = pet.view()
        key = (pet.px, pet.state, repr(pose))
        if key != self._shown or not self.him.shown:
            self._shown = key
            self.him.show(picture(pose, pet.px, pet.state in ("free", "held", "air")), x, y)
        else:
            self.him.move(x, y)

        said = pet.bubble
        area = self.world.area(pet.middle, pet.ground - 8)
        feet = pet.ground - pet.actor.alt * pet.px
        if not said or feet < area[1]:
            self.words.hide()
            self._said = None
            return
        # Above whatever he is up to; when that is gone it sinks gently.
        new = self._said is None or self._said[0] != said.text
        self._reach = max(pet.actor.reach(), 0 if new else self._reach - 0.8)
        letters = said.shown(pet.t)
        bx, by, tail, below = bubble.place(said.text, self._look, pet.middle + pose["ox"] * pet.px * pet.actor.facing,
                                           feet - round(self._reach) * pet.px, feet, area)
        key = (said.text, letters, self._look, tail, below)
        if key != self._said or not self.words.shown:
            self._said = key
            self.words.show(bubble.draw(said.text, letters, self._look, tail, below).convert("RGBa"), bx, by)
        else:
            self.words.move(bx, by)

    # his menu ----------------------------------------------------------------------------
    def _menu(self) -> None:
        pet = self.pet
        if pet.state in ("in", "out", "gone"):
            return
        commands: list[str] = [""]
        size, hat, wear = pet.prefs.get("size", "m"), pet.prefs.get("hat"), pet.prefs.get("wear")

        def menu(*entries) -> int:
            handle = user32.CreatePopupMenu()
            for text, what, *ticked in entries:
                if not text:
                    user32.AppendMenuW(handle, 0x0800, 0, None)                     # a line
                elif isinstance(what, int):
                    user32.AppendMenuW(handle, 0x0010, what, text)                  # opens another one
                else:
                    commands.append(what)
                    user32.AppendMenuW(handle, 0x0008 if ticked and ticked[0] else 0, len(commands) - 1, text)
            return handle

        line = ("", "")
        snacks = menu(("아무거나", "snack:"), line, *((name, f"snack:{key}") for key, name in life.SNACKS.items()))
        games = menu(("알아서 해 봐", "play:"), line, *((name, f"play:{key}") for key, name in life.GAMES.items()))
        hats = menu(("맨머리", "hat:", not hat), line, *((name, f"hat:{key}", key == hat) for key, name in life.CLOTHES.items()))
        extras = menu(("없이", "wear:", not wear), line, *((name, f"wear:{key}", key == wear) for key, name in life.EXTRAS.items()))
        sizes = menu(*((name, f"size:{key}", key == size) for key, name in (("s", "작게"), ("m", "보통"), ("l", "크게"))))
        top = menu(("지금 어디까지 했어?", "status"), ("클리퍼 열기", "open"), line,
                   ("간식 주기", snacks), ("같이 놀기", games), ("모자 씌우기", hats), ("꾸미기", extras), line,
                   ("크기", sizes), ("조용히 있기", "quiet", pet.quiet), line,
                   ("이번엔 들어가 있어", "go"), ("앞으로 나오지 않기", "never"))
        before = user32.GetForegroundWindow()
        user32.SetForegroundWindow(self.him.handle)         # or the menu would not close by itself
        x, y = self.world.cursor()
        chosen = user32.TrackPopupMenu(top, 0x0100 | 0x0080 | 0x0002, x, y, 0, self.him.handle, None)
        user32.DestroyMenu(top)
        if before:
            user32.SetForegroundWindow(before)
        if chosen:
            pet.do(commands[chosen])

    # out of here -------------------------------------------------------------------------------
    def _open(self, url: str) -> None:
        def go() -> None:
            try:
                if url.startswith("http://localhost:"):
                    webbrowser.open(url)
                else:
                    self._open_app(url)
            except OSError as e:
                logger.warning(f"[Clawd] 클리퍼를 열지 못함 | {e}")
        Thread(target=go, name="clawd-open", daemon=True).start()


def picture(pose: dict, px: int, solid: bool):
    """The frame for the window. `solid`: he can be taken by his whole body,
    not only where there is a pixel of him (nearly clear, so not to be seen)."""
    from PIL import Image

    im = art.picture(pose)
    if solid and not pose["hide"]:
        dots = im.load()
        x0, y0 = art.BX + int(pose["ox"]), art.BY + int(pose["oy"]) + pose["dy"]
        for y in range(max(0, y0 - 2), min(art.H, y0 + art.BODY_H)):
            for x in range(max(0, x0 - 2), min(art.W, x0 + art.BODY_W + 2)):
                if not dots[x, y][3]:
                    dots[x, y] = (0, 0, 0, 1)
    return im.convert("RGBa").resize((art.W * px, art.H * px), Image.Resampling.NEAREST)
