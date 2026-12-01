# boot.py - runs before main.py on every reset.
# Keeps the serial console clean (no ESP-IDF debug output) and frees memory.
import gc

try:
    import esp
    esp.osdebug(None)
except Exception:
    pass

gc.collect()

# Buzzer transistor off as early as possible (main.py takes the pin over as PWM).
try:
    from machine import Pin
    Pin(19, Pin.OUT, value=0)
except Exception:
    pass
