from Foundation.Task.MixinObserver import MixinObserver
from Foundation.Task.MixinSimpleButton import MixinSimpleButton
from Foundation.Task.Task import Task


class TaskSimpleButtonEnter(MixinSimpleButton, MixinObserver, Task):
    """Waits for the pointer to come over the button; done at once if it is already there,
    unless isMouseEnter=False asks for a new entry."""

    def _onParams(self, params):
        super(TaskSimpleButtonEnter, self)._onParams(params)

        self.isMouseEnter = params.get("isMouseEnter", True)

    def _onCheck(self):
        if self.isMouseEnter is False:
            return True

        if self.SimpleButton.isMouseOver() is True:
            return False

        return True

    def _onRun(self):
        self.addObserverFilter(Notificator.onSimpleButtonMouseEnter, self._onSimpleButtonEnter, self.SimpleButton)

        return False

    def _onSimpleButtonEnter(self, button):
        return True
