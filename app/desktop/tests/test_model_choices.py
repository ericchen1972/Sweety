from threading import Event
import sys
import time

import pytest
from fastapi.testclient import TestClient

from sweety_app.api import create_app
from sweety_app.database import Database


def sample():
    return {'version': 1, 'providers': {
        'openai': {'models': ['gpt-6.3-astra', 'gpt-6.2-sol', 'gpt-5.5']},
        'agnes': {'models': ['agnes-3.0-flash', 'agnes-2.5-pro']},
    }}


def test_catalog_uses_public_website_without_credentials(monkeypatch, tmp_path):
    import json
    from types import SimpleNamespace
    from sweety_app import model_choices as choices
    requests = []
    monkeypatch.setattr(choices, 'CACHE_FILE', tmp_path/'catalog.json')

    def get(url, **kwargs):
        requests.append(url)
        assert not kwargs.get('auth') and 'Authorization' not in kwargs.get('headers', {})
        assert not kwargs.get('params') and not kwargs.get('data') and not kwargs.get('json')
        assert kwargs['timeout'] and kwargs['allow_redirects'] is False
        return SimpleNamespace(status_code=200, content=json.dumps(sample()).encode())

    monkeypatch.setattr(choices.requests, 'get', get)
    client = TestClient(create_app(Database(tmp_path/'api.db')), base_url='http://127.0.0.1:8891')
    original = client.app.state.repository.get_settings()
    for name, remote in [('openai','openai'),('sweety','agnes')]:
        result = client.get('/api/ai/models', params={'provider':name}).json()
        assert result == {'status':'live','models':sample()['providers'][remote]['models']}
    assert requests == ['https://sweety.tw/sweety-models.json'] * 2
    assert client.post('/api/ai/models',json={'provider':'openai','apiKey':'secret'}).status_code == 405
    assert client.get('/api/ai/models?provider=unknown').status_code == 400
    assert client.app.state.repository.get_settings() == original
    assert 'secret' not in choices.CACHE_FILE.read_text()


def test_offline_fallback_and_malformed_update_preserve_last_good_cache(tmp_path, monkeypatch):
    from sweety_app import model_choices as choices
    import json
    from types import SimpleNamespace
    monkeypatch.setattr(choices,'CACHE_FILE',tmp_path/'cache'/'models.json')
    def offline(*a, **kwargs):
        raise choices.requests.Timeout('connection error')
    monkeypatch.setattr(choices.requests,'get',offline)
    offline_result=choices.list_models('openai')
    assert offline_result['status']=='suggested'
    assert len(offline_result['models']) > 3 and offline_result['models'][0]=='gpt-6.3-astra'
    current = sample()
    monkeypatch.setattr(choices.requests,'get',lambda *a,**kw:
                        SimpleNamespace(status_code=200,content=json.dumps(current).encode()))
    assert choices.list_models('sweety')['status']=='live'
    cached=choices.CACHE_FILE.read_bytes()
    current['providers']['openai']['models'] = ['https://invalid.example']
    assert choices.list_models('openai') == {'status':'cached','models':sample()['providers']['openai']['models']}
    assert choices.CACHE_FILE.read_bytes() == cached
    monkeypatch.setattr(choices.requests,'get',offline)
    assert choices.list_models('sweety')['status']=='cached'


def test_lookup_never_needs_a_key_and_ignores_stale_replies(monkeypatch):
    from sweety_app import model_choices as choices
    release = Event()
    calls = []
    def load(provider):
        calls.append(provider)
        if provider == 'openai':
            release.wait(2)
        return {'models': [provider + '-chat'], 'status': 'live'}
    monkeypatch.setattr(choices, 'list_models', load)
    picker = choices.ModelLookup()
    assert picker.update('openai')['status'] == 'loading'
    assert picker.update('sweety')['status'] == 'loading'
    release.set()
    until = time.monotonic() + 3
    while time.monotonic() < until:
        if picker.update('sweety')['status'] == 'live':
            break
        time.sleep(.02)
    assert picker.update('sweety')['models'] == ['sweety-chat']
    assert calls == ['openai','sweety']
    assert picker.update('sweety', refresh=True)['status'] == 'loading'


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
    monkeypatch.setattr(choices, 'list_models', lambda *_: {'status':'live','models':['gpt-4.1-mini']})
    ui.render(flow)
    assert isinstance(ui.model_input, NSComboBox) and ui.model_input.isEditable()
    assert 'gpt-6.3-astra' in ui.model_input.objectValues()
    ui.model_input.setStringValue_('manual')
    assert not ui.key_input.stringValue()
    for _ in range(50):
        ui.render(flow)
        if list(ui.model_input.objectValues()) == ['gpt-4.1-mini']:
            break
        time.sleep(.01)
    assert list(ui.model_input.objectValues()) == ['gpt-4.1-mini']
    assert ui.model_input.stringValue() == 'manual'
    assert ui.reload_button.isEnabled()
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
        monkeypatch.setattr(choices, 'list_models', lambda *_: {'status':'live','models':['agnes-2.5-pro']})
        wizard.render(flow)
        assert isinstance(wizard.model, ttk.Combobox)
        assert 'agnes-3.0-flash' in wizard.model['values']
        assert wizard.key.get() == ''
        for _ in range(100):
            wizard.render(flow)
            if list(wizard.model['values']) == ['agnes-2.5-pro']:
                break
            time.sleep(.01)
        assert list(wizard.model['values']) == ['agnes-2.5-pro']
        assert wizard.model.get() == 'custom'
        assert wizard.reload_button.instate(['!disabled'])
    finally:
        root.destroy()
