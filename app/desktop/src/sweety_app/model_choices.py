"""Provider model discovery for the setup dialogs and local dashboard."""
from __future__ import annotations

import queue
import re
import threading
import time

import requests

from .ai import AGNES_BASE_URL, AGNES_MODEL, OPENAI_BASE_URL


ENDPOINTS = {'sweety': AGNES_BASE_URL, 'openai': OPENAI_BASE_URL}
SUGGESTIONS = {
    'openai': ['gpt-5.5', 'gpt-5.4-mini', 'gpt-4.1-mini'],
    'sweety': [AGNES_MODEL, 'agnes-3.0-pro', 'agnes-2.5-flash'],
}


def _chat_candidate(provider, item):
    if not isinstance(item, dict):
        return False
    name = item.get('id')
    if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9._:-]{1,180}', name):
        return False
    if provider == 'sweety':
        types = item.get('supported_endpoint_types')
        return bool(re.match(r'agnes-\d', name)) and (not types or 'openai' in types)
    # The index does not certify Chat Completions or structured outputs.
    # Keep general text families and omit specialist and Responses-only variants.
    return (bool(re.match(r'(?:gpt-\d|o[134](?:-|$)|ft:gpt-\d)', name))
            and not re.search(r'-(audio|realtime|tts|transcribe|codex|search|pro|deep-research|healthcare)(-|$)', name))


def _suggestions(provider, status):
    return {'models': SUGGESTIONS[provider], 'status': status}


def list_models(provider: str, key: str) -> dict:
    base = ENDPOINTS[provider]
    key = key.strip()
    if not key:
        return _suggestions(provider, 'suggested')
    try:
        response = requests.get(base + '/models', headers={'Authorization': 'Bearer ' + key},
                                timeout=(3, 8), allow_redirects=False)
        if response.status_code in (401, 403):
            return _suggestions(provider, 'denied')
        if response.status_code == 200:
            data = response.json()
            rows = data.get('data') if isinstance(data, dict) else None
            if isinstance(rows, list):
                ids = {row['id'] for row in rows if _chat_candidate(provider, row)}
                if ids:
                    # Prefer the common aliases to the long list of dated snapshots.
                    preferred = [name for name in SUGGESTIONS[provider] if name in ids]
                    others = sorted(ids.difference(preferred), key=lambda name: (
                        bool(re.search(r'-20\d\d-\d\d-\d\d$', name)), name))
                    return {'models': preferred + others, 'status': 'live'}
    except (requests.RequestException, ValueError, TypeError):
        pass
    return _suggestions(provider, 'unavailable')


class ModelLookup:
    """Poll from either native UI. Keep one lookup in flight and ignore stale replies."""

    def __init__(self):
        self._selection = None
        self._generation = 0
        self._due = None
        self._running = False
        self._results = queue.SimpleQueue()

    def update(self, provider, key, *, refresh=False):
        key = key.strip()
        if refresh or self._selection != (provider, key):
            self._selection = (provider, key)
            self._generation += 1
            self._current = _suggestions(provider, 'loading' if key else 'suggested')
            self._due = time.monotonic() + (0 if refresh else .8) if key else None

        if self._running:
            try:
                generation, result = self._results.get_nowait()
            except queue.Empty:
                return self._current
            self._running = False
            if generation == self._generation:
                self._current = result
        if self._due is not None and time.monotonic() >= self._due:
            self._due = None
            self._running = True
            generation = self._generation

            def fetch():
                self._results.put((generation, list_models(provider, key)))

            threading.Thread(target=fetch, name='SweetyModels', daemon=True).start()
        return self._current
