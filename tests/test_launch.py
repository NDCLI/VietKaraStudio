import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launch


@pytest.mark.parametrize("renderer,allowed", [("edgechromium", True), ("mshtml", False)])
def test_desktop_rejects_silent_legacy_fallback(monkeypatch, renderer, allowed):
    webview = ModuleType("webview")
    guilib = ModuleType("webview.guilib")
    requests = []
    def initialize(gui):
        requests.append(gui)
        return SimpleNamespace(renderer=renderer)
    guilib.initialize = initialize
    monkeypatch.setitem(sys.modules, "webview", webview)
    monkeypatch.setitem(sys.modules, "webview.guilib", guilib)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(launch, "windows_app_identity", lambda: None)
    if allowed:
        assert launch.desktop_webview() is webview
    else:
        with pytest.raises(RuntimeError, match="WebView2 Runtime"):
            launch.desktop_webview()
    assert requests == ["edgechromium"]


def test_headless_server_does_not_require_a_desktop_runtime(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["launch.py", "--no-open"])
    monkeypatch.delenv("VIETKARA_PRODUCTION", raising=False)
    def fail():
        raise AssertionError("headless mode must not load a GUI")
    monkeypatch.setattr(launch, "desktop_webview", fail)
    calls = []
    monkeypatch.setattr(launch, "make_server", lambda *a, **k: SimpleNamespace(
        server_port=1234, serve_forever=lambda: calls.append("run")))
    launch.main()
    assert calls == ["run"]


def test_editable_context_menu_enabled_before_initial_navigation(monkeypatch):
    platforms = ModuleType("webview.platforms")
    edgechromium = ModuleType("webview.platforms.edgechromium")
    events = []

    class EventHook:
        def __init__(self):
            self.handlers = []

        def __iadd__(self, fn):
            self.handlers.append(fn)
            return self

    class FakeEdgeChrome:
        def load_url(self, url):
            events.append(("load_url", url, self.webview.CoreWebView2.Settings.AreDefaultContextMenusEnabled))

    edgechromium.EdgeChrome = FakeEdgeChrome
    platforms.edgechromium = edgechromium
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)
    monkeypatch.setitem(sys.modules, "webview.platforms.edgechromium", edgechromium)

    window = object()
    launch.enable_editable_context_menu(window)

    browser = FakeEdgeChrome()
    browser.pywebview_window = window
    browser.webview = SimpleNamespace(
        CoreWebView2=SimpleNamespace(
            Settings=SimpleNamespace(AreDefaultContextMenusEnabled=False),
            ContextMenuRequested=EventHook(),
        )
    )
    browser.load_url("http://127.0.0.1:5000")

    assert events == [("load_url", "http://127.0.0.1:5000", True)]
    handlers = browser.webview.CoreWebView2.ContextMenuRequested.handlers
    assert len(handlers) == 1

    editable_args = SimpleNamespace(ContextMenuTarget=SimpleNamespace(IsEditable=True), Handled=False)
    handlers[0](None, editable_args)
    assert editable_args.Handled is False

    non_editable_args = SimpleNamespace(ContextMenuTarget=SimpleNamespace(IsEditable=False), Handled=False)
    handlers[0](None, non_editable_args)
    assert non_editable_args.Handled is True

