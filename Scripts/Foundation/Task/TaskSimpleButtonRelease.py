from Foundation.Task.MixinObserver import MixinObserver
from Foundation.Task.MixinSimpleButton import MixinSimpleButton
from Foundation.Task.Task import Task


class TaskSimpleButtonRelease(MixinSimpleButton, MixinObserver, Task):
    """Waits for a press on the button to end without a click: the pointer left, slid away,
    the press was cancelled, or the button was blocked, turned off, or disposed."""

    def _onRun(self):
        self.addObserverFilter(Notificator.onSimpleButtonRelease, self._onSimpleButtonRelease, self.SimpleButton)

        return False

    def _onSimpleButtonRelease(self, button):
        return True
