import network
import machine
import esp32
import time
import gc
import random

import mrequests

from inkplate2 import Inkplate
from inkplate import png_draw_palette

import setup_portal

try:
    import CONFIG
except ImportError:
    CONFIG = None

CONNECT_TIMEOUT_MS = 30_000


def wifi_connect() -> None:
    wlan = network.WLAN()
    wlan.active(True)
    wlan.connect(CONFIG.SSID, CONFIG.PASSWORD)

    start_time = time.ticks_ms()
    while not wlan.isconnected():
        if time.ticks_diff(time.ticks_ms(), start_time) >= CONNECT_TIMEOUT_MS:
            raise Exception(f"Failed to connect to {CONFIG.SSID}")
        time.sleep_ms(500)


def wifi_ap() -> tuple[str, str]:
    ssid = f"eink_display_{random.getrandbits(32):08x}"
    wlan = network.WLAN(network.AP_IF)
    wlan.active(True)
    wlan.config(essid=ssid, authmode=network.AUTH_OPEN)
    ip_addr = wlan.ifconfig()[0]
    return ssid, ip_addr


def get_png(url: str) -> tuple[bytes, int | None]:
    """
    Fetch the PNG at the provided URL. Returns the PNG image data and the number of
    seconds until the next update as specified in the X-Next-Update header (if present).
    """
    r = mrequests.get(url, save_headers=True)

    if r.status_code != 200:
        raise Exception(f"Failed to fetch image (HTTP {r.status_code})")

    next_update: int | None = None
    for header_bytes in r.headers:
        key, _, value = header_bytes.decode("ascii").partition(":")
        if key.lower().strip() == "x-next-update":
            next_update = int(value.strip())
            break

    return r.content, next_update


def draw_png(
    inkplate: Inkplate,
    png_data: bytes,
    x0: int = 0,
    y0: int = 0,
    invert: bool = False,
    dither: bool = False,
    kernel_type: int = 0,
) -> None:
    """
    Decode and display a PNG on the Inkplate drawing canvas.
    """
    # Based on Inkplate.draw_png_from_web implementation...
    scratch = None
    png_draw_palette(
        inkplate._framebuf_BW,
        inkplate._framebuf_RED,
        inkplate.rotation,
        x0,
        y0,
        invert,
        dither,
        kernel_type,
        png_data,
        scratch,
    )
    gc.collect()


def show_message(
    inkplate: Inkplate,
    message: str,
    icon_backdrop_file: str | None,
) -> None:
    """Show a message in front of a provided backdrop image."""
    inkplate.clear_display()
    if icon_backdrop_file is not None:
        draw_png(inkplate, open(icon_backdrop_file, "rb").read())

    message_width = sum(inkplate.font_family.get_ch(c)[2] for c in message)

    # If too long for one line, just draw full-width and let the inkplate.print method
    # handle line wrapping
    message_width = min(message_width, inkplate.width())

    x = (inkplate.width() - message_width) // 2
    y = 54
    inkplate.set_text_color(inkplate.BLACK)
    inkplate.set_text_wrapping(True)
    inkplate.set_cursor(x, y)
    inkplate.print(message)

    inkplate.display()


def deepsleep(sleep_ms: int) -> None:
    """
    Enter deep sleep for the provided duration.

    Briefly pauses and displays a debug message before going to sleep to provide a
    chance to back-out.
    """
    print(f"Deep sleeping for {sleep_ms / 1000}s in...")

    for t in range(3, 0, -1):
        print(f"...{t}")
        time.sleep(1)

    machine.deepsleep(max(sleep_ms - 3_000, 1))
    assert False, "Unreachable"


class BrownoutReporter:
    """
    Context manager which displays a "please charge" message in the event that its
    context did not exit on the last boot -- an indication that we may have suffered a
    brown-out.

    .. note::

        Of course the ESP32 includes an actual brownout reset code... However,
        MicroPython lumps this in with "ordinary power-on reset" in its reset reason
        codes so we can't actually detect it. So we must resort to this somewhat crude
        bodge instead!
    """

    IDLE = 0x12
    ACTIVE = 0x34
    BATTERY_RECOVERING = 0x56
    REPORTING_BROWNOUT = 0x78

    def __init__(self, inkplate: Inkplate) -> None:
        self._inkplate = inkplate
        self._mem_backup = machine.mem_backup()

        if self._mem_backup[0] == self.ACTIVE:
            # We browned out (or reset...). Lets deepsleep for a moment to let the
            # battery recover before displaying a "please charge" message.
            self._mem_backup[0] = self.BATTERY_RECOVERING

            print("Brownout during last boot, sleeping to allow battery to recover")
            deepsleep(60 * 1000)
            assert False, "Unreachable"
        elif self._mem_backup[0] == self.BATTERY_RECOVERING:
            # Lets try and display a low-battery warning
            print("Showing 'please charge' message")
            self._mem_backup[0] = self.REPORTING_BROWNOUT
            show_message(inkplate, "Please charge battery.", "low_battery.png")
            self._mem_backup[0] = self.IDLE

            # Try again in 24 hours (maybe I'll have been charged and the user didn't
            # know to press the button to wake me up!)
            deepsleep(24 * 60 * 60 * 1000)
            assert False, "Unreachable"
        elif self._mem_backup[0] == self.REPORTING_BROWNOUT:
            # Brown out occurred while reporting a brown out, just sleep for 24 hours
            # since we evidently don't have the power to drive the display. Maybe we'll
            # have been charged by then!
            print("Display browned out when showing please charge message!")
            self._mem_backup[0] = self.IDLE
            deepsleep(24 * 60 * 60 * 1000)
            assert False, "Unreachable"
        else:
            # No brown-out occurred, just try and run normally
            self._mem_backup[0] = self.IDLE

    def __enter__(self):
        self._mem_backup[0] = self.ACTIVE

    def __exit__(self, type, value, traceback):
        self._mem_backup[0] = self.IDLE


def main(setup_mode: bool, button: Pin) -> None:
    inkplate = Inkplate()
    assert inkplate.begin()

    next_update = -1

    with BrownoutReporter(inkplate):
        if setup_mode:
            try:
                print("Starting WiFi setup access point")
                ssid, ip_addr = wifi_ap()
            except Exception as exc:
                show_message(inkplate, str(exc), "no_wifi.png")
                raise
            print(f"SSID: {ssid}, IP: {ip_addr}")
            show_message(
                inkplate,
                f"Display setup: Connect to WiFi:\n{ssid}\nhttp://{ip_addr}/",
                "setup.png",
            )
        else:
            try:
                print("Connecting to WiFi")
                wifi_connect()
            except Exception as exc:
                show_message(inkplate, str(exc), "no_wifi.png")
                raise

            try:
                print("Downloading image")
                png_data, next_update = get_png(CONFIG.URL)
            except Exception as exc:
                show_message(inkplate, str(exc), "download_error.png")
                raise

            try:
                print("Displaying image")
                inkplate.clear_display()
                draw_png(inkplate, png_data)
                inkplate.display()
            except Exception as exc:
                show_message(inkplate, str(exc), "download_error.png")
                raise

    # NB: We run the setup server outside the brownout detector because in this mode the
    # button is used to reset back into normal mode (due to a bug in Poll.poll which
    # ignores the timeout if no socket has received any connections yet meaning we can't
    # elegantly just check for this in the polling loop...).
    if setup_mode:
        button.irq(lambda _: machine.reset(), trigger=machine.Pin.IRQ_FALLING)
        setup_portal.main_loop(ip_addr)
        machine.reset()

    if next_update <= 0:
        next_update = 24 * 60 * 60
    deepsleep(next_update * 1000)
    assert False, "Unreachable"


if __name__ == "__main__":
    # Wake on button press
    button = machine.Pin(14, machine.Pin.IN, machine.Pin.PULL_UP)
    esp32.wake_on_ext1([button], esp32.WAKEUP_ALL_LOW)

    # Give us a few seconds to intercept before we get going...
    print("Running main() in...")
    for t in range(3, 0, -1):
        print(f"...{t}")
        time.sleep(1)

    # If the button is still being held down, boot in setup mode (or if the CONFIG.py
    # file hasn't been written yet!)
    setup_mode = not button.value() or CONFIG is None

    try:
        main(setup_mode, button)
    except Exception as exc:
        print(type(exc).__name__, str(exc))

    deepsleep(6 * 60 * 60 * 1000)
    assert False, "Unreachable"
