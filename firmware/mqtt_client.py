import socket, select, struct, json, os, ubinascii
from config import BROKER, TOPIC


class MQTT:
    def __init__(self):
        self.s = None
        self.rx = bytearray()
        self.poll = None
        self.client_id = b'pw-' + ubinascii.hexlify(os.urandom(6))

    def send(self, header, payload=b''):
        n = len(payload)
        data = bytearray([header])
        while True:
            b = n % 128
            n //= 128
            data.append(b | (128 if n else 0))
            if not n:
                break
        data.extend(payload)
        view = memoryview(data)
        sent = 0
        while sent < len(data):
            count = self.s.write(view[sent:])
            if not count:
                raise OSError('MQTT write failed')
            sent += count

    def string(self, s):
        return struct.pack('>H', len(s)) + s

    def exact(self, n):
        out = b''
        while len(out) < n:
            p = self.s.recv(n - len(out))
            if not p:
                raise OSError('MQTT closed')
            out += p
        return out

    def packet(self):
        h = self.exact(1)[0]
        n = 0
        mul = 1
        for _ in range(4):
            b = self.exact(1)[0]
            n += (b & 127) * mul
            mul *= 128
            if b < 128:
                return h, self.exact(n)
        raise OSError('MQTT length invalid')

    def connect(self):
        self.close()
        self.s = socket.socket()
        self.s.settimeout(4)
        self.s.connect(socket.getaddrinfo(BROKER, 1883)[0][-1])

        self.send(0x10, b'\x00\x04MQTT\x04\x02' + struct.pack('>H', 300) + self.string(self.client_id))
        h, p = self.packet()
        if h != 0x20 or p != b'\x00\x00':
            raise OSError('MQTT refused')

        self.send(0x82, b'\x00\x01' + self.string(TOPIC + b'/command') + b'\x00')
        h, p = self.packet()
        if h != 0x90 or len(p) < 3 or p[-1] == 0x80:
            raise OSError('Subscribe failed')

        self.s.settimeout(2)
        self.poll = select.poll()
        self.poll.register(self.s, select.POLLIN)
        self.rx = bytearray()

    def publish(self, data):
        self.send(0x31, self.string(TOPIC + b'/state') + json.dumps(data).encode())

    def check(self):
        if self.poll.poll(0):
            part = self.s.recv(2048)
            if part == b'':
                raise OSError('MQTT disconnected')
            if part:
                self.rx.extend(part)

        if len(self.rx) < 2:
            return None

        n = 0
        mul = 1
        pos = 1
        while True:
            if pos >= len(self.rx):
                return None
            b = self.rx[pos]
            n += (b & 127) * mul
            mul *= 128
            pos += 1
            if b < 128:
                break
            if pos > 4:
                raise OSError('MQTT length invalid')

        if n > 8192:
            raise OSError('MQTT packet too large')
        if len(self.rx) < pos + n:
            return None

        h = self.rx[0]
        p = bytes(self.rx[pos : pos + n])
        self.rx = bytearray(self.rx[pos + n :])

        if h >> 4 == 3 and not h & 7 and len(p) >= 2:
            size = (p[0] << 8) | p[1]
            if p[2 : 2 + size] == TOPIC + b'/command':
                try:
                    c = json.loads(p[2 + size :])
                    if isinstance(c, dict):
                        return c
                except ValueError:
                    pass
        return None

    def close(self):
        if self.s:
            try:
                self.s.close()
            except OSError:
                pass
        self.s = None
        self.rx = bytearray()