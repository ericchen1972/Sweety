"""Windows startup views in the same Tk host as the main panel."""
import base64

from .config import LOGO_PATH
from .model_choices import ModelLookup
from .startup_text import chatgpt_message, codex_model_labels, line_message, startup_copy


class WindowsStartup:
    def __init__(self, root, locale):
        import tkinter as tk
        from tkinter import ttk
        from PIL import Image, ImageTk

        self.root, self.tk, self.ttk = root, tk, ttk
        self.c = startup_copy(locale)
        root.title('Sweety')
        root.resizable(False, False)
        root.geometry('390x240')
        self.host = tk.Frame(root, bg='#f3f5fa')
        self.host.pack(expand=True, fill='both')
        with Image.open(LOGO_PATH) as image:
            self.logo = ImageTk.PhotoImage(image.convert('RGBA').resize((76, 76), Image.Resampling.LANCZOS), master=root)
        root.iconphoto(True, self.logo)
        self.signature = None
        self._splash('starting')

    def _label(self, parent, text, size=15, color='#1c263d', bold=False, pad=6):
        self.tk.Label(parent, text=text, bg=parent['bg'], fg=color, wraplength=410,
            font=('Microsoft JhengHei UI', -size, 'bold' if bold else 'normal')).pack(pady=pad)

    def _clear(self):
        for child in self.host.winfo_children():
            child.destroy()

    def _splash(self, message):
        self._clear()
        self.tk.Label(self.host, image=self.logo, bg=self.host['bg']).pack(pady=(18, 0))
        self._label(self.host, 'Sweety', 26, bold=True)
        self._label(self.host, self.c[message], 14)
        if message != 'startup_failed':
            bar = self.ttk.Progressbar(self.host, mode='indeterminate', length=208)
            bar.pack(pady=12)
            bar.start(16)

    def show_failure(self):
        self._splash('startup_failed')

    def close(self):
        self.host.destroy()

    def render(self, flow):
        state = (flow.page, flow.busy, flow.error, flow.provider, flow.detected,
                 flow.line_status, flow.codex_status)
        if self.signature == state:
            if self.lookup and not flow.busy:
                self._sync_models()
            return
        self.signature = state
        self.lookup = None
        if flow.page == 'splash':
            self._splash(flow.busy or 'starting')
            return
        self.flow = flow
        self._clear()
        self.root.geometry('520x536')
        self.root.title('Sweety  ·  ' + self.c['setup'])
        first = flow.page == 'line'
        self.key = self.model = self.codex_picker = None
        self._label(self.host, 'Sweety', 23, bold=True, pad=12)
        steps = self.tk.Frame(self.host, bg=self.host['bg'])
        steps.pack(fill='x', padx=28)
        for idx, key in enumerate(('line', 'ai')):
            active = first == (idx == 0)
            self.tk.Label(steps, text=f'{idx+1}   {self.c[key]}', bg='#1263cf' if active else '#e0e7f0',
                          fg='white' if active else '#465876', pady=8,
                          font=('Microsoft JhengHei UI', -15, 'bold')).pack(side='left', expand=True, fill='x')
        self.card = self.tk.Frame(self.host, bg='white', height=344)
        self.card.pack(fill='x', padx=28, pady=14)
        self.card.pack_propagate(False)
        if first:
            self._line()
        else:
            self._ai()
            self.ttk.Button(self.host, text=self.c['back'], command=self._back,
                state='disabled' if flow.busy else 'normal').pack(side='left', padx=28)
        self.next_button = self.ttk.Button(self.host, text=self.c['next'], command=self._next,
            state='normal' if flow.can_advance else 'disabled')
        self.next_button.pack(side='right', padx=28)

    def _line(self):
        flow, c = self.flow, self.c
        message = line_message(flow)
        if message in ('pin', 'connected'):
            self._label(self.card, c[message], 19, bold=True, pad=(90, 16))
            self._label(self.card, flow.line_status.get('pin') or flow.line_status.get('name', ''),
                        32 if message == 'pin' else 19, '#048549', True)
        elif message == 'connecting':
            self._label(self.card, c[message], pad=(136, 8))
        elif flow.line_status.get('qr'):
            self.qr = self.tk.PhotoImage(data=base64.b64decode(flow.line_status['qr'].split(',')[-1]), master=self.root)
            self.qr = self.qr.subsample(max(1, (self.qr.width()+249)//250))
            self.tk.Label(self.card, image=self.qr, bg='white').pack(pady=(12, 4))
            self._label(self.card, c['line_hint'], 14)
        else:
            self._label(self.card, c['line'], 24, '#048549', True, pad=(72, 16))
            retry = message != 'line_hint'
            self._label(self.card, c[message], color='#b02b32' if retry else '#485876', pad=14)
            self.ttk.Button(self.card, text=c['retry' if retry else 'qr'], command=flow.login).pack(pady=15)

    def _ai(self):
        flow, c = self.flow, self.c
        row = self.tk.Frame(self.card, bg='white')
        row.pack(pady=18)
        for key, label in (('codex', 'ChatGPT'), (flow.api_choice, 'API Key')):
            selected = flow.provider == key
            self.tk.Button(row, text=label, width=15, pady=6,
                bg='#1263cf' if selected else '#edf1f6', fg='white' if selected else '#1c263d',
                state='disabled' if flow.busy or (key == 'codex' and not flow.detected) else 'normal',
                command=lambda provider=key: self._select(provider)).pack(side='left')
        if flow.provider == 'codex':
            self._label(self.card, c['codex_hint'], 14, pad=12)
            info = chatgpt_message(flow)
            self._label(self.card, c[info], 16, bold=True, pad=12)
            if flow.codex_models:
                form = self.tk.Frame(self.card, bg='white')
                form.pack(pady=12)
                self.tk.Label(form, text=c['model'], bg='white', fg='#1c263d').pack(side='left', padx=8)
                self.codex_picker = self.ttk.Combobox(form, width=27, height=8,
                    state='disabled' if flow.busy else 'readonly', values=codex_model_labels(flow, c))
                self.codex_picker.current(flow.codex_models.index(flow.codex_model))
                self.codex_picker.bind('<<ComboboxSelected>>', self._codex_changed)
                self.codex_picker.pack(side='left')
                self.ttk.Button(form, text=c['models_refresh'], command=flow.refresh_codex,
                    state='disabled' if flow.busy else 'normal').pack(side='left', padx=6)
            else:
                if info != 'codex_model_unavailable':
                    self.ttk.Button(self.card, text=c['sign_in'], command=flow.login_chatgpt,
                        state='disabled' if flow.busy or flow.codex_status.get('loginPending') else 'normal').pack()
                self.ttk.Button(self.card, text=c['refresh'], command=flow.refresh_codex,
                    state='disabled' if flow.busy else 'normal').pack(pady=5)
        else:
            form = self.tk.Frame(self.card, bg='white')
            form.pack()
            key, model = flow.inputs[flow.provider]
            popup = self.ttk.Combobox(form, state='disabled' if flow.busy else 'readonly', width=28,
                                      values=('OpenAI', 'Agnes AI'))
            popup.current(0 if flow.provider == 'openai' else 1)
            popup.bind('<<ComboboxSelected>>', lambda _: self._select(('openai', 'sweety')[popup.current()]))
            self.key = self.ttk.Entry(form, show='*', width=30)
            model_row = self.tk.Frame(form, bg='white')
            self.model = self.ttk.Combobox(model_row, width=22, height=8)
            self.model.pack(side='left', fill='x', expand=True)
            self.reload_button = self.ttk.Button(model_row, text=c['models_refresh'],
                command=lambda: self._sync_models(refresh=True), state='disabled')
            self.reload_button.pack(side='left', padx=(6, 0))
            self.key.insert(0, key)
            self.model.insert(0, model)
            if flow.busy:
                self.key.configure(state='disabled')
                self.model.configure(state='disabled')
            for i, (title, widget) in enumerate(((c['service'], popup), ('API Key', self.key), (c['model'], model_row))):
                self.tk.Label(form, text=title, bg='white', fg='#1c263d').grid(row=i, column=0, padx=8, pady=10)
                widget.grid(row=i, column=1, sticky='ew')
            self.lookup = ModelLookup()
            self.last_result = None
            self.model_hint = self.tk.Label(self.card, bg='white', fg='#485876',
                                           wraplength=430, font=('Microsoft JhengHei UI', -13))
            self.model_hint.pack(pady=3)
            if not flow.busy:
                self._sync_models()
            if not flow.detected:
                self._label(self.card, c['codex_not_installed'], 13, pad=3)
        message = 'test' if flow.busy == 'test' else flow.error or 'check_hint'
        self._label(self.card, c[message], 14, '#b02b32' if flow.error else '#485876', pad=12)

    def _sync_models(self, refresh=False):
        result = self.lookup.update(self.flow.provider, refresh=refresh)
        if self.last_result is result:
            return
        self.last_result = result
        self.model.configure(values=result['models'])
        self.model_hint.configure(text=self.c[result['status']])
        self.reload_button.configure(state='normal' if result['status'] != 'loading' else 'disabled')

    def _codex_changed(self, event):
        self._remember()
        self.render(self.flow)

    def _remember(self):
        if self.codex_picker is not None:
            self.flow.choose_codex_model(self.flow.codex_models[self.codex_picker.current()])
        if self.key is not None:
            self.flow.inputs[self.flow.provider] = (self.key.get(), self.model.get())

    def _select(self, provider):
        self._remember()
        self.flow.select(provider)
        self.render(self.flow)

    def _next(self):
        self._remember()
        self.flow.advance(*self.flow.inputs.get(self.flow.provider, ('', '')))
        self.render(self.flow)

    def _back(self):
        self._remember()
        self.flow.back()
        self.render(self.flow)
