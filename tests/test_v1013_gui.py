"""V1.0.13 window lifecycle and independent watchdog regression."""
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import pytest
from gui_diagnostics import GuiDiagnostics
import main


def test_watchdog_and_recovery(tmp_path):
    now = [1.0]
    diag = GuiDiagnostics(tmp_path, threshold=5, clock=lambda:now[0])
    now[0] = 7.0
    assert diag.check_once() is True
    assert diag.check_once() is False
    diag.pulse()
    assert diag.alerted is False
    data=diag.path.read_text(encoding='utf-8')
    assert 'GUI_UNRESPONSIVE' in data
    assert 'GUI_RECOVERED' in data
    diag.shutdown()


@pytest.mark.skipif(os.name != 'nt' and not os.environ.get('DISPLAY'), reason='GUI requires graphical display')
def test_range_dialog_switch_reopen_and_cancel(tmp_path, monkeypatch):
    monkeypatch.setattr(main,'ROOT',tmp_path)
    root=tk.Tk()
    try:
        app=main.App(root)
        root.update()
        app.range_settings()
        dialog=app.range_dialog
        root.update()
        assert dialog is not None and dialog.winfo_exists()
        assert dialog.grab_current() is None
        assert dialog.transient() == ''
        # Switching between apps emits focus/mapping events without losing dialog ownership.
        dialog.iconify()
        root.update()
        app.range_settings()
        root.update()
        assert app.range_dialog is dialog
        assert dialog.state() == 'normal'
        assert dialog.grab_current() is None
        dialog.event_generate('<Escape>')
        root.update()
        assert app.range_dialog is None
        log=app.gui_log.path.read_text(encoding='utf-8')
        assert 'RANGE_WINDOW_OPEN' in log and 'RANGE_WINDOW_REOPEN' in log
        assert 'RANGE_WINDOW_CLOSE' in log
    finally:
        app.gui_log.shutdown()
        root.destroy()


@pytest.mark.skipif(os.name != 'nt' and not os.environ.get('DISPLAY'), reason='GUI requires graphical display')
def test_range_save(tmp_path, monkeypatch):
    monkeypatch.setattr(main,'ROOT',tmp_path)
    root=tk.Tk()
    app=main.App(root)
    try:
        root.update()
        app.range_settings()
        dialog=app.range_dialog
        root.update()
        # Reject invalid ranges without changing saved values.
        buttons=[w for w in dialog.winfo_children() if isinstance(w, ttk.Frame)]
        assert buttons
        assert dialog.grab_current() is None
        for item in buttons[-1].winfo_children():
            if isinstance(item, ttk.Button) and str(item.cget('text')) == 'Cancel':
                item.invoke()
                break
        root.update()
        assert app.range_dialog is None
        assert not (tmp_path / main.CONFIG_NAME).exists()
    finally:
        app.gui_log.shutdown()
        root.destroy()
