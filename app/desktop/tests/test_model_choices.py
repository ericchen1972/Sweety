from threading import Event
import sys
import time

import pytest
from fastapi.testclient import TestClient

from sweety_app.api import create_app
from sweety_app.database import Database


@pytest.mark.parametrize('provider,host,expected', [
    ('openai', 'api.openai.com', {'gpt-4.1-mini', 'gpt-5.5'}),
    ('sweety', 'apihub.agnes-ai.com', {'agnes-2.5-pro', 'agnes-3.0-flash'}),
])
def test_model_list_is_provider_specific_and_only_returns_chat_candidates(provider, host, expected, monkeypatch):
    from sweety_app import model_choices as choices
    requests = []

    def get(url, **kwargs):
        requests.append(url)
        assert kwargs['headers']['Authorization'] == 'Bearer test-key'
        assert kwargs['timeout'] and kwargs['allow_redirects'] is False
        return Response(200, [
            'gpt-4.1-mini', 'gpt-4.1-mini', 'gpt-5.5', 'text-embedding-3-small', 'gpt-image-2',
            'gpt-4o-mini-tts', 'gpt-4o-transcribe', 'gpt-5.3-codex', 'gpt-realtime', 'gpt-5.5-pro',
            'agnes-video-2.5', 'agnes-2.5-pro', 'agnes-image-2.5-flash', 'agnes-3.0-flash',
            'agnes-sys1-1.0', 'gpt-4o\nprivate', None,
        ])

    monkeypatch.setattr(choices.requests, 'get', get)
    result = choices.list_models(provider, ' test-key ')
    assert result['status'] == 'live' and set(result['models']) == expected
    assert len(result['models']) == 2
    assert requests == [f'https://{host}/v1/models']


class Response:
    def __init__(self, code, names):
        self.status_code = code
        self.names = names

    def json(self):
        return {'data': [{'id': name} for name in self.names]}


def test_no_key_and_network_errors_offer_manual_fallback_and_do_not_store_keys(tmp_path, monkeypatch):
    from sweety_app import model_choices as choices

    def get(url, **kwargs):
        if 'bad' in kwargs['headers']['Authorization']:
            return Response(401, [])
        raise choices.requests.Timeout("private diagnostic")

    client = TestClient(create_app(Database(tmp_path/'test.sqlite')), base_url='http://127.0.0.1:8891')
    original = client.app.state.repository.get_settings()
    monkeypatch.setattr(choices.requests, 'get', get)
    for key, status in [('', 'suggested'), ('bad-secret', 'denied'), ('valid-secret', 'unavailable')]:
        response = client.post('/api/ai/models', json={'provider': 'sweety', 'apiKey': key})
        assert response.status_code == 200
        assert response.json()['status'] == status
        assert 'agnes-3.0-flash' in response.json()['models']
        assert 'secret' not in response.text and 'private' not in response.text
    bad = client.post('/api/ai/models', json={'provider':'https://example.com', 'apiKey':'secret'})
    assert bad.status_code == 400 and 'secret' not in bad.text
    assert client.app.state.repository.get_settings() == original


def test_native_results_ignore_late_replies_and_allow_refresh(monkeypatch):
    from sweety_app import model_choices as choices
    release = Event()
    calls = []

    def load(provider, key):
        calls.append((provider, key))
        if key == 'old':
            release.wait(2)
        return {'models': [provider + '-chat'], 'status': 'live'}

    monkeypatch.setattr(choices, 'list_models', load)
    picker = choices.ModelLookup()
    assert picker.update('openai', '')['status'] == 'suggested'
    assert picker.update('openai', 'old')['status'] == 'loading'
    assert not calls
    picker.update('openai', 'old', refresh=True)
    assert picker.update('sweety', 'new', refresh=True)['status'] == 'loading'
    release.set()
    until = time.monotonic() + 3
    while time.monotonic() < until:
        if picker.update('sweety', 'new')['status'] == 'live':
            break
        time.sleep(.02)
    assert picker.update('sweety', 'new')['models'] == ['sweety-chat']
    assert calls == [('openai','old'), ('sweety','new')]
    assert picker.update('sweety', 'changed')['status'] == 'loading'
    assert picker.update('sweety', '')['status'] == 'suggested'


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS Cocoa')
def test_mac_combo_preserves_entered_model_on_update(monkeypatch):
    from AppKit import NSApplication, NSComboBox
    from types import SimpleNamespace
    from sweety_app import model_choices as choices
    from sweety_app.macos_setup import StartupWindow
    NSApplication.sharedApplication()
    ui = StartupWindow.alloc().initWithLocale_('zh-TW')
    flow = SimpleNamespace(page='ai', busy='', error='', provider='openai', detected=False,
                           inputs={'openai': ('', 'custom')}, line_status={}, codex_status={}, can_advance=True)
    ui.render(flow)
    assert isinstance(ui.model_input, NSComboBox) and ui.model_input.isEditable()
    assert 'gpt-5.5' in ui.model_input.objectValues()
    monkeypatch.setattr(choices, 'list_models', lambda *_: {'status':'live','models':['gpt-4.1-mini']})
    ui.model_input.setStringValue_('manual')
    ui.key_input.setStringValue_('test')
    ui.reloadModels_(None)
    for _ in range(50):
        ui.render(flow)
        if list(ui.model_input.objectValues()) == ['gpt-4.1-mini']:
            break
        time.sleep(.01)
    assert list(ui.model_input.objectValues()) == ['gpt-4.1-mini']
    assert ui.model_input.stringValue() == 'manual'
    ui.close()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows Tk')
def test_windows_dropdown_updates_without_overwriting_a_custom_model(monkeypatch):
    from tkinter import Tk, ttk
    from types import SimpleNamespace
    from sweety_app import model_choices as choices
    from sweety_app.windows_setup import WindowsStartup
    root = Tk()
    root.withdraw()
    try:
        wizard = WindowsStartup(root, 'zh-TW')
        flow = SimpleNamespace(page='ai', busy='', error='', provider='sweety', detected=False,
                               api_choice='sweety', inputs={'sweety': ('', 'custom')},
                               line_status={}, codex_status={}, can_advance=True)
        wizard.render(flow)
        assert isinstance(wizard.model, ttk.Combobox)
        assert 'agnes-3.0-flash' in wizard.model['values']
        monkeypatch.setattr(choices, 'list_models', lambda *_: {'status':'live','models':['agnes-2.5-pro']})
        wizard.key.insert(0, 'test')
        wizard._sync_models(refresh=True)
        for _ in range(100):
            wizard.render(flow)
            if list(wizard.model['values']) == ['agnes-2.5-pro']:
                break
            time.sleep(.01)
        assert list(wizard.model['values']) == ['agnes-2.5-pro']
        assert wizard.model.get() == 'custom'
    finally:
        root.destroy()
