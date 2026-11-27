from machine import Pin, PWM
import time, network, neopixel
from config import *
from display import DisplayUI
from mqtt_client import MQTT
from parking import ParkingController

ui = DisplayUI()
parking = ParkingController()
pixels = neopixel.NeoPixel(Pin(NEOPIXEL_PIN), BAY_COUNT)
buzzer = PWM(Pin(BUZZER_PIN), freq=1800, duty=0)

# Show all ten free before starting networking or sensor scanning.
for i in range(BAY_COUNT):
    pixels[i] = (0, 50, 0)
pixels.write()
ui.render(parking.snapshot())
print('Parking ready: 10 / 10 free')

mqtt = MQTT()
wifi = None
if mqtt.enabled:
    wifi = network.WLAN(network.STA_IF)
    wifi.active(True)
    try:
        wifi.connect(WIFI_SSID, WIFI_PASS)
    except OSError as exc:
        print('Wi-Fi:', exc)

net = False
last_connect = -3000
retry = 3000
last_publish = -1000
last_sensor = -SENSOR_INTERVAL_MS
sensor_index = 0
led_cache = None

while True:
    t = parking.now()
    ms = time.ticks_diff(time.ticks_ms(), parking.start)
    parking.update_gate(t, parking.poll_buttons(ms))

    if ms - last_sensor >= SENSOR_INTERVAL_MS:
        parking.sample_sensor(sensor_index)
        sensor_index = (sensor_index + 1) % BAY_COUNT
        last_sensor = ms

    colors = tuple((60, 0, 0) if s['state'] == 'occupied'
                   else (60, 40, 0) if s['intruder'] or s['sensor_fault']
                   else (0, 50, 0) for s in parking.slots)
    if colors != led_cache:
        for i, color in enumerate(colors):
            pixels[i] = color
        pixels.write()
        led_cache = colors

    alarm = any((s['state'] == 'occupied' and t - s['since'] >= OVERSTAY_SECONDS)
                or s['sensor_fault'] or s['intruder'] for s in parking.slots)
    buzzer.duty(80 if alarm and t % 4 == 0 else 0)
    if parking.dirty:
        ui.render(parking.snapshot(), net)

    if mqtt.enabled and not net and ms - last_connect >= retry:
        last_connect = ms
        try:
            if wifi.isconnected():
                mqtt.connect()
                net = True
                retry = 3000
                parking.event('Controller connected')
            elif ms > 15000:
                wifi.connect(WIFI_SSID, WIFI_PASS)
        except Exception as exc:
            mqtt.close()
            retry = min(retry * 2, 30000)
            print('IoT retry:', exc)

    # Clear processed dirty state before commands so new events stay dirty.
    dirty = parking.dirty
    if dirty:
        ui.render(parking.snapshot(), net)
    parking.dirty = False
    if net:
        try:
            for _ in range(4):
                cmd = mqtt.check()
                if cmd is None:
                    break
                parking.handle_command(cmd)
            if dirty or parking.dirty or ms - last_publish >= 500:
                parking.sequence += 1
                mqtt.publish(parking.snapshot())
                last_publish = ms
        except Exception as exc:
            net = False
            mqtt.close()
            last_connect = ms
            print('IoT disconnected:', exc)
    time.sleep_ms(15)
