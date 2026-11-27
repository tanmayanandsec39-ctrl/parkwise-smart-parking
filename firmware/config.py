# Smart Parking System: shared configuration
BAY_COUNT = 10
WIFI_SSID = 'Wokwi-GUEST'
WIFI_PASS = ''

# Demo MQTT configuration. Change to match your existing dashboard.
MQTT_ENABLED = True
MQTT_BROKER = 'broker.hivemq.com'
MQTT_PORT = 1883
MQTT_TOPIC_PREFIX = 'smartparking/10bay'
MQTT_USER = None
MQTT_PASSWORD = None

LCD_SDA = 21
LCD_SCL = 22
LCD_ADDRESS = 0x27
NEOPIXEL_PIN = 4
BUZZER_PIN = 5
SERVO_PIN = 15

# Two cascaded 74HC595 output registers: individual sensor triggers.
TRIG_DATA = 23
TRIG_CLOCK = 25
TRIG_LATCH = 26
ECHO_PINS = (13, 14, 16, 17, 18, 19, 34, 35, 36, 39)

# Two cascaded 74HC165 input registers: entry + ten exit buttons.
BUTTON_LOAD = 27
BUTTON_CLOCK = 32
BUTTON_DATA = 33
DEBOUNCE_MS = 35
SENSOR_INTERVAL_MS = 100
DISTANCE_THRESHOLD_CM = 50
OVERSTAY_SECONDS = 120
GATE_OPEN_SECONDS = 3
