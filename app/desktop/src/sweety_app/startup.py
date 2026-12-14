"""One startup state machine shared by the macOS and Windows setup windows."""
from __future__ import annotations

import logging
import queue
import threading
import time
import webbrowser

from .ai import AiRateLimitError, AiTimeoutError
from .codex import CodexError
from .config import DEFAULT_OPENAI_MODEL
from .diagnostics import log_event


API_FIELDS = {'openai': 'openai', 'sweety': 'agnes'}


class StartupFlow:
    """Only the UI thread changes pages. Network calls report through poll()."""

    def __init__(self, repo, line, ai):
        self.repo, self.line, self.ai = repo, line, ai
        self.page = 'splash'
        self.busy = ''
        self.error = ''
        self.line_status = {}
        self.provider = ''
        self.api_choice = 'openai'
        self.detected = False
        self.codex_status = {}
        self.codex_model = None
        self.inputs = {}
        self._results = queue.Queue()
        self._refresh_at = 0
        self._closed = False

    @property
    def can_advance(self):
        if self.busy or self.line_status.get('status') != 'connected':
            return False
        return self.page == 'line' or (self.page == 'ai' and
            (self.provider in API_FIELDS or
             (self.provider == 'codex' and self.detected and self.codex_model in self.codex_models)))

    @property
    def codex_models(self):
        return self.codex_status.get('models', []) if self.codex_status.get('ready') else []

    def choose_codex_model(self, model):
        if self.provider == 'codex' and not self.busy and model in self.codex_models:
            if self.codex_model != model:
                self.error = ''
            self.codex_model = model

    def _run(self, operation, action):
        if self.busy or self._closed:
            return
        self.busy = operation

        def worker():
            try:
                self._results.put((action(), ''))
            except Exception as exc:
                # No SDK messages, credentials or responses in the UI/log.
                error = {'restore': 'restore_failed', 'login': 'login_failed',
                         'auth': 'codex_failed',
                         'status': 'codex_failed'}.get(operation, 'api_failed')
                if isinstance(exc, CodexError):
                    error = str(exc) if str(exc) in {
                        'codex_login_required', 'codex_not_installed', 'codex_rate_limited',
                        'codex_timeout', 'codex_model_unavailable'} else 'codex_failed'
                elif isinstance(exc, AiRateLimitError):
                    error = 'api_rate_limited'
                elif isinstance(exc, AiTimeoutError):
                    error = 'api_timeout'
                elif self.provider == 'codex' and operation == 'test':
                    error = 'codex_failed'
                log_event(logging.getLogger('sweety.startup'), 'startup_check_failed',
                          operation=operation, error=type(exc).__name__)
                self._results.put((None, error))

        threading.Thread(target=worker, name='Sweety-' + operation, daemon=True).start()

    def start(self):
        self._run('restore', self.line.restore)

    def login(self):
        if self.page != 'line' or self.busy or self.line_status.get('status') == 'connected':
            return
        self.error = ''
        # If the user quits after scanning the QR code, resume at step two.
        try:
            self.repo.set_setup_pending(True)
        except Exception:
            self.error = 'save_failed'
            return
        self._run('login', self.line.login)

    def _read_line(self):
        # Loading the address book holds the SDK lock. Keep the UI responsive.
        if not self.line.guard.acquire(blocking=False):
            return False
        try:
            self.line_status = self.line.snapshot()
            if self.line_status['status'] == 'connected' and not self.line.connected():
                self.line_status = {'status': 'disconnected'}
            return True
        finally:
            self.line.guard.release()

    def _show_ai(self, error=''):
        self.page = 'ai'
        self.error = error
        self.detected = bool(self.ai.codex.executable())
        values = self.repo.get_settings()
        if self.codex_model is None:
            self.codex_model = values['codex_model']
        for provider, prefix in API_FIELDS.items():
            key, model = values[prefix+'_api_key'], values[prefix+'_model']
            # Only replace the old unconfigured placeholder in the draft.
            if provider == 'openai' and not key.strip() and model == 'gpt-5.5':
                model = DEFAULT_OPENAI_MODEL
            self.inputs.setdefault(provider, (key, model))
        if not self.provider or (self.provider == 'codex' and not self.detected):
            preferred = values['ai_provider']
            if preferred not in API_FIELDS or not self.inputs[preferred][0]:
                preferred = 'openai' if self.inputs['openai'][0] or not self.inputs['sweety'][0] else 'sweety'
            self.api_choice = preferred
            self.provider = 'codex' if self.detected else preferred
        if self.provider in API_FIELDS:
            self.api_choice = self.provider
        if self.provider == 'codex':
            self.refresh_codex()

    def back(self):
        if self.page == 'ai' and not self.busy:
            self.page, self.error = 'line', ''

    def select(self, provider):
        if self.busy or self.page != 'ai' or provider == self.provider:
            return
        if provider == 'codex' and not self.detected:
            return
        self.provider, self.error = provider, ''
        if provider in API_FIELDS:
            self.api_choice = provider
        if provider == 'codex':
            self.refresh_codex()

    def refresh_codex(self):
        self._run('status', lambda: self.ai.codex.status(refresh=True))

    def login_chatgpt(self):
        def authorize():
            url = self.ai.codex.login()['authUrl']
            if not webbrowser.open(url):
                raise CodexError('codex_failed')
        self.error = ''
        self._run('auth', authorize)

    def advance(self, key='', model=''):
        if not self.can_advance or not self._read_line():
            return
        if self.line_status['status'] != 'connected':
            self.page, self.error = 'line', 'login_failed'
            return
        if self.page == 'line':
            self._show_ai()
            return
        if self.provider in API_FIELDS:
            self.inputs[self.provider] = (key.strip(), model.strip())
        self._test()

    def _test(self):
        self.error = ''
        values = {'ai_provider': self.provider}
        if self.provider in API_FIELDS:
            prefix = API_FIELDS[self.provider]
            key, model = self.inputs[self.provider]
            if not key or not model:
                self._show_ai('api_required')
                return
            values.update({prefix+'_api_key': key, prefix+'_model': model})
        elif self.provider == 'codex':
            values['codex_model'] = self.codex_model
        else:
            self._show_ai()
            return
        self._candidate = values
        self._generation = self.line.generation
        self._run('test', lambda: self.ai.test_connection(values))

    def poll(self):
        if self._closed or self.page == 'ready':
            return
        if not self.busy:
            if self.page in ('line', 'ai') and self._read_line():
                if self.page == 'ai' and self.line_status['status'] != 'connected':
                    self.page, self.error = 'line', 'login_failed'
                elif self.page == 'ai' and self.provider == 'codex' and self._refresh_at and time.monotonic() >= self._refresh_at:
                    self.refresh_codex()
            return
        try:
            value, error = self._results.get_nowait()
        except queue.Empty:
            return
        if self.busy in ('restore', 'login', 'test') and not self._read_line():
            self._results.put((value, error))
            return
        operation, self.busy = self.busy, ''
        if operation == 'restore':
            if error or self.line_status.get('status') != 'connected':
                self.page = 'line'
                self.error = error or ('restore_failed' if self.line_status.get('error') else '')
            elif self.repo.setup_pending():
                self._show_ai()
            else:
                values = self.repo.get_settings()
                self.provider = values['ai_provider']
                if self.provider == 'codex':
                    self.codex_model = values['codex_model']
                if self.provider in API_FIELDS:
                    prefix = API_FIELDS[self.provider]
                    self.inputs[self.provider] = (values[prefix+'_api_key'].strip(), values[prefix+'_model'].strip())
                    if not all(self.inputs[self.provider]):
                        self.provider = ''
                        self._show_ai()
                        return
                self._test()
        elif operation == 'login':
            self.error = error
        elif operation == 'status':
            self.codex_status = value or {}
            if self.codex_models and self.codex_model not in self.codex_models:
                if self.codex_model:
                    self.error = 'codex_model_changed'
                self.codex_model = self.codex_status['defaultModel']
            self._refresh_at = time.monotonic() + 2 if self.codex_status.get('loginPending') else 0
            if error:
                self.error = error
        elif operation == 'auth':
            self.error = error
            if not error:
                self.refresh_codex()
        elif operation == 'test':
            if self.line_status.get('status') != 'connected' or self.line.generation != self._generation:
                self.page, self.error = 'line', 'login_failed'
            elif error:
                self._show_ai(error)
            else:
                if self.page == 'ai':
                    try:
                        self.repo.save_verified_ai(self._candidate)
                    except Exception:
                        self.error = 'save_failed'
                        return
                self.page = 'ready'
                self.inputs.clear()
                self._candidate = {}

    def close(self):
        self._closed = True
