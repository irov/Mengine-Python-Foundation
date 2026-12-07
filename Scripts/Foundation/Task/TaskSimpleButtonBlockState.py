from Foundation.Task.MixinSimpleButton import MixinSimpleButton
from Foundation.Task.Task import Task


class TaskSimpleButtonBlockState(MixinSimpleButton, Task):
    """Blocks the button (Value=True) or unblocks it (Value=False)."""

    Skiped = True

    def _onParams(self, params):
        super(TaskSimpleButtonBlockState, self)._onParams(params)

        self.Value = params.get("Value", True)

    def _onRun(self):
        self.SimpleButton.setBlock(self.Value)

        return True
