from Foundation.SimpleButton import SimpleButton
from Foundation.Task.Task import Task


class MixinSimpleButton(Task):
    """Takes the SimpleButton parameter: the button the task works with."""

    def __init__(self):
        super(MixinSimpleButton, self).__init__()

        self.SimpleButton = None

    def _onParams(self, params):
        super(MixinSimpleButton, self)._onParams(params)

        self.SimpleButton = params.get("SimpleButton")

    def _onValidate(self, params):
        super(MixinSimpleButton, self)._onValidate(params)

        if isinstance(self.SimpleButton, SimpleButton) is False:
            self.validateFailed(params, "SimpleButton is not a SimpleButton")

        if self.SimpleButton.getNode() is None:
            self.validateFailed(params, "SimpleButton '%s' is disposed" % (self.SimpleButton.getName()))

    def _onFinalize(self):
        super(MixinSimpleButton, self)._onFinalize()

        self.SimpleButton = None
