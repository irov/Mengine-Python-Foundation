class InsertionGap(object):
    """Animate a gap between equally spaced items, including mid-drag retargeting."""

    def __init__(self, count, slot, opened, step, frequency):
        self.count = count
        self.step = step
        self.frequency = frequency
        self.target_slot = slot
        self.target_opening = float(opened)
        self.slot = float(slot)
        self.opening = self.target_opening
        self.slot_speed = 0.0
        self.opening_speed = 0.0

    def aim(self, slot, opening, motion):
        slot = max(0.0, min(self.count, slot))
        # A small band at each boundary keeps a resting pointer in the same slot.
        if abs(slot - self.target_slot) > 0.55:
            self.target_slot = int(slot + 0.5)
        self.target_opening = Mengine.smoothstep(opening)
        if not motion or self.opening == 0.0:
            self.slot, self.slot_speed = float(self.target_slot), 0.0
        if not motion:
            self.opening, self.opening_speed = self.target_opening, 0.0

    def tick(self, seconds):
        previous = self.slot, self.opening
        decay = Mengine.expf(-self.frequency * seconds)
        self.slot, self.slot_speed = self._advance(self.slot, self.slot_speed, self.target_slot, seconds, decay)
        self.opening, self.opening_speed = self._advance(self.opening, self.opening_speed, self.target_opening, seconds, decay)
        return previous != (self.slot, self.opening)

    def _advance(self, value, speed, target, seconds, decay):
        # A critically damped step preserves velocity when the pointer changes the target.
        distance = value - target
        push = speed + self.frequency * distance
        distance = (distance + push * seconds) * decay
        speed = (speed - self.frequency * push * seconds) * decay
        if abs(distance) < 0.001 and abs(speed) < 0.02:
            return float(target), 0.0
        return target + distance, speed

    def shift(self, index):
        opening = max(0.0, min(1.0, self.opening))
        fraction = Mengine.smoothstep(index + 1 - self.slot)
        return self.step * opening * fraction
