from Foundation.ArrowManager import ArrowManager
from Foundation.Task.MixinObserver import MixinObserver
from Foundation.Task.MixinSimpleButton import MixinSimpleButton
from Foundation.Task.Task import Task


class TaskSimpleButtonClick(MixinSimpleButton, MixinObserver, Task):
    """Waits for a click on the button; with isDown=True, for the moment a press begins on it."""

    def _onParams(self, params):
        super(TaskSimpleButtonClick, self)._onParams(params)

        self.isDown = params.get("isDown", False)

    def _onRun(self):
        if self.isDown is False:
            self.addObserverFilter(Notificator.onSimpleButtonClick, self._onSimpleButtonClick, self.SimpleButton)
        else:
            self.addObserverFilter(Notificator.onSimpleButtonPush, self._onSimpleButtonClick, self.SimpleButton)

        return False

    def _onSimpleButtonClick(self, button):
        # As with Movie2Button: a click while something hangs on the arrow is not a click on the button.
        if ArrowManager.emptyArrowAttach() is False:
            return False

        return True
