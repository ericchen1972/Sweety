"""Desktop startup only uses synthetic inputs. No live accounts required."""
from types import SimpleNamespace
from threading import Event
import sys
import time

import pytest
from fastapi.testclient import TestClient

from sweety_app.ai import AiClient, AiError, OPENAI_BASE_URL, AGNES_BASE_URL
from sweety_app.api import create_app
from sweety_app.codex import CodexError
from sweety_app.database import Database
from sweety_app.okline_store import LineStore
from sweety_app.okline_service import LineService
from sweety_app.repositories import Repository


@pytest.fixture
def setup(tmp_path):
    from sweety_app.startup import StartupFlow
    db = Database(tmp_path / 'setup.db')
    db.migrate()
    repo = Repository(db)
    line = LineService(repo, LineStore(repo))
    codex = SimpleNamespace(
        executable=lambda: '/codex',
        status=lambda **kw: {'ready': True, 'models': ['other', 'recommended'], 'defaultModel': 'recommended'},
        test=lambda model='': {'ready': True},
    )
    ai = AiClient(codex_service=codex, client_factory=lambda **kw: pytest.fail('unexpected API call'))
    return StartupFlow(repo, line, ai)


def connect(line):
    line.store.activate('test-user')
    line.state = {'status': 'connected', 'name': 'Sweety test'}


def settle(flow):
    until = time.monotonic() + 3
    while time.monotonic() < until:
        flow.poll()
        if not flow.busy:
            return flow.page
        time.sleep(.01)
    pytest.fail('Startup did not finish')


def test_first_open_requires_line_and_live_ai_response(setup):
    flow = setup
    calls = []
    flow.ai.codex.test = lambda model='': calls.append(model) or {'ready': True}
    flow.start()
    assert settle(flow) == 'line'
    for state in ['disconnected', 'connecting', 'qr', 'pin', 'expired', 'error']:
        flow.line.state = {'status': state}
        flow.poll()
        assert not flow.can_advance
        flow.advance()
        assert flow.page == 'line'
    connect(flow.line)
    flow.poll()
    assert flow.can_advance
    flow.advance()
    assert settle(flow) == 'ai'
    assert flow.provider == 'codex'
    assert calls == []
    flow.advance()
    assert settle(flow) == 'ready'
    assert calls == ['recommended']
    assert flow.repo.get_settings()['codex_model'] == 'recommended'
    assert flow.repo.get_settings()['ai_provider'] == 'codex'


def test_splash_waits_for_restore_and_rechecks_saved_selection(setup):
    flow = setup
    flow.repo.update_settings({'ai_provider': 'codex'})
    release = Event()
    def restore():
        release.wait(2)
        connect(flow.line)
    flow.line.restore = restore
    calls = []
    flow.ai.codex.test = lambda model='': calls.append('live') or {'ready': True}
    flow.start()
    flow.poll()
    assert flow.page == 'splash' and not calls
    release.set()
    assert settle(flow) == 'ready'
    assert calls == ['live']


def test_failure_reopens_ai_and_retry_cannot_skip_test(setup):
    flow = setup
    flow.repo.update_settings({'ai_provider': 'codex'})
    flow.line.restore = lambda: connect(flow.line)
    def fail(model=''):
        raise CodexError('codex_rate_limited')
    flow.ai.codex.test = fail
    flow.start()
    assert settle(flow) == 'ai'
    assert flow.error == 'codex_rate_limited'
    flow.ai.codex.test = lambda model='': {'ready': False}
    flow.advance()
    assert settle(flow) == 'ai'
    flow.ai.codex.test = lambda model='': {'ready': True}
    flow.advance()
    assert settle(flow) == 'ready'


def test_missing_codex_falls_back_and_only_saves_verified_api(setup):
    flow = setup
    flow.ai.codex.executable = lambda: None
    flow.repo.update_settings({'user_names': 'Alex', 'openai_api_key': 'old'})
    before = flow.repo.get_settings()
    flow.start()
    assert settle(flow) == 'line'
    connect(flow.line)
    flow.poll()
    flow.advance()
    assert settle(flow) == 'ai'
    assert flow.provider == 'openai'
    calls = []
    def fake_check(settings):
        calls.append(settings.copy())
        if settings['openai_api_key'] != 'valid':
            raise RuntimeError('sensitive error')
    flow.ai.test_connection = fake_check
    flow.advance('invalid', 'chosen-model')
    assert settle(flow) == 'ai'
    assert 'sensitive' not in flow.error and flow.error
    assert flow.repo.get_settings() == before
    flow.advance(' valid ', 'chosen-model')
    assert settle(flow) == 'ready'
    saved = flow.repo.get_settings()
    assert saved == dict(before, ai_provider='openai', openai_api_key='valid', openai_model='chosen-model')
    assert len(calls) == 2


def test_saved_api_is_tested_even_when_chatgpt_is_installed(setup):
    flow = setup
    flow.repo.update_settings({'ai_provider': 'sweety', 'agnes_api_key': 'stored'})
    flow.line.restore = lambda: connect(flow.line)
    calls = []
    flow.ai.test_connection = lambda values: calls.append(values['agnes_api_key'])
    flow.start()
    assert settle(flow) == 'ready'
    assert calls == ['stored']


def test_no_double_submit_or_advancing_after_line_lost(setup):
    flow = setup
    flow.start()
    assert settle(flow) == 'line'
    connect(flow.line)
    flow.poll()
    flow.advance()
    assert settle(flow) == 'ai'
    release = Event()
    calls = []
    def delayed(model=''):
        calls.append(1)
        release.wait(2)
        return {'ready': True}
    flow.ai.codex.test = delayed
    flow.advance()
    flow.advance()
    flow.line.disconnect(clear=False)
    release.set()
    assert settle(flow) == 'line'
    assert calls == [1]
    assert flow.repo.get_settings()['ai_provider'] != 'codex'


def test_dashboard_and_monitor_locked_until_ready(setup):
    flow = setup
    app = create_app(flow.repo.database, startup=flow)
    client = TestClient(app, base_url='http://127.0.0.1:8891')
    assert client.get('/api/health').status_code == 200
    assert client.get('/api/state').status_code == 409
    assert client.post('/api/monitor/start').status_code == 409
    flow.line.restore = lambda: connect(flow.line)
    flow.repo.update_settings({'ai_provider': 'codex'})
    flow.start()
    assert settle(flow) == 'ready'
    assert client.get('/api/state').status_code == 200


@pytest.mark.parametrize('provider,prefix,endpoint', [('openai','openai',OPENAI_BASE_URL),
                                                      ('sweety','agnes',AGNES_BASE_URL)])
def test_api_connection_checks_actual_provider_model_and_response(provider, prefix, endpoint):
    seen = []
    def factory(**options):
        assert options['api_key'] == 'sample-key' and options['base_url'] == endpoint
        assert options['max_retries'] == 0 and options['timeout'] <= 30
        def parse(**params):
            seen.append(params['messages'])
            assert params['model'] == 'example'
            parsed = params['response_format'](ok=len(seen) > 1)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed))])
        return SimpleNamespace(beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse))))
    ai = AiClient(client_factory=factory)
    values = {'ai_provider':provider, prefix+'_api_key':'sample-key', prefix+'_model':'example',
              'user_names':'private contact'}
    with pytest.raises(AiError):
        ai.test_connection(values)
    ai.test_connection(values)
    assert len(seen) == 2 and 'private contact' not in str(seen)


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS Cocoa')
def test_mac_setup_only_enables_next_after_login(setup):
    from AppKit import NSApplication
    from sweety_app.macos_setup import StartupWindow
    NSApplication.sharedApplication()
    ui = StartupWindow.alloc().initWithLocale_('zh-TW')
    flow = setup
    ui.render(flow)
    assert ui.window and flow.page == 'splash'
    flow.start()
    assert settle(flow) == 'line'
    ui.render(flow)
    assert not ui.next_button.isEnabled()
    connect(flow.line)
    flow.poll()
    ui.render(flow)
    assert ui.next_button.isEnabled()
    ui.nextStep_(None)
    assert settle(flow) == 'ai'
    ui.render(flow)
    assert ui.next_button.isEnabled()
    ui.close()


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS Cocoa')
def test_native_provider_switch_preserves_drafts(setup, monkeypatch):
    monkeypatch.setattr('sweety_app.model_choices.list_models', lambda *_: {'models': [], 'status': 'live'})
    from AppKit import NSApplication, NSSecureTextField
    from sweety_app.macos_setup import StartupWindow
    NSApplication.sharedApplication()
    ui = StartupWindow.alloc().initWithLocale_('zh-TW')
    setup.start()
    assert settle(setup) == 'line'
    connect(setup.line)
    setup.poll()
    setup.advance()
    assert settle(setup) == 'ai'
    ui.render(setup)
    ui.choose_(SimpleNamespace(selectedSegment=lambda: 1))
    assert isinstance(ui.key_input, NSSecureTextField)
    ui.key_input.setStringValue_('first')
    ui.provider_(SimpleNamespace(indexOfSelectedItem=lambda: 1))
    assert not ui.key_input.stringValue()
    ui.key_input.setStringValue_('second')
    ui.choose_(SimpleNamespace(selectedSegment=lambda: 0))
    assert settle(setup) == 'ai'
    ui.render(setup)
    ui.choose_(SimpleNamespace(selectedSegment=lambda: 1))
    assert ui.key_input.stringValue() == 'second'
    ui.provider_(SimpleNamespace(indexOfSelectedItem=lambda: 0))
    assert ui.key_input.stringValue() == 'first'
    ui.close()


def test_pending_setup_resumes_at_ai_without_charging_previous_key(setup):
    setup.repo.update_settings({'ai_provider': 'openai', 'openai_api_key': 'old'})
    setup.repo.set_setup_pending(True)
    setup.line.restore = lambda: connect(setup.line)
    setup.start()
    assert settle(setup) == 'ai'
    assert setup.provider == 'codex'
    setup.advance()
    assert settle(setup) == 'ready'
    assert not setup.repo.setup_pending()


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS Cocoa')
def test_mac_delegate_builds_panel_only_after_verified(setup, monkeypatch):
    from AppKit import NSApplication
    from sweety_app import __main__ as app
    NSApplication.sharedApplication()
    opened = []
    class Panel:
        @classmethod
        def alloc(cls):
            return cls()
        def initWithBridge_locale_(self, bridge, locale):
            self.bridge = bridge
            return self
        def build(self):
            opened.append('built')
        def show(self):
            opened.append('shown')
    monkeypatch.setattr(app, 'PanelWindowController', Panel)
    services = SimpleNamespace(repository=setup.repo, monitor=object(), startup=setup, update_state=object())
    setup.start()
    assert settle(setup) == 'line'
    delegate = app.SweetyAppDelegate.alloc().initWithLocale_('zh-TW')
    delegate.services = services
    delegate.poll_(None)
    assert not opened
    connect(setup.line)
    setup.poll()
    setup.advance()
    assert settle(setup) == 'ai'
    delegate.poll_(None)
    assert not opened
    setup.advance()
    assert settle(setup) == 'ready'
    delegate.poll_(None)
    assert opened == ['built', 'shown']
    assert delegate.panel.bridge.update_state is services.update_state


def test_windows_can_find_chatgpt_runtime_without_shell_path(tmp_path, monkeypatch):
    from sweety_app import codex
    path = tmp_path / 'OpenAI/Codex/bin/1.2.3/codex.exe'
    path.parent.mkdir(parents=True)
    path.touch(mode=0o755)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(codex.sys, 'platform', 'win32')
    monkeypatch.setattr(codex, '_windows_package_roots', lambda family: [])
    assert codex.discover_codex(which=lambda _: None) == str(path)


def test_windows_setup_precedes_panel_and_browser(setup, monkeypatch):
    from sweety_app import windows
    import tkinter
    calls = []
    callbacks = []
    class Root:
        def after(self, _ms, callback):
            callbacks.append(callback)
        def protocol(self, _name, callback):
            self.close = callback
        def mainloop(self):
            deadline = time.monotonic() + 3
            while callbacks and time.monotonic() < deadline:
                callbacks.pop(0)()
                time.sleep(.01)
        def destroy(self):
            calls.append('done')

    class Wizard:
        def __init__(self, root, locale):
            calls.append('splash')
        def render(self, flow):
            if flow.busy:
                return
            calls.append(flow.page)
            if flow.page == 'line':
                connect(flow.line)
                flow.poll()
                flow.advance()
            elif flow.page == 'ai':
                flow.advance()
        def close(self):
            calls.append('dismiss')

    class Panel:
        def __init__(self, root, **kw):
            calls.append('panel')
            self.locale = 'en'
        def set_locale(self, locale): pass
        def set_ready(self, ready): pass
        def refresh(self, snapshot): pass
        def set_status(self, status): pass

    monkeypatch.setattr(tkinter, 'Tk', Root)
    monkeypatch.setattr(windows, 'WindowsStartup', Wizard)
    monkeypatch.setattr(windows, 'WindowsPanel', Panel)
    monkeypatch.setattr(windows.webbrowser, 'open', lambda _: calls.append('browser'))
    setup.start()
    services = SimpleNamespace(startup=setup, locale='en', monitor=SimpleNamespace(snapshot=dict),
                               stop=lambda: calls.append('shutdown'))
    windows.run_window(factory=lambda: services, on_ready=lambda *_: calls.append('ready'))
    assert calls == ['splash','line','ai','dismiss','panel','browser','ready','shutdown','done']


def test_connectivity_probe_uses_a_shorter_deadline_than_conversation(monkeypatch):
    from sweety_app.codex import CodexService
    service = CodexService(timeout=90)
    requests = []
    monkeypatch.setattr(service, 'decide', lambda **kw: requests.append(kw) or {'ok': True})
    assert service.test()['ready']
    assert 0 < requests[0]['timeout'] <= 30
    assert service.timeout == 90


def test_login_failure_to_save_pending_does_not_start_line_or_crash(setup, monkeypatch):
    setup.start()
    assert settle(setup) == 'line'
    def fail(_pending):
        raise OSError('disk full')
    monkeypatch.setattr(setup.repo, 'set_setup_pending', fail)
    monkeypatch.setattr(setup.line, 'login', lambda: pytest.fail('must persist pending first'))
    setup.login()
    assert settle(setup) == 'line'
    assert setup.error == 'save_failed'


def test_api_probe_validates_the_wire_response_without_sending_private_data():
    import json
    import httpx
    from openai import OpenAI

    responses = iter(['{"ok":false}', '{"ok":true}'])
    def respond(request):
        assert request.url.path == '/v1/chat/completions'
        payload = json.loads(request.content)
        assert payload['model'] == 'test-model'
        assert payload['response_format']['type'] == 'json_schema'
        assert 'do not send' not in str(payload)
        return httpx.Response(200, json={
            'id':'probe', 'object':'chat.completion', 'created':1, 'model':'test-model',
            'choices':[{'finish_reason':'stop','index':0,
                        'message':{'role':'assistant','content':next(responses)}}],
        })
    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        ai = AiClient(client_factory=lambda **kw: OpenAI(http_client=http, **kw))
        settings = {'ai_provider':'openai', 'openai_api_key':'test', 'openai_model':'test-model',
                    'user_names':'do not send'}
        with pytest.raises(AiError):
            ai.test_connection(settings)
        ai.test_connection(settings)


@pytest.mark.parametrize('key,old,chosen', [('', 'gpt-5.5', 'gpt-6.3-astra'),
    ('saved', 'gpt-5.5', 'gpt-5.5'), ('', 'manual-model', 'manual-model')])
def test_unconfigured_old_default_only_changes_in_setup_draft(setup, key, old, chosen):
    setup.repo.update_settings({'openai_model':old,'openai_api_key':key})
    setup.ai.codex.executable = lambda: None
    setup.start()
    assert settle(setup) == 'line'
    connect(setup.line)
    setup.poll()
    setup.advance()
    assert settle(setup) == 'ai'
    assert setup.inputs['openai'] == (key,chosen)
    assert setup.repo.get_settings()['openai_model'] == old


def test_chatgpt_selection_is_tested_before_saving_and_restored_on_splash(setup):
    flow = setup
    flow.repo.set_setup_pending(True)
    flow.line.restore = lambda: connect(flow.line)
    calls = []
    flow.ai.codex.test = lambda model: calls.append(model) or {'ready': len(calls) > 1}
    flow.start()
    assert settle(flow) == 'ai'
    assert flow.codex_model == 'recommended' and not calls
    flow.choose_codex_model('other')
    flow.select('openai')
    flow.select('codex')
    assert settle(flow) == 'ai' and flow.codex_model == 'other'
    flow.advance()
    assert settle(flow) == 'ai' and flow.error
    assert calls == ['other'] and flow.codex_model == 'other'
    assert flow.repo.get_settings()['codex_model'] == '' and flow.repo.setup_pending()
    flow.advance()
    assert settle(flow) == 'ready'
    assert flow.repo.get_settings()['codex_model'] == 'other'
    again = type(flow)(flow.repo, flow.line, flow.ai)
    again.start()
    assert settle(again) == 'ready'
    assert calls == ['other'] * 3


@pytest.mark.parametrize('status', [
    {'ready': False, 'status': 'codex_login_required'},
    {'ready': True, 'models': []},
])
def test_no_next_without_signed_in_local_models(setup, status):
    setup.ai.codex.status = lambda **kw: status
    setup.repo.set_setup_pending(True)
    setup.line.restore = lambda: connect(setup.line)
    setup.start()
    assert settle(setup) == 'ai'
    assert not setup.can_advance
    setup.advance()
    assert not setup.busy and setup.repo.setup_pending()


def test_native_chatgpt_picker_passes_selected_id_to_next(setup):
    flow = setup
    flow.repo.set_setup_pending(True)
    flow.line.restore = lambda: connect(flow.line)
    tested = []
    flow.ai.codex.test = lambda model: tested.append(model) or {'ready': True}
    flow.start()
    assert settle(flow) == 'ai'
    if sys.platform == 'darwin':
        from AppKit import NSApplication
        from sweety_app.macos_setup import StartupWindow
        NSApplication.sharedApplication()
        ui = StartupWindow.alloc().initWithLocale_('zh-TW')
        ui.render(flow)
        assert ui.codex_picker.indexOfSelectedItem() == 1
        assert '預設' in ui.codex_picker.titleOfSelectedItem()
        ui.codex_picker.selectItemAtIndex_(0)
        ui.nextStep_(None)
        ui.close()
    elif sys.platform == 'win32':
        import tkinter
        from sweety_app.windows_setup import WindowsStartup
        root = tkinter.Tk()
        root.withdraw()
        try:
            ui = WindowsStartup(root, 'zh-TW')
            ui.render(flow)
            assert ui.codex_picker.current() == 1 and '預設' in ui.codex_picker.get()
            ui.codex_picker.current(0)
            ui._next()
        finally:
            root.destroy()
    else:
        pytest.skip('native UI')
    assert settle(flow) == 'ready'
    assert tested == ['other']


def test_retired_saved_chatgpt_model_requires_new_confirmation(setup):
    flow = setup
    flow.repo.update_settings({'ai_provider': 'codex', 'codex_model': 'retired'})
    flow.line.restore = lambda: connect(flow.line)
    calls = []
    def check(model):
        calls.append(model)
        if model == 'retired':
            raise CodexError('codex_model_unavailable')
        return {'ready': True}
    flow.ai.codex.test = check
    flow.start()
    assert settle(flow) == 'ai'
    assert calls == ['retired'] and flow.error == 'codex_model_changed'
    assert flow.codex_model == 'recommended'
    assert flow.repo.get_settings()['codex_model'] == 'retired'
    flow.advance()
    assert settle(flow) == 'ready'
    assert calls == ['retired', 'recommended']
    assert flow.repo.get_settings()['codex_model'] == 'recommended'
