"""Native startup and setup UI, driven only from the main AppKit run loop."""
import base64

import objc
from AppKit import (
    NSApplication, NSBackingStoreBuffered, NSBox, NSBoxCustom, NSButton, NSComboBox,
    NSColor, NSFont, NSImage, NSImageScaleProportionallyUpOrDown, NSImageView,
    NSLineBreakByWordWrapping, NSMakeRect, NSMenu, NSMenuItem, NSPopUpButton,
    NSProgressIndicator, NSProgressIndicatorStyleSpinning, NSSecureTextField,
    NSSegmentedControl, NSSegmentSwitchTrackingSelectOne, NSTextAlignmentCenter,
    NSTextField, NSView, NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskTitled,
)
from Foundation import NSData, NSObject

from .config import LOGO_PATH
from .model_choices import ModelLookup
from .startup_text import chatgpt_message, codex_model_labels, line_message, startup_copy


def install_edit_menu(app):
    """Supply standard keyboard shortcuts, including pasting a key in a secure field."""
    menu = NSMenu.alloc().init()
    for title, items in (
        ('Sweety', [('Quit Sweety', 'terminate:', 'q')]),
        ('Edit', [('Cut', 'cut:', 'x'), ('Copy', 'copy:', 'c'),
                  ('Paste', 'paste:', 'v'), ('Select All', 'selectAll:', 'a')]),
    ):
        item = NSMenuItem.alloc().init()
        menu.addItem_(item)
        submenu = NSMenu.alloc().initWithTitle_(title)
        for name, action, key in items:
            submenu.addItemWithTitle_action_keyEquivalent_(name, action, key)
        item.setSubmenu_(submenu)
    app.setMainMenu_(menu)


class StartupWindow(NSObject):
    def initWithLocale_(self, locale):
        self = objc.super(StartupWindow, self).init()
        if self is None:
            return None
        self.copy_text = startup_copy(locale)
        self.logo = NSImage.alloc().initWithContentsOfFile_(str(LOGO_PATH))
        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 380, 232), style, NSBackingStoreBuffered, False)
        self.window.setReleasedWhenClosed_(False)
        self.window.setDelegate_(self)
        self.window.setTitle_('Sweety')
        self.window.setTitlebarAppearsTransparent_(True)
        self.window.setBackgroundColor_(NSColor.windowBackgroundColor())
        self.window.center()
        self.signature = None
        self.flow = None
        self._splash('starting')
        return self

    @objc.python_method
    def show(self):
        self.window.makeKeyAndOrderFront_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    @objc.python_method
    def close(self):
        self.window.setDelegate_(None)
        self.window.close()
        self.flow = None

    def windowShouldClose_(self, sender):
        NSApplication.sharedApplication().terminate_(None)
        return False

    @objc.python_method
    def _frame(self, x, top, w, h):
        return NSMakeRect(x, self.height - top - h, w, h)

    @objc.python_method
    def _reset(self, w, h):
        self.height = h
        self.key_input = self.model_input = self.codex_picker = self.lookup = None
        self.content = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
        if tuple(self.window.contentView().frame().size) != (w, h):
            self.window.setContentSize_((w, h))
            self.window.center()
        self.window.setContentView_(self.content)

    @objc.python_method
    def _label(self, text, frame, size=14, *, bold=False, color=None, left=False):
        label = NSTextField.labelWithString_(text)
        label.setFrame_(self._frame(*frame))
        label.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
        label.setLineBreakMode_(NSLineBreakByWordWrapping)
        label.setMaximumNumberOfLines_(2)
        if not left:
            label.setAlignment_(NSTextAlignmentCenter)
        label.setTextColor_(color or NSColor.labelColor())
        self.content.addSubview_(label)
        return label

    @objc.python_method
    def _box(self, frame, fill, radius=14):
        box = NSBox.alloc().initWithFrame_(self._frame(*frame))
        box.setBoxType_(NSBoxCustom)
        box.setBorderWidth_(0)
        box.setCornerRadius_(radius)
        box.setFillColor_(fill)
        self.content.addSubview_(box)

    @objc.python_method
    def _image(self, image, x, y, size, color=None):
        view = NSImageView.alloc().initWithFrame_(self._frame(x, y, size, size))
        view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
        view.setImage_(image)
        if color:
            view.setContentTintColor_(color)
        self.content.addSubview_(view)

    @objc.python_method
    def _button(self, text, action, frame, enabled=True, primary=False):
        button = NSButton.buttonWithTitle_target_action_(text, self, action)
        button.setFrame_(self._frame(*frame))
        button.setEnabled_(enabled)
        if primary:
            button.setKeyEquivalent_("\r")
        self.content.addSubview_(button)
        return button

    @objc.python_method
    def _spinner(self, x, y):
        spinner = NSProgressIndicator.alloc().initWithFrame_(self._frame(x, y, 24, 24))
        spinner.setStyle_(NSProgressIndicatorStyleSpinning)
        spinner.startAnimation_(None)
        self.content.addSubview_(spinner)

    @objc.python_method
    def _splash(self, message):
        self._reset(380, 232)
        self._image(self.logo, 150, 12, 80)
        self._label('Sweety', (20, 99, 340, 40), 27, bold=True)
        self._label(self.copy_text[message], (15, 145, 350, 46), color=NSColor.secondaryLabelColor())
        if message != 'startup_failed':
            self._spinner(178, 185)

    @objc.python_method
    def render(self, flow):
        self.flow = flow
        state = (flow.page, flow.busy, flow.error, flow.provider, flow.detected,
                 flow.line_status, flow.codex_status)
        if state == self.signature:
            if self.lookup and not flow.busy:
                self._sync_models()
            return
        self.signature = state
        if flow.page == 'splash':
            self._splash(flow.busy or 'starting')
            return
        if flow.page == 'ready':
            self.close()
            return
        c = self.copy_text
        first = flow.page == 'line'
        self._reset(520, 536 if first else 588)
        self.window.setTitle_('Sweety  ·  ' + c['setup'])
        self._image(self.logo, 30, 11, 40)
        self._label('Sweety', (80, 16, 130, 35), 22, bold=True, left=True)
        self._label('1 / 2' if first else '2 / 2', (422, 24, 72, 22), 13,
                    color=NSColor.secondaryLabelColor(), bold=True)
        for idx, (x, key) in enumerate(((32, 'line'), (268, 'ai'))):
            active = first == (idx == 0)
            color = NSColor.controlAccentColor() if active else (
                NSColor.systemGreenColor() if idx == 0 else NSColor.tertiaryLabelColor())
            title = ('✓  ' if not first and idx == 0 else '') + c[key]
            self._label(title, (x, 70, 220, 25), bold=True, color=color)
            self._box((x, 98, 220, 4), color, 2)
        self._box((28, 120, 464, 335 if first else 387), NSColor.controlBackgroundColor())
        if first:
            self._line()
        else:
            self._ai()
            self._button(c['back'], 'back:', (25, self.height - 59, 110, 36), not flow.busy)
        self.next_button = self._button(c['next'], 'nextStep:', (373, self.height - 59, 123, 36),
                                        flow.can_advance, primary=flow.can_advance)

    @objc.python_method
    def _line(self):
        flow, c = self.flow, self.copy_text
        state = flow.line_status
        message = line_message(flow)
        green = NSColor.systemGreenColor()
        if message == 'connected':
            symbol = NSImage.imageWithSystemSymbolName_accessibilityDescription_('checkmark.circle.fill', None)
            self._image(symbol, 222, 189, 76, green)
            self._label(c[message], (58, 285, 404, 32), 20, bold=True)
            self._label(state.get('name', ''), (58, 326, 404, 60), 16, color=NSColor.secondaryLabelColor())
        elif message == 'pin':
            self._label(c[message], (48, 211, 424, 47), 17, bold=True)
            self._label(state.get('pin', ''), (40, 269, 440, 80), 44, bold=True, color=NSColor.controlAccentColor())
        elif message == 'connecting':
            self._spinner(248, 238)
            self._label(c[message], (43, 290, 434, 48))
        elif state.get('qr'):
            raw = base64.b64decode(state['qr'].split(',', 1)[-1])
            qr = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(raw, len(raw)))
            self._image(qr, 145, 136, 230)
            self._label(c['line_hint'], (46, 380, 428, 56))
        else:
            self._box((212, 165, 96, 96), green.colorWithAlphaComponent_(.12), 22)
            self._image(NSImage.imageWithSystemSymbolName_accessibilityDescription_('qrcode.viewfinder', None),
                        233, 186, 54, green)
            self._label(c['line'], (48, 280, 424, 32), 21, bold=True)
            retry = message != 'line_hint'
            self._label(c[message], (51, 322, 418, 48), 14,
                        color=NSColor.systemRedColor() if retry else NSColor.secondaryLabelColor())
            self._button(c['retry' if retry else 'qr'], 'login:', (163, 383, 194, 36), primary=True)

    @objc.python_method
    def _ai(self):
        flow, c = self.flow, self.copy_text
        chat = flow.provider == 'codex'
        choices = NSSegmentedControl.segmentedControlWithLabels_trackingMode_target_action_(
            ['ChatGPT', 'API Key'], NSSegmentSwitchTrackingSelectOne, self, 'choose:')
        choices.setFrame_(self._frame(60, 148, 400, 32))
        choices.setSelectedSegment_(0 if chat else 1)
        choices.setEnabled_forSegment_(flow.detected, 0)
        choices.setEnabled_(not flow.busy)
        self.content.addSubview_(choices)
        secondary = NSColor.secondaryLabelColor()
        self._label(c['codex_hint'], (51, 193, 418, 46), 13, color=secondary)
        if chat:
            info = chatgpt_message(flow)
            self._label(c[info], (43, 275, 434, 52), 16, bold=True,
                        color=NSColor.systemGreenColor() if info == 'codex_ready' else None)
            if flow.codex_models:
                self._label(c['model'], (60, 333, 72, 28), 13, bold=True, left=True)
                self.codex_picker = NSPopUpButton.alloc().initWithFrame_pullsDown_(
                    self._frame(132, 329, 226, 32), False)
                self.codex_picker.addItemsWithTitles_(codex_model_labels(flow, c))
                self.codex_picker.selectItemAtIndex_(flow.codex_models.index(flow.codex_model))
                self.codex_picker.setEnabled_(not flow.busy)
                self.codex_picker.setTarget_(self)
                self.codex_picker.setAction_('codexModel:')
                self.content.addSubview_(self.codex_picker)
                self._button(c['models_refresh'], 'refresh:', (360, 325, 109, 36), not flow.busy)
            else:
                if info != 'codex_model_unavailable':
                    self._button(c['sign_in'], 'authorize:', (90, 328, 174, 36),
                                 not flow.busy and not flow.codex_status.get('loginPending'))
                self._button(c['refresh'], 'refresh:', (265, 328, 154, 36), not flow.busy)
        else:
            key, model = flow.inputs[flow.provider]
            for title, y in ((c['service'], 254), ('API Key', 304), (c['model'], 354)):
                self._label(title, (63, y+3, 96, 28), 13, bold=True, left=True)
            popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(self._frame(153, 253, 308, 30), False)
            popup.addItemsWithTitles_(['OpenAI', 'Agnes AI'])
            popup.selectItemAtIndex_(0 if flow.provider == 'openai' else 1)
            popup.setTarget_(self)
            popup.setAction_('provider:')
            popup.setEnabled_(not flow.busy)
            self.content.addSubview_(popup)
            self.key_input = NSSecureTextField.alloc().initWithFrame_(self._frame(156, 303, 302, 28))
            self.model_input = NSComboBox.alloc().initWithFrame_(self._frame(156, 353, 213, 28))
            self.model_input.setNumberOfVisibleItems_(8)
            self.reload_button = self._button(c['models_refresh'], 'reloadModels:', (371, 349, 94, 35))
            for field, value in ((self.key_input, key), (self.model_input, model)):
                field.setStringValue_(value)
                field.setEnabled_(not flow.busy)
                self.content.addSubview_(field)
            self.lookup = ModelLookup()
            self.last_result = None
            self.model_hint = self._label('', (43, 390, 434, 34), 12, color=secondary)
            if not flow.busy:
                self._sync_models()
            else:
                self.reload_button.setEnabled_(False)
            if not flow.detected:
                self._label(c['codex_not_installed'], (45, 423, 430, 32), 12, color=secondary)
        message = 'test' if flow.busy == 'test' else flow.error or 'check_hint'
        self._label(c[message], (46, 451, 428, 50), 13,
                    color=NSColor.systemRedColor() if flow.error else secondary)

    @objc.python_method
    def _sync_models(self, refresh=False):
        result = self.lookup.update(self.flow.provider, refresh=refresh)
        if result is self.last_result:
            return
        self.last_result = result
        self.model_input.removeAllItems()
        self.model_input.addItemsWithObjectValues_(result['models'])
        self.model_hint.setStringValue_(self.copy_text[result['status']])
        self.reload_button.setEnabled_(result['status'] != 'loading')

    def reloadModels_(self, sender):
        self._sync_models(refresh=True)

    @objc.python_method
    def _remember(self):
        if self.codex_picker is not None:
            self.flow.choose_codex_model(self.flow.codex_models[self.codex_picker.indexOfSelectedItem()])
        if self.key_input is not None:
            self.flow.inputs[self.flow.provider] = (str(self.key_input.stringValue()),
                                                    str(self.model_input.stringValue()))

    def nextStep_(self, sender):
        self._remember()
        self.flow.advance(*self.flow.inputs.get(self.flow.provider, ('', '')))
        self.render(self.flow)

    def login_(self, sender):
        self.flow.login()
        self.render(self.flow)

    def choose_(self, sender):
        self._remember()
        provider = 'codex' if sender.selectedSegment() == 0 else self.flow.api_choice
        self.flow.select(provider)
        self.render(self.flow)

    def provider_(self, sender):
        self._remember()
        self.flow.select(('openai', 'sweety')[sender.indexOfSelectedItem()])
        self.render(self.flow)

    def back_(self, sender):
        self._remember()
        self.flow.back()
        self.render(self.flow)

    def authorize_(self, sender):
        self.flow.login_chatgpt()
        self.render(self.flow)

    def codexModel_(self, sender):
        self._remember()
        self.render(self.flow)

    def refresh_(self, sender):
        self._remember()
        self.flow.refresh_codex()
        self.render(self.flow)
