# boot.py - runs before main.py on every reset.
# Keeps the serial console clean (no ESP-IDF debug output) and frees memory.
import gc

try:
    import esp
    esp.osdebug(None)
except Exception:
    pass

gc.collect()
