from machine import Pin, PWM, time_pulse_us
import time
from config import *


class ParkingController:
    def __init__(self):
        self.start = time.ticks_ms()
        self.slots = [dict(bay=i+1, state='free', since=None,
                           distance_cm=None, sensor_fault=False, intruder=False)
                      for i in range(BAY_COUNT)]
        self.sequence = 0
        self.dirty = True
        self.last_event = 'All bays free'
        self.gate_until = None
        self.gate_open = False
        self.servo = PWM(Pin(SERVO_PIN), freq=50)
        self._gate(False)

        self.trig_data = Pin(TRIG_DATA, Pin.OUT, value=0)
        self.trig_clock = Pin(TRIG_CLOCK, Pin.OUT, value=0)
        self.trig_latch = Pin(TRIG_LATCH, Pin.OUT, value=0)
        self._triggers(0)
        self.echo = [Pin(p, Pin.IN) for p in ECHO_PINS]
        self.button_load = Pin(BUTTON_LOAD, Pin.OUT, value=1)
        self.button_clock = Pin(BUTTON_CLOCK, Pin.OUT, value=0)
        self.button_data = Pin(BUTTON_DATA, Pin.IN)
        self.raw = self._read_buttons()
        self.stable = self.raw[:]
        self.changed_at = [0] * (BAY_COUNT + 1)

    def now(self):
        return time.ticks_diff(time.ticks_ms(), self.start) // 1000

    def event(self, message):
        self.last_event = message
        self.dirty = True
        print(message)

    def _gate(self, opened):
        self.servo.duty_u16(4915 if opened else 1638)  # 1.5ms / 0.5ms
        self.gate_open = opened

    def _open_gate(self, t):
        self._gate(True)
        self.gate_until = t + GATE_OPEN_SECONDS
        self.dirty = True

    def _triggers(self, mask):
        # MSB first: bits 0..7 are Q0..Q7 on the first register.
        self.trig_latch.value(0)
        for i in range(15, -1, -1):
            self.trig_data.value((mask >> i) & 1)
            self.trig_clock.value(1)
            self.trig_clock.value(0)
        self.trig_latch.value(1)

    def _read_buttons(self):
        self.button_load.value(0)
        time.sleep_us(5)
        self.button_load.value(1)
        mask = 0
        for _ in range(16):
            mask = (mask << 1) | self.button_data.value()
            self.button_clock.value(1)
            self.button_clock.value(0)
        return [(mask >> i) & 1 for i in range(BAY_COUNT + 1)]

    def poll_buttons(self, milliseconds):
        values = self._read_buttons()
        pressed = [False] * (BAY_COUNT + 1)
        for i, value in enumerate(values):
            if value != self.raw[i]:
                self.raw[i] = value
                self.changed_at[i] = milliseconds
            if (value != self.stable[i] and
                    milliseconds - self.changed_at[i] >= DEBOUNCE_MS):
                self.stable[i] = value
                pressed[i] = bool(value)  # one event per press
        return pressed

    def enter(self, t=None):
        if t is None:
            t = self.now()
        for s in self.slots:
            if s['state'] == 'free' and not s['intruder'] and not s['sensor_fault']:
                s['state'] = 'occupied'
                s['since'] = t
                self._open_gate(t)
                self.event('Entry: Bay %d allocated' % s['bay'])
                return s['bay']
        self.event('Entry denied: no usable free bay')
        return None

    def exit(self, bay, t=None):
        if not isinstance(bay, int) or not 1 <= bay <= BAY_COUNT:
            return False
        if t is None:
            t = self.now()
        s = self.slots[bay - 1]
        if s['state'] != 'occupied':
            return False
        s['state'] = 'free'
        s['since'] = None
        # Sensor monitoring can flag an object still physically present.
        s['intruder'] = (s['distance_cm'] is not None and
                         s['distance_cm'] < DISTANCE_THRESHOLD_CM)
        self._open_gate(t)
        self.event('Exit: Bay %d released' % bay)
        return True

    def update_gate(self, t, button_values):
        if self.gate_until is not None and t >= self.gate_until:
            self._gate(False)
            self.gate_until = None
            self.dirty = True
        # Process departures before arrivals if buttons are pressed together.
        for i in range(1, BAY_COUNT + 1):
            if button_values[i]:
                self.exit(i, t)
        if button_values[0]:
            self.enter(t)

    def sample_sensor(self, index):
        s = self.slots[index]
        before = (s['sensor_fault'], s['intruder'])
        self._triggers(1 << index)
        time.sleep_us(12)
        self._triggers(0)
        pulse = time_pulse_us(self.echo[index], 1, 30000)
        if pulse < 0:
            s['sensor_fault'] = True
            s['distance_cm'] = None
        else:
            s['sensor_fault'] = False
            s['distance_cm'] = round(pulse / 58, 1)
            s['intruder'] = (s['state'] == 'free' and
                             s['distance_cm'] < DISTANCE_THRESHOLD_CM)
        if before != (s['sensor_fault'], s['intruder']):
            self.event('Bay %d sensor status changed' % (index + 1))

    def handle_command(self, cmd):
        if not isinstance(cmd, dict):
            return
        action = cmd.get('action', cmd.get('command', ''))
        if action == 'entry' or action == 'enter':
            self.enter()
        elif action == 'exit':
            try:
                self.exit(int(cmd.get('bay', cmd.get('slot'))))
            except (TypeError, ValueError):
                pass

    def snapshot(self):
        occupied = sum(1 for s in self.slots if s['state'] == 'occupied')
        free = BAY_COUNT - occupied
        return dict(total=BAY_COUNT, free=free, occupied=occupied,
                    available=sum(1 for s in self.slots if s['state'] == 'free'
                                  and not s['sensor_fault'] and not s['intruder']),
                    slots=self.slots, gate_open=self.gate_open,
                    sequence=self.sequence, event=self.last_event)
