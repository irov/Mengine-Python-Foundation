"""Shapes and pictures drawn with the engine's Graphics node, in layout points.

    draw = Drawing(unitsPerPoint=3.0)
    picture = Mengine.getResourceReference("PlacePhoto")
    draw.rect(parent, 20, 40, 120, 48, (1.0, 0.8, 0.2), radius=14, stroke=(0.1, 0.2, 0.4), line=2)
    draw.circle(parent, 180, 300, 32, (0.25, 0.7, 0.95))
    draw.roundPhoto(parent, picture, 180, 300, 32, ring=(1.0, 1.0, 1.0), ringWidth=3)
    draw.roundedPicture(parent, picture, 20, 120, 320, 200, 24)

Colours are (r, g, b[, a]) tuples with channels from 0 to 1. Every filled shape gets an
antialiased edge of one screen pixel: a narrower edge is lost in scaling and a moving shape steps
from pixel to pixel against smooth photos and text.
"""

WHITE = (1.0, 1.0, 1.0, 1.0)


class Drawing(object):
    """Drawing in one coordinate system: unitsPerPoint turns layout points into scene units.

    fill* and stroke* add to a Graphics node the caller already has (several shapes in one node,
    one draw call); rect, circle, polygon and path make a node of their own.
    Picture methods take a ResourceImage.
    """

    def __init__(self, unitsPerPoint=1.0, edgeMin=0.6, edgeMax=3.0):
        self.unitsPerPoint = unitsPerPoint
        self.edgeMin = edgeMin
        self.edgeMax = edgeMax
        self.edge = None

    # Screen

    def screenScale(self):
        """Screen pixels per scene unit."""
        window = Mengine.getCurrentResolution()
        content = Mengine.getContentResolution()
        windowWidth = window.getWidthF()
        windowHeight = window.getHeightF()
        contentWidth = content.getWidthF()
        contentHeight = content.getHeightF()
        return min(windowWidth / contentWidth, windowHeight / contentHeight)

    def softEdge(self):
        """One screen pixel in scene units, kept between edgeMin and edgeMax."""
        if self.edge is None:
            self.edge = max(self.edgeMin, min(self.edgeMax, 1.0 / self.screenScale()))
        return self.edge

    def refresh(self):
        """Measure the screen again, after the window or the content resolution changed."""
        self.edge = None

    # Units

    def units(self, value):
        return value * self.unitsPerPoint

    def point(self, x, y):
        return (x * self.unitsPerPoint, y * self.unitsPerPoint)

    def outline(self, points, closed=True):
        """Points in scene units without repeated neighbours, which Graphics does not accept."""
        units = self.unitsPerPoint
        result = []
        for x, y in points:
            x, y = x * units, y * units
            if not result or abs(result[-1][0] - x) + abs(result[-1][1] - y) > 0.01:
                result.append((x, y))
        if closed and len(result) > 1 and abs(result[-1][0] - result[0][0]) + abs(result[-1][1] - result[0][1]) <= 0.01:
            result.pop()
        return result

    # Nodes

    def graphics(self, parent=None):
        """A Graphics node with soft fills and round caps and joins."""
        g = Mengine.createNode("Graphics")
        self.softFill(g)
        g.setLineCap(Mengine.GRAPHICS_LINE_CAP_ROUND)
        g.setLineJoin(Mengine.GRAPHICS_LINE_JOIN_ROUND)
        if parent is not None:
            parent.addChild(g)
        return g

    def softFill(self, g):
        """Fills that follow are edged by the line penumbra: one screen pixel."""
        edge = self.softEdge()
        g.setLineWidth(edge * 2.0)
        g.setLineSoft(edge)

    def pen(self, g, width):
        """Strokes of width points that follow get the soft pixel outside, so a line keeps its weight."""
        width = width * self.unitsPerPoint
        edge = min(self.softEdge(), width)
        g.setLineWidth(width + edge)
        g.setLineSoft(edge)

    # Fills

    def fillRect(self, g, x, y, width, height, fill, radius=0.0):
        self.softFill(g)
        g.setLineColor(fill)
        g.beginFill()
        radius = max(0.0, min(radius, width * 0.5, height * 0.5))
        if radius > 0.0:
            g.drawRoundedRect(self.point(x, y), self.units(width), self.units(height), self.units(radius))
        else:
            g.drawRect(self.point(x, y), self.units(width), self.units(height))
        g.endFill()

    def fillCircle(self, g, x, y, radius, fill):
        self.softFill(g)
        g.setLineColor(fill)
        g.beginFill()
        g.drawCircle(self.point(x, y), self.units(radius))
        g.endFill()

    def fillEllipse(self, g, x, y, radiusX, radiusY, fill):
        self.softFill(g)
        g.setLineColor(fill)
        g.beginFill()
        g.drawEllipse(self.point(x, y), self.units(radiusX), self.units(radiusY))
        g.endFill()

    def fillPolygon(self, g, points, fill):
        points = self.outline(points)
        if len(points) < 3:
            return
        self.softFill(g)
        g.setLineColor(fill)
        g.beginFill()
        g.drawPolyline(points, True)
        g.endFill()

    def linearGradient(self, g, start, end, stops):
        """Fills that follow blend the (offset, colour) stops from start to end, in points.
        clearGradient ends it. False if the engine refused the stops."""
        stops = [Mengine.GraphicsGradientStop(offset, value) for offset, value in stops]
        return g.setLinearGradient(self.point(*start), self.point(*end), stops)

    def radialGradient(self, g, center, radius, stops):
        stops = [Mengine.GraphicsGradientStop(offset, value) for offset, value in stops]
        return g.setRadialGradient(self.point(*center), self.units(radius), stops)

    def clearGradient(self, g):
        g.clearFillGradient()

    # Strokes

    def strokeRect(self, g, x, y, width, height, stroke, line, radius=0.0):
        self.pen(g, line)
        g.setLineColor(stroke)
        radius = max(0.0, min(radius, width * 0.5, height * 0.5))
        if radius > 0.0:
            g.drawRoundedRect(self.point(x, y), self.units(width), self.units(height), self.units(radius))
        else:
            g.drawRect(self.point(x, y), self.units(width), self.units(height))

    def strokeCircle(self, g, x, y, radius, stroke, line):
        self.pen(g, line)
        g.setLineColor(stroke)
        g.drawCircle(self.point(x, y), self.units(radius))

    def strokeLine(self, g, points, stroke, line, closed=False):
        points = self.outline(points, closed)
        if len(points) < 2:
            return
        self.pen(g, line)
        g.setLineColor(stroke)
        g.drawPolyline(points, closed)

    def dash(self, g, dash, gap, offset=0.0):
        """Strokes that follow are dashed: dash and gap in points. clearDash ends it."""
        g.setLineDash([self.units(dash), self.units(gap)], self.units(offset))

    def clearDash(self, g):
        g.clearLineDash()

    # Shapes as nodes

    def rect(self, parent, x, y, width, height, fill, radius=0.0, stroke=None, line=0.0):
        g = self.graphics(parent)
        self.paintRect(g, x, y, width, height, fill, radius, stroke, line)
        return g

    def paintRect(self, g, x, y, width, height, fill, radius=0.0, stroke=None, line=0.0):
        """Redraws the node as one rectangle: for a rectangle that changes size or colour."""
        g.clear()
        if fill is not None:
            self.fillRect(g, x, y, width, height, fill, radius)
        if stroke is not None and line:
            self.strokeRect(g, x, y, width, height, stroke, line, radius)

    def circle(self, parent, x, y, radius, fill, stroke=None, line=0.0):
        g = self.graphics(parent)
        if fill is not None:
            self.fillCircle(g, x, y, radius, fill)
        if stroke is not None and line:
            self.strokeCircle(g, x, y, radius, stroke, line)
        return g

    def polygon(self, parent, points, fill, stroke=None, line=0.0):
        g = self.graphics(parent)
        self.paintPolygon(g, points, fill, stroke, line)
        return g

    def paintPolygon(self, g, points, fill, stroke=None, line=0.0):
        g.clear()
        if fill is not None:
            self.fillPolygon(g, points, fill)
        if stroke is not None and line:
            self.strokeLine(g, points, stroke, line, True)

    def path(self, parent, points, stroke, line, closed=False, dash=None):
        """A line through the points; dash is (dash, gap) in points."""
        g = self.graphics(parent)
        if dash is not None:
            self.dash(g, dash[0], dash[1])
        self.strokeLine(g, points, stroke, line, closed)
        return g

    # Pictures

    def image(self, parent, image, x, y, width, height, cover=True, tint=None, material=None):
        """A picture in a rectangle. With cover it fills the rectangle from its centre and the rest is
        cut off; without, it is stretched. A quad, cheaper than a Graphics fill."""
        surface = Mengine.createSurface("SurfaceImage")
        surface.setResourceImage(image)
        if material is not None:
            surface.setMaterialName(material)
        quad = Mengine.createNode("ShapeQuadFlex")
        quad.setSurface(surface)
        quad.setCustomSize((self.units(width), self.units(height)))
        if cover is True:
            uv = image.getCoverUV(float(width) / height)
            quad.setUV(((uv.x, uv.y), (uv.z, uv.y), (uv.z, uv.w), (uv.x, uv.w)))
        quad.setLocalPosition((self.units(x), self.units(y), 0.0))
        if tint is not None:
            render = quad.getRender()
            render.setLocalColor(tint)
        if parent is not None:
            parent.addChild(quad)
        return quad

    def framedPicture(self, parent, image, frame, tint=WHITE):
        """A picture cut to the polygon frame (points), filling the frame's bounds from its centre.
        The tint colours the picture through the shape, so it can be dimmed or tinted later through
        the node's colour as well."""
        g = self.graphics(parent)
        points = self.outline(frame)
        if len(points) < 3:
            return g

        bounds = Mengine.getPolygonBounds(points)
        width = bounds.maximum.x - bounds.minimum.x
        height = bounds.maximum.y - bounds.minimum.y
        if width <= 0.0 or height <= 0.0:
            return g

        uv = image.getCoverUV(width / height)
        g.setResourceImage(image)
        g.setUVRect(uv)
        g.setLineColor(tint)
        g.beginFill()
        g.drawPolyline(points, True)
        g.endFill()
        return g

    def roundedPicture(self, parent, image, x, y, width, height, radius, tint=WHITE):
        """A centred picture in a rounded rectangle, in layout points."""
        g = self.graphics(parent)
        if width <= 0.0 or height <= 0.0:
            return g

        uv = image.getCoverUV(float(width) / height)
        g.setResourceImage(image)
        g.setUVRect(uv)
        self.fillRect(g, x, y, width, height, tint, radius)
        return g

    def roundPicture(self, parent, image, x, y, radius, tint=WHITE):
        """A picture cut to a circle around (x, y): the middle square of the image."""
        uv = image.getCoverUV(1.0)
        g = self.graphics(parent)
        g.setResourceImage(image)
        g.setUVRect(uv)
        self.fillCircle(g, x, y, radius, tint)
        return g

    def roundPhoto(self, parent, image, x, y, radius, ring=None, ringWidth=0.0, parts=None):
        """A round photo with an optional ring around it, in a node at (x, y).

        The ring is drawn white and coloured through its node, so its colour can change or fade
        without redrawing. With parts, the ring and the picture nodes come back in it."""
        node = Mengine.createNode("Interender")
        node.setName("RoundPhoto")
        node.setLocalPosition((self.units(x), self.units(y), 0.0))
        rim = None
        if ring is not None and ringWidth > 0.0:
            rim = self.graphics(node)
            self.fillCircle(rim, 0.0, 0.0, radius + ringWidth, WHITE)
            render = rim.getRender()
            render.setLocalColor(ring)
        picture = self.roundPicture(node, image, 0.0, 0.0, radius)
        if parts is not None:
            parts["ring"] = rim
            parts["picture"] = picture
        if parent is not None:
            parent.addChild(node)
        return node
