from Foundation.Task.MixinObserver import MixinObserver
from Foundation.Task.MixinSimpleButton import MixinSimpleButton
from Foundation.Task.Task import Task


class TaskSimpleButtonLeave(MixinSimpleButton, MixinObserver, Task):
    """Waits for the pointer to leave the button; done at once if it is not over it,
    unless isMouseLeave=False asks for a new leave."""

    def _onParams(self, params):
        super(TaskSimpleButtonLeave, self)._onParams(params)

        self.isMouseLeave = params.get("isMouseLeave", True)

    def _onCheck(self):
        if self.isMouseLeave is False:
            return True

        if self.SimpleButton.isMouseOver() is False:
            return False

        return True

    def _onRun(self):
        self.addObserverFilter(Notificator.onSimpleButtonMouseLeave, self._onSimpleButtonLeave, self.SimpleButton)

        return False

    def _onSimpleButtonLeave(self, button):
        return True
