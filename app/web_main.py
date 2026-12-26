"""TACMonkey's window: a WebView2 window (pywebview) over app/web, with api.Api as its Python side.

start() opens it (TACMonkey.exe is tacmonkey_web.pyw). There is no other window since 3.0, so what
can keep it from opening is said in a message box: no Microsoft Edge WebView2 Runtime on this PC
(with the way to Microsoft's download page), or an error (details in errors.log).
"""
import sys
import winreg

import app_config

WEB = app_config.RES_DIR / "web" / "index.html"
# Microsoft Edge WebView2 Runtime's id under EdgeUpdate\Clients (machine-wide or per-user)
WEBVIEW2 = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
DOWNLOAD = "https://developer.microsoft.com/en-us/microsoft-edge/webview2/consumer/"


def webview2_version():
    """The installed WebView2 Runtime's version ("120.0...") or None."""
    keys = [(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}")]
    for root, path in keys:
        try:
            with winreg.OpenKey(root, path) as k:
                v = str(winreg.QueryValueEx(k, "pv")[0])
                if v and v != "0.0.0.0":
                    return v
        except OSError:
            continue
    return None


def loader_version():
    """The same from Microsoft's own loader, which pywebview brings along: it also finds a runtime
    that isn't in the usual registry keys. None when it finds none, or can't be asked."""
    import ctypes
    import os
    import platform
    arch = {"AMD64": "win-x64", "ARM64": "win-arm64"}.get(platform.machine(), "win-x86")
    try:
        import webview
        dll = ctypes.WinDLL(os.path.join(os.path.dirname(webview.__file__), "lib", "runtimes", arch,
                                         "native", "WebView2Loader.dll"))
        found = ctypes.c_void_p()
        ask = dll.GetAvailableCoreWebView2BrowserVersionString
        ask.argtypes, ask.restype = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long
        if ask(None, ctypes.byref(found)) != 0 or not found.value:
            return None
        version = ctypes.wstring_at(found.value)
        free = ctypes.windll.ole32.CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        free(found)
        return version or None
    except (ImportError, OSError, AttributeError):
        return None


def box(text, kind=0x10):
    """A Windows message box; kind 0x10: an error with OK, 0x34: a question with Yes / No.
    True for Yes."""
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, "TACMonkey", kind | 0x10000) == 6


def start():
    """Open the window; returns the exit code (1: it couldn't, and a message said why)."""
    try:
        import webview  # noqa: F401
        if not (webview2_version() or loader_version()):
            return no_webview2()
        main()
        return 0
    except Exception as e:
        app_config.log_error("TACMonkey, opening the window")
        box(f"TACMonkey couldn't open: {e!r}\n\nThe details are in errors.log in "
            f"{app_config.APP_DIR}.")
        return 1


def no_webview2():
    app_config.log_note("Microsoft Edge WebView2 Runtime isn't installed: TACMonkey can't open")
    if box("TACMonkey's window needs Microsoft Edge WebView2, a free part of Windows that isn't on "
           "this PC.\n\nOpen Microsoft's download page now? Install it (the Evergreen "
           "Bootstrapper), then start TACMonkey again.", 0x34):
        import webbrowser
        webbrowser.open(DOWNLOAD)
    return 1


def free_port(first=42001):
    """The port the window's page is served on. pywebview always takes 42001, so a second
    TACMonkey (another version, or one run from source) showed the FIRST one's page files with its
    own Python behind them (seen 2026-12-13): 42001 when it's free, else any free port."""
    import socket
    for port in (first, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", port))
                return sock.getsockname()[1]
        except OSError:
            continue
    return None


def main():
    import webview

    import api as api_mod
    api = api_mod.Api()
    s = api._s
    geo = s.get("web_window") if isinstance(s.get("web_window"), dict) else {}
    window = webview.create_window(
        f"TACMonkey {app_config.VERSION}", url=str(WEB), js_api=api,
        width=int(geo.get("w") or 1280), height=int(geo.get("h") or 800),
        x=geo.get("x"), y=geo.get("y"), min_size=(900, 600),
        background_color="#07070a", on_top=s.flag("on_top"), text_select=True)
    api._window = window

    def closing():
        try:
            s["web_window"] = {"w": window.width, "h": window.height, "x": window.x, "y": window.y}
            s.save()
        except Exception:
            pass
        api._runner.halt()   # a farm left running would keep tapping with no window to stop it
        return True

    window.events.closing += closing
    # Windows takes the window's icon from the exe (installed) or python; pywebview's icon= wants
    # an .ico there and crashes on a .png
    webview.start(gui="edgechromium", private_mode=False, http_port=free_port(),
                  storage_path=str(app_config.APP_DIR / "webview"))
    api._after_close()
