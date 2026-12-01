import sys, struct
sys.path.insert(0, sys.argv[1]); from usbdump import transactions
POLL = {0x0001, 0x0003, 0x0100, 0x3203}
def i32s(b): return struct.unpack('<%di' % (len(b)//4), b[:len(b)//4*4])
for path in sys.argv[2:]:
    print('=====', path)
    last_pos = last_ext = None; pending = None
    for x in transactions(path):
        if x['kind'] != 'ctrl':
            print(f"  {x['t']:8.3f} {x['kind']} {len(x['data'])}B {x['data'][:60]!r}"); continue
        if x.get('status'):
            print(f"  {x['t']:8.3f} USB error status 0x{x['status']:x} on bm={x['bm']:02x} cmd=0x{x['value']:04x}")
        v = x['value']
        if x['bm'] == 0x41: pending = v
        if x['bm'] == 0xc1 and v == 3 and pending == 0x3203:
            pos = i32s(x['in_data'])
            if pos != last_pos: print(f"  {x['t']:8.3f} pos3203 {pos}"); last_pos = pos
            continue
        if x['bm'] == 0xc1 and v == 0x100 and len(x['in_data']) == 56:
            d = x['in_data']; e = (struct.unpack_from('<II', d), i32s(d[8:32]), d[32:].hex())
            if e != last_ext: print(f"  {x['t']:8.3f} ext {e[0][0]:x} {e[0][1]:08x} {e[1]} tail={e[2]}"); last_ext = e
            continue
        if x['bm'] == 0xc1 and v == 1:
            continue
        if x['bm'] == 0x41 and v == 0x3203: continue
        if x['bm'] == 0xc1 and v == 3:
            if pending not in POLL: print(f"  {x['t']:8.3f}   reply {x['in_data'].hex()} {i32s(x['in_data']) if len(x['in_data'])>=4 else ''}")
            continue
        extra = x['out_data'][4:] if x['bm'] == 0x41 else b''
        print(f"  {x['t']:8.3f} bm={x['bm']:02x} cmd=0x{v:04x} payload={extra.hex()} {i32s(extra) if len(extra)>=4 else ''} in={x['in_data'][:16].hex()}")
