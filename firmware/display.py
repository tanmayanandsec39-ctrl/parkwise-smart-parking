# ParkWise - ILI9341 TFT, 320 x 240 landscape.
# Standalone display driver. No extra Wokwi Python files required.
from machine import Pin, SPI
import time, struct, framebuf
from config import BAY_COUNT

# GPIO21 and GPIO22 are reclaimed from the old I2C LCD.
# All other parking-system pins remain unchanged.
TFT_SCK = 22
TFT_MOSI = 21
TFT_CS = 2
TFT_DC = 12
DASHBOARD_URL = 'https://tanmayanandsec39-ctrl.github.io/parkwise-smart-parking/'
QR_DATA = (
    '1111111001001001011001001111001111111',
    '1000001000111001010101011111101000001',
    '1011101001001011011110011001101011101',
    '1011101001100101101000110011001011101',
    '1011101000011101000001011011101011101',
    '1000001010000101000110101011101000001',
    '1111111010101010101010101010101111111',
    '0000000001100000011010110011100000000',
    '1001011010011111111010001110010100000',
    '0001010101110101111101011100111000001',
    '1011111110010011000101011110111011111',
    '0010010101111110101111111101000000000',
    '1111101101000001110001010100111100011',
    '1101110010101100000111000100011100101',
    '1000001001110000100010110000011110101',
    '1100100100101101000101100111000010001',
    '0111101010010100100010000001011101100',
    '0111110110000011000101100010111011111',
    '0010101001110100011110000100101101111',
    '0110010001110001110111110001100000110',
    '1111111110100110001101010110001011010',
    '1011110001001000110010100000111101011',
    '0000001100011110101101100000101000011',
    '0001100100111000101000010111001000001',
    '1111001111100101101000001100011101001',
    '0010000011010111001001111000001101111',
    '1001111100010011100011101010000101001',
    '0110010101111000110101001101111010001',
    '1110111101001011010111111001111110110',
    '0000000010101000010001011101100011011',
    '1111111001111000010010100101101011011',
    '1000001011101000000111011010100011100',
    '1011101001100111010100111100111111011',
    '1011101011100001000110110100000110001',
    '1011101001000110101010100011100111001',
    '1000001000101001001001011101110101000',
    '1111111010110010110111111100101000011',
)

BG = 0x0841
WHITE = 0xFFFF
CYAN = 0x07FF
GREEN = 0x07E0
RED = 0xF800

class TFT:
    def __init__(self):
        self.cs = Pin(TFT_CS, Pin.OUT, value=1)
        self.dc = Pin(TFT_DC, Pin.OUT, value=0)
        self.spi = SPI(2, baudrate=20000000, polarity=0, phase=0,
                       sck=Pin(TFT_SCK), mosi=Pin(TFT_MOSI), miso=None)
        time.sleep_ms(120)
        # Software reset: RST pin is not simulated by Wokwi.
        for cmd, data in ((0x01,b''),(0x28,b''),
                (0xCF,b'\x00\xc1\x30'),(0xED,b'\x64\x03\x12\x81'),
                (0xE8,b'\x85\x00\x78'),(0xCB,b'\x39\x2c\x00\x34\x02'),
                (0xF7,b'\x20'),(0xEA,b'\x00\x00'),(0xC0,b'\x23'),
                (0xC1,b'\x10'),(0xC5,b'\x3e\x28'),(0xC7,b'\x86'),
                (0x36,b'\x28'),(0x3A,b'\x55'),(0xB1,b'\x00\x18'),
                (0xB6,b'\x08\x82\x27'),(0x11,b'')):
            self.cmd(cmd, data)
            if cmd in (0x01, 0x11):
                time.sleep_ms(150)
        self.cmd(0x29)
        self.rect(0, 0, 320, 240, BG)

    def cmd(self, command, data=b''):
        self.cs(0)
        self.dc(0)
        self.spi.write(bytes([command]))
        if data:
            self.dc(1)
            self.spi.write(data)
        self.cs(1)

    def window(self, x, y, w, h):
        self.cmd(0x2A, struct.pack('>HH', x, x+w-1))
        self.cmd(0x2B, struct.pack('>HH', y, y+h-1))
        self.cs(0)
        self.dc(0)
        self.spi.write(b'\x2c')
        self.dc(1)

    def rect(self, x, y, w, h, color):
        self.window(x, y, w, h)
        line = bytes([color >> 8, color & 255]) * w
        for _ in range(h):
            self.spi.write(line)
        self.cs(1)

    def text(self, text, x, y, color=WHITE, scale=1):
        # MicroPython built-in 8x8 font, with integer scaling.
        text = str(text)
        w = len(text)*8
        if not w:
            return
        buf = bytearray(w)
        fb = framebuf.FrameBuffer(buf, w, 8, framebuf.MONO_HLSB)
        fb.text(text, 0, 0, 1)
        fg = bytes([color >> 8, color & 255])*scale
        bg = bytes([BG >> 8, BG & 255])*scale
        self.window(x, y, w*scale, 8*scale)
        for yy in range(8):
            row = b''.join(fg if fb.pixel(xx, yy) else bg for xx in range(w))
            for _ in range(scale):
                self.spi.write(row)
        self.cs(1)

    def qr(self):
        n = len(QR_DATA)
        scale = 148 // (n+8)
        size = (n+8)*scale
        x = 164+(148-size)//2
        y = 51+(148-size)//2
        white = b'\xff\xff'
        black = b'\x00\x00'
        margin = white*(4*scale)
        self.window(x, y, size, size)
        for _ in range(4*scale):
            self.spi.write(white*size)
        for bits in QR_DATA:
            line = margin+b''.join((black if bit=='1' else white)*scale
                                    for bit in bits)+margin
            for _ in range(scale):
                self.spi.write(line)
        for _ in range(4*scale):
            self.spi.write(white*size)
        self.cs(1)

class DisplayUI:
    def __init__(self):
        self.tft = TFT()
        self.previous = None
        self.tft.text('PARKWISE', 8, 10, CYAN, 2)
        self.tft.rect(8, 36, 304, 1, CYAN)
        self.tft.text('TOTAL FREE BAYS', 8, 65, WHITE)
        self.tft.text('SCAN FOR DASHBOARD', 168, 211, CYAN)
        self.tft.qr()

    def render(self, snapshot, net=False):
        # Same interface as the current main.py; no controller changes.
        free = snapshot['free']
        if free == self.previous:
            return
        self.tft.rect(8, 88, 150, 90, BG)
        color = GREEN if free else RED
        self.tft.text(str(free), 8, 90, color, 5)
        self.tft.text('/ '+str(BAY_COUNT), 8, 143, WHITE, 2)
        self.tft.text('AVAILABLE' if free else 'PARKING FULL', 8, 170, color)
        self.previous = free
