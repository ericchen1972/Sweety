from __future__ import annotations

import locale as system_locale
import logging
import queue
import signal
import threading

import objc
from AppKit import NSApplication, NSApplicationActivationPolicyRegular, NSImage
from Foundation import NSObject, NSTimer

from .bootstrap import start_services
from .config import LOGO_PATH, preferred_locale
from .diagnostics import log_event
from .macos_setup import StartupWindow, install_edit_menu
from .panel import PanelBridge, PanelWindowController


def detected_locale() -> str:
    return preferred_locale(system_locale.getlocale()[0])


class SweetyAppDelegate(NSObject):
    def initWithLocale_(self, locale):
        self = objc.super(SweetyAppDelegate, self).init()
        if self is None:
            return None
        self.locale = locale
        self.services = self.panel = self.timer = None
        self.startup = StartupWindow.alloc().initWithLocale_(locale)
        self.results = queue.Queue()
        return self

    def applicationDidFinishLaunching_(self, _notification):
        application = NSApplication.sharedApplication()
        application.setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(str(LOGO_PATH)))
        install_edit_menu(application)
        self.startup.show()

        def start():
            try:
                with objc.autorelease_pool():
                    self.results.put(start_services())
            except Exception as exc:
                log_event(logging.getLogger('sweety.app'), 'startup_failed', error=type(exc).__name__)
                self.results.put(None)

        threading.Thread(target=start, daemon=True, name='SweetyStartup').start()
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.15, self, 'poll:', None, True)

    def poll_(self, timer):
        if self.services is None:
            try:
                self.services = self.results.get_nowait()
            except queue.Empty:
                return
            if self.services is None:
                timer.invalidate()
                self.startup._splash('startup_failed')
                return
        flow = self.services.startup
        flow.poll()
        self.startup.render(flow)
        if flow.page != 'ready':
            return
        if timer is not None:
            timer.invalidate()
        self.startup = None
        bridge = PanelBridge(
            self.services.repository, self.services.monitor,
            update_state=self.services.update_state,
            quit_callback=lambda: NSApplication.sharedApplication().terminate_(None),
        )
        self.panel = PanelWindowController.alloc().initWithBridge_locale_(bridge, self.locale)
        self.panel.build()
        self.panel.show()

    def applicationShouldTerminateAfterLastWindowClosed_(self, _application) -> bool:
        return False

    def applicationWillTerminate_(self, _notification):
        if self.timer is not None:
            self.timer.invalidate()
        if self.services is not None:
            self.services.stop()
            self.services = None


def main() -> None:
    application = NSApplication.sharedApplication()
    application.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    delegate = SweetyAppDelegate.alloc().initWithLocale_(detected_locale())
    application.setDelegate_(delegate)
    signal.signal(signal.SIGINT, lambda *_args: application.terminate_(None))
    signal.signal(signal.SIGTERM, lambda *_args: application.terminate_(None))
    application.run()


if __name__ == "__main__":
    main()
