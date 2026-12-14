"""Keyless discovery of the public Sweety model list for both desktop hosts."""
from __future__ import annotations

import json
import os
import queue
import re
import tempfile
import threading

import requests

from .config import CACHE_DIR, DEFAULT_OPENAI_MODEL

CATALOG_URL = 'https://sweety.tw/sweety-models.json'
CACHE_FILE = CACHE_DIR / 'sweety-models.json'
PROVIDERS = {'sweety': 'agnes', 'openai': 'openai'}
SUGGESTIONS = {
    'openai': [DEFAULT_OPENAI_MODEL, 'gpt-6.2-astra', 'gpt-6.2-sol', 'gpt-6.1-terra',
               'gpt-6-luna', 'gpt-5.5', 'gpt-5.4-mini', 'gpt-4.1-mini'],
    'sweety': ['agnes-3.0-flash', 'agnes-3.0-pro', 'agnes-2.5-flash', 'agnes-2.5-pro',
               'agnes-2.5-pro-alpha', 'agnes-2.5-pro-beta', 'agnes-2.5-pro-theta'],
}


def _parse(raw):
    if len(raw) > 128 * 1024:
        raise ValueError('oversize model catalog')
    data = json.loads(raw)
    if data['version'] != 1:
        raise ValueError('unknown model catalog')
    result = {}
    for provider, public_name in PROVIDERS.items():
        models = data['providers'][public_name]['models']
        prefix = r'agnes-\d' if provider == 'sweety' else r'(?:gpt-\d|o\d)'
        if not isinstance(models, list) or not 1 <= len(models) <= 512 or not all(
            isinstance(name, str) and re.fullmatch(prefix + r'[a-z0-9.-]{0,95}', name)
            for name in models
        ):
            raise ValueError('invalid model list')
        result[provider] = list(dict.fromkeys(models))
    return result


def _cache(raw):
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=CACHE_FILE.parent, prefix='models-')
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(raw)
        os.replace(name, CACHE_FILE)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def list_models(provider: str) -> dict:
    try:
        response = requests.get(CATALOG_URL, timeout=(3, 6), allow_redirects=False)
        if response.status_code == 200:
            models = _parse(response.content)
            try:
                _cache(response.content)
            except OSError:
                pass  # A read-only cache should not hide a valid website response.
            return {'models': models[provider], 'status': 'live'}
    except (requests.RequestException, KeyError, ValueError, TypeError, RecursionError):
        pass
    try:
        return {'models': _parse(CACHE_FILE.read_bytes())[provider], 'status': 'cached'}
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        return {'models': SUGGESTIONS[provider], 'status': 'suggested'}


class ModelLookup:
    """Poll from the UI thread. A provider change supersedes any pending result."""

    def __init__(self):
        self._selection = None
        self._generation = 0
        self._pending = False
        self._running = False
        self._results = queue.SimpleQueue()

    def update(self, provider, *, refresh=False):
        if refresh or self._selection != provider:
            self._selection = provider
            self._generation += 1
            self._pending = True
            self._current = {'models': SUGGESTIONS[provider], 'status': 'loading'}
        if self._running:
            try:
                generation, result = self._results.get_nowait()
            except queue.Empty:
                return self._current
            self._running = False
            if generation == self._generation:
                self._current = result
        if self._pending:
            self._pending = False
            self._running = True
            generation = self._generation

            def fetch():
                self._results.put((generation, list_models(provider)))

            threading.Thread(target=fetch, name='SweetyModels', daemon=True).start()
        return self._current
