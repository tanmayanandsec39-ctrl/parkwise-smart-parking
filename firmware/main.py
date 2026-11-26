from machine import Pin, PWM
import time, network, neopixel
from config import WIFI_SSID, WIFI_PASS, OVERSTAY_SECONDS, NEOPIXEL_PIN, BUZZER_PIN
from display import DisplayUI
from mqtt_client import MQTT
from parking import ParkingController

ui = DisplayUI()
parking = ParkingController()
mqtt = MQTT()

pixels = neopixel.NeoPixel(Pin(NEOPIXEL_PIN), 4)
buzzer = PWM(Pin(BUZZER_PIN), freq=1800, duty=0)

wifi = network.WLAN(network.STA_IF)
wifi.active(True)
wifi.connect(WIFI_SSID, WIFI_PASS)

net = False
last_connect = -100
retry = 3
last_publish = -1000
last_screen = -2000
last_sensor = -250
sensor_index = 0
led_cache = None

while True:
    t = parking.now()
    milliseconds = time.ticks_diff(time.ticks_ms(), parking.start)

    button_values = parking.poll_buttons(milliseconds)
    parking.update_gate(t, button_values)

    if not net and t - last_connect >= retry:
        last_connect = t
        try:
            if wifi.isconnected():
                mqtt.connect()
                net = True
                retry = 3
                parking.event('Controller connected')
            elif t > 15:
                wifi.connect(WIFI_SSID, WIFI_PASS)
        except Exception as exc:
            mqtt.close()
            retry = min(retry * 2, 30)
            print('IoT retry in', retry, 's:', exc)

    if net:
        try:
            for _ in range(4):
                cmd = mqtt.check()
                if cmd is None:
                    break
                parking.handle_command(cmd)
            if parking.dirty or milliseconds - last_publish >= 500:
                parking.sequence += 1
                mqtt.publish(parking.snapshot())
                last_publish = milliseconds
        except Exception as exc:
            net = False
            mqtt.close()
            print('IoT disconnected:', exc)

    colors = tuple(
        (60, 0, 0) if s['state'] == 'occupied'
        else (60, 40, 0) if s['intruder']
        else (0, 50, 0)
        for s in parking.slots
    )
    if colors != led_cache:
        for i, color in enumerate(colors):
            pixels[i] = color
        pixels.write()
        led_cache = colors

    alarm = any(
        (s['state'] == 'occupied' and t - s['since'] >= OVERSTAY_SECONDS)
        or s['sensor_fault']
        or s['intruder']
        for s in parking.slots
    )
    buzzer.duty(80 if alarm and t % 4 == 0 else 0)

    if parking.dirty or milliseconds - last_screen >= 2000:
        ui.render(parking.snapshot(), net)
        last_screen = milliseconds
    parking.dirty = False

    if milliseconds - last_sensor >= 250:
        parking.sample_sensor(sensor_index)
        sensor_index = (sensor_index + 1) % 4
        last_sensor = milliseconds

    time.sleep_ms(20)