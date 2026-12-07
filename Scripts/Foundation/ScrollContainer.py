from Foundation.VirtualAreaHelper import createVirtualArea


class ScrollContainer(object):
    """Scrollable content in the parent's layout coordinates, backed by VirtualArea."""

    def __init__(self, parent, name, bounds, horizontal=False, unitsPerPoint=1.0, dragThreshold=10.0, directionRatio=1.25):
        self.bounds = bounds
        self.horizontal = horizontal
        self.unitsPerPoint = unitsPerPoint
        self.enabled = False
        self.elastic = False
        self.length = bounds[2 if horizontal else 3]
        self.limit = 0.0

        mode = "horizontal" if horizontal else "vertical"
        self.area = createVirtualArea(name + "Input", enable_scale=False, dragging_mode=mode, allow_out_of_bounds=False,
                                      drag_start_threshold=dragThreshold * unitsPerPoint, drag_inverted=False)
        self.area.setVirtualAreaDragDirectionRatio(directionRatio)
        self.area.setVirtualAreaDefaultHandle(False)

        x, y, width, height = bounds
        begin = (x * unitsPerPoint, y * unitsPerPoint)
        end = ((x + width) * unitsPerPoint, (y + height) * unitsPerPoint)
        self.area.setVirtualAreaViewport(Mengine.Viewport(begin, end))
        # A clipped viewport keeps its projection when a parent page slides past the screen edge.
        self.area.getVirtualAreaRenderViewportNode().setClampViewport(False)

        # VirtualArea drives input and inertia. Content uses the parent's camera so enclosing scissors
        # still apply when a menu or a page moves.
        self.clip = Mengine.createLayer("Layer2D", name, None)
        parent.addChild(self.clip)
        self.clip.setClipViewport((begin, end))
        content = Mengine.createNode("Interender")
        content.setName(name + "Content")
        self.clip.addChild(content)
        self.content = content
        self.area.setVirtualAreaEventListener(onDrag=lambda position, percent: content.setLocalPosition((position.x, position.y, 0.0)))
        self.setContentLength(self.length, 0.0)
        parent.addChild(self.area)

    def setEnabled(self, enabled):
        if self.enabled == enabled:
            return
        self.enabled = enabled
        self._updateLock()

    def setElastic(self, elastic):
        if self.elastic == elastic:
            return
        self.elastic = elastic
        self.area.setVirtualAreaAllowOutOfBounds(elastic)
        self._updateLock()

    def _updateLock(self):
        self.area.setVirtualAreaScrollLocked(not self.enabled or (self.limit == 0.0 and not self.elastic))

    def setContentLength(self, length, offset=None):
        if offset is None:
            offset = self.getOffset()
        self.limit = max(0.0, length - self.length)
        x, y, width, height = self.bounds
        if self.horizontal:
            width += self.limit
        else:
            height += self.limit
        units = self.unitsPerPoint
        self.area.setVirtualAreaContentSize(x * units, y * units, (x + width) * units, (y + height) * units)
        self._updateLock()
        self.scrollTo(offset)

    def getOffset(self):
        position = self.area.getVirtualAreaPosition()
        return -(position.x if self.horizontal else position.y) / self.unitsPerPoint

    def getVelocity(self):
        velocity = self.area.getVirtualAreaVelocity()
        return abs(velocity.x if self.horizontal else velocity.y) * 1000.0 / self.unitsPerPoint

    def isDragging(self):
        return self.area.isVirtualAreaDragging()

    def scrollTo(self, offset):
        position = -self._clamp(offset) * self.unitsPerPoint
        self.area.setVirtualAreaPosition((position, 0.0) if self.horizontal else (0.0, position))

    def _clamp(self, offset):
        return max(0.0, min(self.limit, offset))

    def wheel(self, scroll, step):
        if not self.enabled or not self.limit or self.isDragging() or scroll.phase == Mengine.IGP_CANCEL:
            return False
        if scroll.unit == Mengine.ISU_SCREEN:
            start = Mengine.screenToWorldPoint(None, None, None, (0.0, 0.0))
            end = Mengine.screenToWorldPoint(None, None, None, (scroll.delta.x, scroll.delta.y))
            dx, dy = end.x - start.x, end.y - start.y
            distance = (dx if self.horizontal and abs(dx) >= abs(dy) else dy) / self.unitsPerPoint
        else:
            distance = (scroll.delta.x if self.horizontal and scroll.delta.x else -scroll.steps) * step
        if not distance:
            return False
        self.scrollTo(self.getOffset() + distance)
        return True

    def getThumb(self, trackLength, minimum=0.0):
        limit = float(self.limit)
        if not limit:
            return trackLength, 0.0
        length = min(trackLength, max(minimum, trackLength * self.length / (self.length + limit)))
        position = (trackLength - length) * self._clamp(self.getOffset()) / limit
        return length, position

    def clipBounds(self, bounds, offset):
        x, y, width, height = bounds
        left, top, viewWidth, viewHeight = self.bounds
        if self.horizontal:
            x -= offset
        else:
            y -= offset
        right, bottom = min(left + viewWidth, x + width), min(top + viewHeight, y + height)
        x, y = max(left, x), max(top, y)
        if right <= x or bottom <= y:
            return None
        return x, y, right - x, bottom - y
