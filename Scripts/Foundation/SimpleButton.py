class SimpleButton(object):
    """A button drawn by any nodes, without a movie.

    The button is a node with a content node for its look and a hotspot over its area, so it is picked
    in scene order together with every other hotspot. It reports the moments Movie2Button reports,
    with the button as the first argument:

        Notificator.onSimpleButtonMouseEnter   the pointer came over the button
        Notificator.onSimpleButtonMouseLeave   the pointer left it
        Notificator.onSimpleButtonPush         a press began on it
        Notificator.onSimpleButtonRelease      the press ended without a click: the pointer left the button,
                                               moved further than dragThreshold, the press was cancelled,
                                               or the button was blocked, turned off, or disposed
        Notificator.onSimpleButtonClick        the press ended on the button

    Tasks wait for them as they do for Movie2Button: TaskSimpleButtonClick, TaskSimpleButtonEnter,
    TaskSimpleButtonLeave and TaskSimpleButtonRelease; TaskSimpleButtonBlockState blocks and unblocks it.

    bounds is (x, y, width, height) in the parent's layout points and unitsPerPoint turns points into
    scene units. slop widens the area on every side, for small buttons under a finger. A polygon of
    points replaces the rectangle. While pushed, the content moves by pressOffset points in pressTime
    milliseconds and comes back the same way; pressTime 0 moves it at once.

    Looks per state are optional: setViews({"Idle": node, "Over": node, "Push": node, "Block": node})
    shows one of them at a time. A missing Over falls back to Idle, Push to Over, Block to Idle.
    setStateListener(fn) calls fn(button, state) on every change of state, for any other effect.
    """

    IDLE = "Idle"
    OVER = "Over"
    PUSH = "Push"
    BLOCK = "Block"

    FALLBACK = {"Over": "Idle", "Push": "Over", "Block": "Idle"}

    def __init__(self, parent, name, bounds, unitsPerPoint=1.0, slop=0.0, polygon=None,
                 pressOffset=(0.0, 0.0), pressTime=0.0, dragThreshold=10.0):
        self.name = name
        self.unitsPerPoint = unitsPerPoint
        self.pressOffset = pressOffset
        self.pressTime = pressTime
        self.dragThreshold = dragThreshold

        self.state = SimpleButton.IDLE
        self.block = False
        self.over = False
        self.touchMode = False
        self.touch = None
        self.start = None
        self.cancelHandler = None
        self.endHandler = None
        self.views = {}
        self.stateListener = None

        self.node = Mengine.createNode("Interender")
        self.node.setName(name)

        self.content = Mengine.createNode("Interender")
        self.content.setName(name + "Content")
        self.node.addChild(self.content)

        self.hotspot = Mengine.createNode("HotSpotPolygon")
        self.hotspot.setName(name + "HotSpot")
        self.node.addChild(self.hotspot)

        self.bounds = bounds
        self.slop = slop
        self.polygon = polygon
        self._updateArea()

        self.hotspot.setEventListener(onHandleMouseButtonEvent=self._onMouseButton,
                                      onHandleMouseMove=self._onMouseMove,
                                      onHandleMouseEnter=self._onMouseEnter,
                                      onHandleMouseLeave=self._onMouseLeave,
                                      onHandleMouseOverDestroy=self._onMouseOverDestroy,
                                      onHandleDeactivate=self._onDeactivate)

        parent.addChild(self.node)

    # Parts

    def getName(self):
        return self.name

    def getNode(self):
        return self.node

    def getContent(self):
        """The node to put the button's look in; it moves by pressOffset while the button is pushed."""
        return self.content

    def getHotSpot(self):
        return self.hotspot

    # Area

    def setBounds(self, bounds, slop=None):
        self.bounds = bounds
        if slop is not None:
            self.slop = slop
        self.polygon = None
        self._updateArea()

    def setPolygon(self, polygon):
        """A polygon of (x, y) points in the parent's layout points; None returns to the bounds."""
        self.polygon = polygon
        self._updateArea()

    def _updateArea(self):
        units = self.unitsPerPoint
        if self.polygon is not None:
            points = self.polygon
        else:
            x, y, width, height = self.bounds
            slop = self.slop
            left, top, right, bottom = x - slop, y - slop, x + width + slop, y + height + slop
            points = [(left, top), (right, top), (right, bottom), (left, bottom)]
        self.hotspot.setPolygon([(px * units, py * units) for px, py in points])

    # Look

    def setViews(self, views):
        """Attach nodes for each state and detach the views they replace."""
        views = dict(views)
        newViews = views.values()
        for view in self.views.values():
            if view in newViews:
                continue
            parent = view.getParent()
            if parent == self.content:
                view.removeFromParent()
        self.views = views
        for view in newViews:
            self.content.addChild(view)
        self._updateViews()

    def setStateListener(self, listener):
        """fn(button, state), called after every change of state."""
        self.stateListener = listener

    def _view(self, state):
        while state is not None:
            view = self.views.get(state)
            if view is not None:
                return view
            state = SimpleButton.FALLBACK.get(state)
        return None

    def _updateViews(self):
        shown = self._view(self.state)
        for view in self.views.values():
            if view is shown:
                view.enable()
            else:
                view.disable()

    def _updatePress(self):
        units = self.unitsPerPoint
        if self.state == SimpleButton.PUSH:
            target = (self.pressOffset[0] * units, self.pressOffset[1] * units, 0.0)
        else:
            target = (0.0, 0.0, 0.0)

        self.content.moveStop()
        if self.pressTime > 0.0 and self.content.isActivate() is True:
            affector = self.content.moveTo(self.pressTime, target, "easyOut", None)
            if affector is not None:
                return
        self.content.setLocalPosition(target)

    # State

    def getState(self):
        return self.state

    def isPushed(self):
        return self.state == SimpleButton.PUSH

    def isMouseOver(self):
        return self.hotspot.isMousePickerOver()

    def isBlock(self):
        return self.block

    def setBlock(self, block):
        """A blocked button keeps catching presses, so nothing under it reacts, but does not click."""
        if self.block == block:
            return
        self.block = block
        if block is True:
            if self.touch is not None:
                self._endPress()
                self._setState(SimpleButton.BLOCK)
                Notification.notify(Notificator.onSimpleButtonRelease, self)
                return
            self._setState(SimpleButton.BLOCK)
            return
        self._setState(self._restState())

    def isEnable(self):
        return self.node.isEnable()

    def setEnable(self, enable):
        if enable is True:
            self.node.enable()
        else:
            self.node.disable()

    def _restState(self):
        if self.block is True:
            return SimpleButton.BLOCK
        if self.over is True and self.touchMode is False:
            return SimpleButton.OVER
        return SimpleButton.IDLE

    def _setState(self, state):
        if self.state == state:
            return
        self.state = state
        self._updateViews()
        self._updatePress()
        if self.stateListener is not None:
            self.stateListener(self, state)

    # Press

    def _beginPress(self, touchId, position):
        self.touch = touchId
        self.start = (position.x, position.y)
        # A press can be cancelled by the system (an incoming call, a gesture); the hotspot is not told.
        self.cancelHandler = Mengine.addMouseButtonHandlerCancel(self._onMouseButtonCancel, True)
        self.endHandler = Mengine.addMouseButtonHandlerEnd(self._onMouseButtonEnd, True)

    def _endPress(self):
        self.touch = None
        self.start = None
        if self.cancelHandler is not None:
            Mengine.removeGlobalHandler(self.cancelHandler)
            self.cancelHandler = None
        if self.endHandler is not None:
            Mengine.removeGlobalHandler(self.endHandler)
            self.endHandler = None

    def _releasePress(self):
        """The press ends without a click."""
        if self.touch is None:
            return
        self._endPress()
        self._setState(self._restState())
        Notification.notify(Notificator.onSimpleButtonRelease, self)

    # Hotspot events

    def _onMouseButton(self, context, event):
        handle = self.hotspot.getDefaultHandle()

        if event.button != Mengine.MC_LBUTTON:
            return handle

        self.touchMode = event.isTouch

        if self.block is True:
            return handle

        if event.isCancelled is True:
            if event.touchId == self.touch:
                self._releasePress()
            return handle

        if event.isDown is True:
            if self.touch is None:
                self._beginPress(event.touchId, event.position.world)
                self._setState(SimpleButton.PUSH)
                Notification.notify(Notificator.onSimpleButtonPush, self)
            return handle

        if event.touchId != self.touch:
            return handle

        self._endPress()
        self._setState(self._restState())
        Notification.notify(Notificator.onSimpleButtonClick, self)

        return handle

    def _onMouseMove(self, context, event):
        handle = self.hotspot.getDefaultHandle()

        if self.touch is None or event.touchId != self.touch:
            return handle

        # A finger that slides away starts a scroll or a drag, not a click.
        dx = event.position.world.x - self.start[0]
        dy = event.position.world.y - self.start[1]
        limit = self.dragThreshold * self.unitsPerPoint
        if dx * dx + dy * dy > limit * limit:
            self._releasePress()

        return handle

    def _onMouseButtonCancel(self, event):
        if event.button == Mengine.MC_LBUTTON and event.touchId == self.touch:
            self._releasePress()

    def _onMouseButtonEnd(self, event):
        # The hotspot sees the button event first. A release outside can miss it.
        if event.isDown is False and event.button == Mengine.MC_LBUTTON and event.touchId == self.touch:
            self._leave()

    def _onMouseEnter(self, context, event):
        handle = self.hotspot.getDefaultHandle()

        if self.over is True:
            return handle
        self.over = True

        if self.block is True:
            return handle

        if self.touch is None:
            self._setState(self._restState())
        Notification.notify(Notificator.onSimpleButtonMouseEnter, self)

        return handle

    def _onMouseLeave(self, context, event):
        if self.touch is not None and event.touchId != self.touch:
            return
        self._leave()

    def _onMouseOverDestroy(self):
        self._leave()

    def _onDeactivate(self):
        self.over = False
        if self.touch is not None:
            self._releasePress()
            return
        self._setState(self._restState())

    def _leave(self):
        if self.over is False:
            self._releasePress()
            return
        self.over = False

        if self.block is True:
            return

        if self.touch is not None:
            self._releasePress()
        else:
            self._setState(self._restState())
        Notification.notify(Notificator.onSimpleButtonMouseLeave, self)

    def dispose(self):
        self.stateListener = None
        if self.hotspot is not None:
            self.hotspot.removeEventListener()

        try:
            self._releasePress()
        finally:
            self.views = {}
            if self.content is not None:
                self.content.moveStop()
            if self.node is not None:
                self.node.removeFromParent()
                Mengine.destroyNode(self.node)

            self.hotspot = None
            self.content = None
            self.node = None
