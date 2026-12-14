"""Frozen Windows checks. ChatGPT connectivity is opt-in. No LINE login or send."""
from __future__ import annotations

import json
from pathlib import Path
import socket
import tempfile
import traceback
import uuid


def check_chatgpt(client, base):
    """Exercise the dashboard's real status and test routes without using saved settings."""
    response = client.get(base + '/api/codex/status', params={'refresh': True}, timeout=25)
    response.raise_for_status()
    status = response.json()
    model = status.get('defaultModel')
    if not status.get('ready') or not model or model not in status.get('models', []):
        raise RuntimeError(status.get('status', 'codex_model_unavailable'))
    response = client.post(base + '/api/codex/test', json={'model': model}, timeout=45)
    result = response.json()
    if response.status_code != 200 or not result.get('ready') or result.get('status') != 'codex_verified':
        raise RuntimeError(result.get('code', 'codex_test_failed'))
    return {'model': model, 'modelCount': len(status['models']), 'verified': True}


def self_check(output, *, test_chatgpt=False):
    import keyring
    import requests
    from . import bootstrap
    from .config import LOG_ENABLED
    from .okline_session import SessionVault, node_path, sdk_factory
    from .windows import run_window, single_instance

    report = {'ok': False, 'logging': LOG_ENABLED, 'node': node_path()}
    destination = Path(output)
    try:
        with tempfile.TemporaryDirectory(prefix='sweety-portable-check-') as directory:
            bootstrap.DATA_DIR = Path(directory)
            bootstrap.DATABASE_PATH = Path(directory) / 'sweety.sqlite3'
            bootstrap.LOG_PATH = Path(directory) / 'logs' / 'sweety.log'
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                bootstrap.API_PORT = sock.getsockname()[1]
            report['dataIsolated'] = True
            name = 'Local\\Sweety.Check.' + uuid.uuid4().hex
            with single_instance(name) as first:
                with single_instance(name) as second:
                    assert first and not second
            report['singleInstance'] = True

            vault = SessionVault(Path(directory) / 'sessions', uuid.uuid4().hex)
            try:
                vault.save({'test': '中文 session round trip'})
                assert vault.load() == {'test': '中文 session round trip'}
                assert b'round trip' not in vault.path.read_bytes()
                report['keyringBackend'] = type(keyring.get_keyring()).__module__
            finally:
                vault.clear()
                try:
                    keyring.delete_password('Sweety.OkLine', vault.owner)
                except keyring.errors.PasswordDeleteError:
                    pass

            api = sdk_factory()
            try:
                signature = api.transport.signer.sign('offline-self-check', '/offline', '{}')
                assert signature
                report['signatureLength'] = len(signature)
            finally:
                api.close()

            def ready(services, root):
                base = f'http://127.0.0.1:{bootstrap.API_PORT}'
                assert requests.get(base + '/api/health', timeout=5).json() == {'ok': True}, 'health'
                page = requests.get(base + '/', timeout=5)
                assert page.status_code == 200 and '<html' in page.text.lower(), 'dashboard HTML'
                import re
                scripts = re.findall(r'src="([^"]+\.js)"', page.text)
                assert scripts, 'dashboard scripts'
                for script in scripts:
                    assert requests.get(base + '/' + script.lstrip('/'), timeout=5).status_code == 200, script
                from .catalog_personas import BASE_PERSONAS
                from io import BytesIO
                from PIL import Image
                for persona in BASE_PERSONAS:
                    image = requests.get(base + persona['image'], timeout=5)
                    image.raise_for_status()
                    assert image.headers['content-type'].startswith('image/'), persona['id']
                    with Image.open(BytesIO(image.content)) as decoded:
                        decoded.verify()
                report['personaImages'] = len(BASE_PERSONAS)
                assert requests.get(base + '/api/state', timeout=5).status_code == 200, 'dashboard state'
                foreign_host = {'Host': 'rebind.example'}
                assert requests.get(base + '/api/state', headers=foreign_host, timeout=5).status_code == 400
                assert requests.post(base + '/api/monitor/start', headers=foreign_host, timeout=5).status_code == 400
                report['foreignHostRejected'] = True
                assert requests.get(base + '/api/line/status', timeout=5).json()['status'] == 'disconnected'
                assert root.winfo_exists()
                report.update(gui=True, frontend=True, api=True)
                if test_chatgpt:
                    report['chatgpt'] = check_chatgpt(requests, base)
                report['services'] = services

            run_window(factory=lambda: bootstrap.start_services(external=False),
                       on_ready=ready, open_browser=False)
            services = report.pop('services')
            assert not services.runtime.is_running
            report['shutdown'] = True
            report['logCreated'] = bootstrap.LOG_PATH.exists()
            assert report['logCreated'] == LOG_ENABLED
            report['ok'] = True
    except Exception as exc:
        report.pop('services', None)
        report['error'] = f'{type(exc).__name__}: {exc}'
        report['traceback'] = traceback.format_exc()
        raise
    finally:
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
