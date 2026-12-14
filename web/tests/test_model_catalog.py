"""Offline tests for the scheduled sweety.tw catalog publisher."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'app' / 'tools'))


def rows(*ids):
    return [{'id': name, 'owned_by': 'system', 'created': 0} for name in ids]


def test_public_names_only_and_numeric_order():
    from publish_model_catalog import public_models
    data = rows('gpt-5.5','gpt-6.3-astra','gpt-6.10-sol','gpt-6.3-astra','gpt-6-luna',
                'gpt-4.1-mini', 'gpt-5.5-2026-04-23','ft:gpt-5.5:customer:abc',
                'gpt-5.5-pro','gpt-4o-mini-tts','gpt-5.3-codex','gpt-4o-transcribe',
                'gpt-6.3-astra-healthcare','gpt-image-2','gpt-4.1:customer','gpt-4\nsecret',
                'gpt-4.1-private-model','agnes-3.0-flash', None)
    data.extend([dict(id='gpt-4o',shutdown_date='2001-04-01'), {}, None])
    assert public_models('openai', data) == [
        'gpt-6.10-sol','gpt-6.3-astra','gpt-6-luna','gpt-5.5','gpt-4.1-mini','gpt-5.5-2026-04-23']
    data = rows('agnes-image-2.5-flash','agnes-3.0-pro','agnes-3.0-flash','agnes-video-2.5',
                'agnes-2.5-pro-beta','agnes-sys1-1.0','agnes-3.0-private')
    data.append(dict(id='agnes-9.0-flash',supported_endpoint_types=['systemone']))
    assert public_models('agnes', data) == ['agnes-3.0-flash','agnes-3.0-pro','agnes-2.5-pro-beta']


def test_publish_retains_last_success_per_provider_and_does_not_leak(tmp_path, capsys):
    from publish_model_catalog import publish
    path = tmp_path/'catalog.json'
    keys = {'openai':'private-a', 'agnes':'private-b'}
    def fetch(provider,key):
        assert key == keys[provider]
        return rows('gpt-5.5', 'agnes-3.0-flash')
    assert publish(path, keys, fetch) == 0
    first = json.loads(path.read_text())
    assert first['version'] == 1
    assert set(first['providers']) == {'openai', 'agnes'}
    def partial(provider,key):
        if provider == 'agnes':
            raise ValueError(key)
        return rows('gpt-6.3-astra')
    assert publish(path, keys, partial) == 1
    new = json.loads(path.read_text())
    assert new['providers']['agnes'] == first['providers']['agnes']
    assert new['providers']['openai']['models'] == ['gpt-6.3-astra']
    assert publish(path, keys, lambda *_: []) == 1
    assert json.loads(path.read_text()) == new
    output = capsys.readouterr()
    for token in ('private-a','private-b','owned_by','system'):
        assert token not in path.read_text()+output.out+output.err
    assert not list(tmp_path.glob('*.tmp'))


def test_first_run_does_not_publish_half_a_catalog(tmp_path):
    from publish_model_catalog import publish
    path = tmp_path/'models.json'
    assert publish(path, {'openai':'a','agnes':'b'}, lambda *_: rows('gpt-6.3-astra')) == 1
    assert not path.exists()
