import json
import machine
import ubinascii
from config import *

try:
    from umqtt.simple import MQTTClient
except ImportError:
    MQTTClient = None


class MQTT:
    def __init__(self):
        uid = ubinascii.hexlify(machine.unique_id())
        self.client_id = b'parking10-' + uid
        self.prefix = MQTT_TOPIC_PREFIX.encode() + b'/' + uid
        self.state_topic = self.prefix + b'/state'
        self.command_topic = self.prefix + b'/command'
        self.client = None
        self.pending = []
        self.enabled = MQTT_ENABLED and MQTTClient is not None
        if MQTT_ENABLED and MQTTClient is None:
            print('umqtt.simple unavailable; running offline')

    def _receive(self, topic, message):
        try:
            self.pending.append(json.loads(message.decode()))
        except (ValueError, UnicodeError):
            print('Ignored invalid MQTT command')

    def connect(self):
        self.close()
        self.client = MQTTClient(self.client_id, MQTT_BROKER, port=MQTT_PORT,
                                 user=MQTT_USER, password=MQTT_PASSWORD,
                                 keepalive=30)
        self.client.set_callback(self._receive)
        self.client.connect()
        self.client.subscribe(self.command_topic)
        print('MQTT state:', self.state_topic.decode())
        print('MQTT command:', self.command_topic.decode())

    def check(self):
        self.client.check_msg()
        return self.pending.pop(0) if self.pending else None

    def publish(self, snapshot):
        self.client.publish(self.state_topic, json.dumps(snapshot).encode())

    def close(self):
        if self.client is not None:
            try:
                self.client.disconnect()
            except Exception:
                pass
            self.client = None
        self.pending = []
