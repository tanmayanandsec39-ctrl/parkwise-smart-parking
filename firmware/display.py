from machine import Pin, SPI
import time, struct, framebuf
from config import (
    QR_DATA,
    TFT_SCK_PIN,
    TFT_MOSI_PIN,
    TFT_CS_PIN,
    TFT_DC_PIN,
    TFT_RST_PIN,
)


class TFT:
    def __init__(self):
        self.spi = SPI(2, baudrate=40000000, sck=Pin(TFT_SCK_PIN), mosi=Pin(TFT_MOSI_PIN))
        self.cs = Pin(TFT_CS_PIN, Pin.OUT)
        self.dc = Pin(TFT_DC_PIN, Pin.OUT)
        self.rst = Pin(TFT_RST_PIN, Pin.OUT)

        self.cs(1)
        self.rst(0)
        time.sleep_ms(20)
        self.rst(1)
        time.sleep_ms(120)

        init_cmds = [
            (0x01, b''), (0x28, b''), (0xCF, b'\x00\xc1\x30'),
            (0xED, b'\x64\x03\x12\x81'), (0xE8, b'\x85\x00\x78'),
            (0xCB, b'\x39\x2c\x00\x34\x02'), (0xF7, b'\x20'),
            (0xEA, b'\x00\x00'), (0xC0, b'\x23'), (0xC1, b'\x10'),
            (0xC5, b'\x3e\x28'), (0xC7, b'\x86'), (0x36, b'\x28'),
            (0x3A, b'\x55'), (0xB1, b'\x00\x18'), (0xB6, b'\x08\x82\x27'),
            (0x11, b''),
        ]
        for cmd, data in init_cmds:
            self.cmd(cmd, data)
            if cmd in (0x01, 0x11):
                time.sleep_ms(150)

        self.cmd(0x29)
        self.rect(0, 0, 320, 240, 0x0841)

    def cmd(self, c, data=b''):
        self.cs(0)
        self.dc(0)
        self.spi.write(bytes([c]))
        if data:
            self.dc(1)
            self.spi.write(data)
        self.cs(1)

    def window(self, x, y, w, h):
        self.cmd(0x2A, struct.pack('>HH', x, x + w - 1))
        self.cmd(0x2B, struct.pack('>HH', y, y + h - 1))
        self.cmd(0x2C)
        self.cs(0)
        self.dc(1)

    def rect(self, x, y, w, h, c):
        self.window(x, y, w, h)
        line = bytes([c >> 8, c & 255]) * w
        for _ in range(h):
            self.spi.write(line)
        self.cs(1)

    def text(self, s, x, y, c=0xFFFF, bg=0x0841):
        s = str(s)
        w = len(s) * 8
        if not w:
            return
        swap = lambda n: ((n & 255) << 8) | (n >> 8)
        buf = bytearray(w * 16)
        fb = framebuf.FrameBuffer(buf, w, 8, framebuf.RGB565)
        fb.fill(swap(bg))
        fb.text(s, 0, 0, swap(c))
        self.window(x, y, w, 8)
        self.spi.write(buf)
        self.cs(1)

    def qr(self):
        n = len(QR_DATA)
        if not n:
            return
        scale = min(3, 148 // (n + 8))
        size = (n + 8) * scale
        x = 164 + (148 - size) // 2
        y = 52
        self.window(x, y, size, size)
        white = b'\xff\xff' * size
        for _ in range(4 * scale):
            self.spi.write(white)
        for row in QR_DATA:
            line = b'\xff\xff' * (4 * scale)
            for value in row:
                line += (b'\x00\x00' if value == '1' else b'\xff\xff') * scale
            line += b'\xff\xff' * (4 * scale)
            for _ in range(scale):
                self.spi.write(line)
        for _ in range(4 * scale):
            self.spi.write(white)
        self.cs(1)


class DisplayUI:
    def __init__(self):
        self.tft = TFT()
        self.cache = {}
        self.tft.text('PARKWISE', 8, 10, 0x07FF)
        self.tft.qr()

    def line(self, key, text, x, y, width, color=0xFFFF):
        text = str(text)[: width // 8]
        value = (text, color)
        if self.cache.get(key) == value:
            return
        self.cache[key] = value
        self.tft.rect(x, y, width, 8, 0x0841)
        self.tft.text(text, x, y, color)

    def render(self, data, net_online):
        if data['alerts']:
            title, color = 'CHECK BAY', 0xFFE0
        elif data['free']:
            title, color = 'FREE %d/4' % data['free'], 0x07E0
        else:
            title, color = 'PARKING FULL', 0xF800

        self.line('summary', '%s GATE %s' % (title, data['gate']), 8, 30, 304, color)
        self.line(
            'network',
            'ONLINE' if net_online else 'OFFLINE',
            248,
            10,
            64,
            0x07E0 if net_online else 0xF800,
        )

        for i, s in enumerate(data['slots']):
            y = 56 + i * 32
            occupied = s['state'] == 'occupied'
            if s['alert']:
                label, color = 'UNAUTH', 0xFFE0
            elif occupied:
                label, color = 'OCCUPIED', 0xF800
            else:
                label, color = 'FREE', 0x07E0

            self.line('state' + str(i), '%d %s' % (i + 1, label), 8, y, 152, color)

            if occupied:
                detail = '%s INR%d' % (s['car'], s['fee'])
            elif s['alert']:
                detail = 'VEHICLE DETECTED'
            elif s['sensor_fault']:
                detail = 'SENSOR FAULT'
            else:
                detail = 'AVAILABLE'
            self.line('car' + str(i), detail, 8, y + 11, 152)

            time_detail = (
                ('%ds%s' % (s['elapsed'], ' OVERSTAY' if s['overstay'] else ''))
                if occupied
                else ''
            )
            self.line(
                'time' + str(i),
                time_detail,
                8,
                y + 21,
                152,
                0xFFE0 if s['overstay'] else 0x8410,
            )

        self.line('scan', 'SCAN FOR MOBILE', 164, 190, 148, 0x07FF)
        self.line('stats', 'Visits %d  INR%d' % (data['sessions'], data['revenue']), 8, 194, 152)
        self.line('next', 'Next bay: %s' % (data['next_free'] or 'FULL'), 8, 207, 152)
        self.line('event', data['message'], 4, 226, 312, 0xFFE0)