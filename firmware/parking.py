from machine import Pin, PWM, time_pulse_us
import time, os, ubinascii
from config import (
    RATE_PER_MINUTE,
    OVERSTAY_SECONDS,
    NEAR_CM,
    NEAR_READS,
    CLEAR_READS,
    SERVO_PIN,
    ENTRY_PIN,
    EXIT_PINS,
    TRIG_PINS,
    ECHO_PINS,
)


class ParkingController:
    def __init__(self):
        self.servo = PWM(Pin(SERVO_PIN), freq=50)
        self.servo.duty_ns(500000)

        self.entry = Pin(ENTRY_PIN, Pin.IN, Pin.PULL_UP)
        self.exit_buttons = [Pin(p, Pin.IN, Pin.PULL_UP) for p in EXIT_PINS]
        self.trigs = [Pin(p, Pin.OUT, value=0) for p in TRIG_PINS]
        self.echos = [Pin(p, Pin.IN) for p in ECHO_PINS]

        self.slots = [
            dict(
                state='free',
                since=0,
                car='',
                cm=None,
                errors=0,
                sensor_fault=False,
                near=0,
                clear=0,
                intruder=False,
            )
            for _ in range(4)
        ]

        self.start = time.ticks_ms()
        self.gate_until = 0
        self.message = 'Parking ready'
        self.events = []
        self.sessions = 0
        self.revenue = 0
        self.peak = 0
        self.minute_counts = {}
        self.last_receipt = 'No completed stay'

        self.seen = []
        self.acks = []
        self.boot = ubinascii.hexlify(os.urandom(8)).decode()
        self.dirty = True
        self.sequence = 0

        self.previous_buttons = [1] * 5
        self.last_press = [-1000] * 5

        self.event('Parking ready')

    def now(self):
        return time.ticks_diff(time.ticks_ms(), self.start) // 1000

    def event(self, text):
        self.message = text
        self.dirty = True
        self.events.insert(0, dict(at=self.now(), text=text))
        del self.events[12:]
        print(text)

    def fee(self, seconds):
        return ((max(1, seconds) + 59) // 60) * RATE_PER_MINUTE

    def occupied_count(self):
        return sum(1 for s in self.slots if s['state'] == 'occupied')

    def available(self):
        return [i for i, s in enumerate(self.slots) if s['state'] == 'free' and not s['intruder']]

    def open_gate(self):
        self.gate_until = self.now() + 3
        self.servo.duty_ns(1500000)

    def update_gate(self, t, button_values):
        if self.gate_until and t >= self.gate_until and all(button_values):
            self.gate_until = 0
            self.servo.duty_ns(500000)
            self.dirty = True

    def enter_vehicle(self):
        free = self.available()
        if not free:
            self.event('PARKING FULL - entry refused')
            return None
        i = free[0]
        s = self.slots[i]
        t = self.now()
        self.sessions += 1
        s['state'] = 'occupied'
        s['since'] = t
        s['car'] = 'CAR%03d' % self.sessions
        bucket = t // 60
        self.minute_counts[bucket] = self.minute_counts.get(bucket, 0) + 1
        self.peak = max(self.peak, self.occupied_count())
        self.open_gate()
        self.event('%s -> Bay %d OCCUPIED' % (s['car'], i + 1))
        return i

    def exit_vehicle(self, i, expected_car=None):
        if not isinstance(i, int) or i not in range(4):
            return False
        s = self.slots[i]
        if s['state'] != 'occupied':
            self.event('Bay %d is already empty' % (i + 1))
            return False
        if expected_car is not None and expected_car != s['car']:
            self.event('Exit refused: car in bay has changed')
            return False
        cost = self.fee(self.now() - s['since'])
        self.revenue += cost
        self.last_receipt = '%s B%d INR%d' % (s['car'], i + 1, cost)
        s['state'] = 'free'
        s['car'] = ''
        s['since'] = 0
        s['near'] = 0
        self.open_gate()
        self.event('Exit ' + self.last_receipt)
        return True

    def poll_buttons(self, milliseconds):
        values = [self.entry.value()] + [btn.value() for btn in self.exit_buttons]
        actions = []
        for i, value in enumerate(values):
            if value == 0 and self.previous_buttons[i] == 1 and milliseconds - self.last_press[i] >= 60:
                self.last_press[i] = milliseconds
                actions.append(i)
            self.previous_buttons[i] = value

        for i in actions:
            if i:
                self.exit_vehicle(i - 1)
        if 0 in actions:
            self.enter_vehicle()
        return values

    def handle_command(self, c):
        request_id = c.get('id')
        if not isinstance(request_id, str) or not request_id:
            return
        if request_id in self.seen:
            self.dirty = True
            return

        ok = False
        if c.get('boot') != self.boot:
            message_text = 'Parking session changed. Please retry'
        elif c.get('action') == 'enter':
            ok = self.enter_vehicle() is not None
            message_text = self.message
        elif c.get('action') == 'exit':
            raw = c.get('slot')
            if isinstance(raw, int) and raw in range(1, 5) and c.get('car'):
                ok = self.exit_vehicle(raw - 1, c['car'])
                message_text = self.message
            else:
                message_text = 'Invalid exit selection'
        else:
            message_text = 'Unsupported request'

        self.seen.append(request_id)
        del self.seen[:-40]
        self.acks.insert(0, dict(id=request_id, ok=ok, message=message_text))
        del self.acks[20:]
        self.dirty = True

    def track_presence(self, i):
        s = self.slots[i]
        near = s['cm'] is not None and s['cm'] < NEAR_CM
        if near:
            s['near'] += 1
            s['clear'] = 0
        else:
            s['clear'] += 1
            s['near'] = 0

        if s['state'] == 'free' and not s['intruder'] and s['near'] >= NEAR_READS:
            s['intruder'] = True
            self.event('UNAUTHORIZED: vehicle in bay %d' % (i + 1))
        elif s['intruder'] and s['clear'] >= CLEAR_READS:
            s['intruder'] = False
            self.event('Bay %d cleared' % (i + 1))

    def sample_sensor(self, i):
        s = self.slots[i]
        self.trigs[i](0)
        time.sleep_us(2)
        self.trigs[i](1)
        time.sleep_us(10)
        self.trigs[i](0)
        try:
            pulse = time_pulse_us(self.echos[i], 1, 30000)
            if pulse <= 0:
                raise OSError('No echo')
            s['cm'] = round(pulse / 58, 1)
            s['errors'] = 0
            if s['sensor_fault']:
                s['sensor_fault'] = False
                self.event('Bay %d sensor recovered' % (i + 1))
            self.track_presence(i)
        except OSError:
            s['errors'] += 1
            if s['errors'] >= 3 and not s['sensor_fault']:
                s['sensor_fault'] = True
                s['cm'] = None
                self.event('Sensor fault: bay ' + str(i + 1))

    def snapshot(self):
        t = self.now()
        result = []
        for i, s in enumerate(self.slots):
            elapsed = t - s['since'] if s['state'] == 'occupied' else 0
            result.append(
                dict(
                    id=i + 1,
                    state=s['state'],
                    car=s['car'],
                    cm=s['cm'],
                    sensor_fault=s['sensor_fault'],
                    alert=s['intruder'],
                    elapsed=elapsed,
                    fee=self.fee(elapsed) if s['state'] == 'occupied' else 0,
                    overstay=s['state'] == 'occupied' and elapsed >= OVERSTAY_SECONDS,
                )
            )
        free = self.available()
        occupied = self.occupied_count()
        busy = max(self.minute_counts, key=self.minute_counts.get) if self.minute_counts else None
        return dict(
            boot=self.boot,
            uptime=t,
            slots=result,
            free=len(free),
            occupied=occupied,
            alerts=sum(1 for s in self.slots if s['intruder']),
            reserved=0,
            next_free=free[0] + 1 if free else None,
            gate='OPEN' if self.gate_until else 'CLOSED',
            message=self.message,
            events=self.events,
            sessions=self.sessions,
            revenue=self.revenue,
            peak=self.peak,
            busy_minute=busy,
            rate=RATE_PER_MINUTE,
            last_receipt=self.last_receipt,
            version=4,
            acks=self.acks,
            sequence=self.sequence,
        )