"""Tests of the setup (installer/setup.pyw): is the game / the app running, in any Windows
language, and a click that fails says so. Installs nothing, opens no window.

    python tests/setup_test.py
"""
import importlib.machinery
import importlib.util
import pathlib
import queue
import subprocess
import sys
import traceback
import types

FILE = pathlib.Path(__file__).resolve().parents[1] / "installer" / "setup.pyw"
loader = importlib.machinery.SourceFileLoader("tm_setup", str(FILE))
setup = importlib.util.module_from_spec(importlib.util.spec_from_loader("tm_setup", loader))
sys.dont_write_bytecode = True
loader.exec_module(setup)

# tasklist's "no tasks are running" in the console's code page, as those Windows print it
NOT_RUNNING = {
    "English": "INFO: No tasks are running which match the specified criteria.".encode("cp437"),
    "German": "INFORMATION: Es werden keine Aufgaben mit den angegebenen Kriterien "
              "ausgeführt.".encode("cp850"),
    "Turkish": "BİLGİ: Belirtilen ölçütlerle eşleşen çalışan görev yok.".encode("cp857"),
    "Japanese": "情報: 指定された条件に一致するタスクは実行されていません。".encode("cp932"),
}


def tasklist(out):
    """subprocess.run answering like the real one: bytes, or text in this PC's code page."""
    def run(cmd, **kw):
        assert cmd[0] == "tasklist", cmd
        if isinstance(out, Exception):
            raise out
        text = kw.get("text") or kw.get("encoding") or kw.get("universal_newlines")
        return types.SimpleNamespace(stdout=out.decode("cp1252") if text and out else out)
    return run


def running(out, exe=setup.GAME_EXE):
    real, setup.subprocess.run = setup.subprocess.run, tasklist(out)
    try:
        return setup.is_running(exe)
    finally:
        setup.subprocess.run = real


def t_not_running_in_any_language():
    for language, out in NOT_RUNNING.items():
        assert running(out) is False, language
    try:
        NOT_RUNNING["German"].decode("cp1252")
    except UnicodeDecodeError:
        return
    raise AssertionError("the German text no longer shows the old bug")


def t_running_is_seen():
    for exe in (setup.GAME_EXE, setup.APP_EXE):
        row = f"\r\n{exe:<25} 1234 Console      1  512.345 K\r\n".encode("cp850")
        assert running(row, exe) is True, exe
        assert running(row.upper(), exe) is True, exe


def t_no_answer_is_not_running():
    assert running(None) is False
    assert running(b"") is False
    assert running(OSError("no tasklist")) is False
    assert running(subprocess.TimeoutExpired("tasklist", 15)) is False


def t_the_real_tasklist():
    assert setup.is_running(pathlib.Path(sys.executable).name) is True
    assert setup.is_running("tm-no-such-program.exe") is False


def t_a_failing_click_says_so():
    told = []
    s = setup.Setup.__new__(setup.Setup)
    s.root, s.q = None, queue.Queue()
    real = setup.messagebox.showerror
    setup.messagebox.showerror = lambda title, text, parent=None: told.append(text)
    try:
        try:
            None.lower()
        except AttributeError as e:
            s.crashed(type(e), e, e.__traceback__)
    finally:
        setup.messagebox.showerror = real
    assert len(told) == 1 and "AttributeError" in told[0] and "lower" in told[0], told
    assert "AttributeError" in s.q.get_nowait()[1]
    assert "report_callback_exception = self.crashed" in FILE.read_text(encoding="utf-8")


if __name__ == "__main__":
    bad = 0
    for name, fn in [(k, v) for k, v in list(globals().items()) if k.startswith("t_")]:
        try:
            fn()
            print("ok  ", name[2:].replace("_", " "))
        except Exception:
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
    print(f"\n{'all passed' if not bad else f'{bad} FAILED'}")
    sys.exit(bool(bad))
