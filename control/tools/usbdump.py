"""Minimal pcapng + USBPcap parser. usage: usbdump.py FILE [device]"""
import struct, sys

def blocks(path):
    data = open(path, 'rb').read()
    off = 0; endian = '<'; tsres = 1e-6
    while off + 12 <= len(data):
        btype, blen = struct.unpack_from(endian + 'II', data, off)
        if btype == 0x0A0D0D0A:
            magic = data[off+8:off+12]
            endian = '<' if magic == b'\x4d\x3c\x2b\x1a' else '>'
            btype, blen = struct.unpack_from(endian + 'II', data, off)
        body = data[off+8:off+blen-4]
        if btype == 6:
            iface, th, tl, caplen, origlen = struct.unpack_from(endian + 'IIIII', body)
            yield ((th << 32) | tl) * tsres, body[20:20+caplen]
        off += blen

def packets(path):
    t0 = None
    for ts, pkt in blocks(path):
        if t0 is None: t0 = ts
        hlen, irp, status, func, info, bus, dev, ep, xfer, dlen = struct.unpack_from('<HQIHBHHBBI', pkt)
        stage = pkt[27] if xfer == 2 and hlen > 27 else None
        payload = pkt[hlen:]
        yield dict(t=ts - t0, irp=irp, status=status, func=func, out=not (info & 1), bus=bus,
                   dev=dev, ep=ep, xfer=xfer, stage=stage, payload=payload)

def mill_devices(path):
    """USB addresses that carry the SRM-20 vendor requests (bmRequestType 0x41/0xC1, bRequest 1)."""
    found = []
    for p in packets(path):
        pl = p['payload']
        if p['xfer'] == 2 and p['out'] and len(pl) >= 8 and pl[0] in (0x41, 0xC1) and pl[1] == 1:
            if p['dev'] not in found: found.append(p['dev'])
    return found

def transactions(path, dev=None):
    """Pair control requests (stage 0 with setup) with completions by IRP id.
    dev=None follows every address the mill used (it changes after a reconnect)."""
    devs = mill_devices(path) if dev is None else [dev]
    pending = {}
    for p in packets(path):
        if p['dev'] not in devs: continue
        if p['xfer'] == 2:
            if p['out'] and len(p['payload']) >= 8:
                pending[p['irp']] = p
            elif not p['out'] and p['irp'] in pending:
                req = pending.pop(p['irp'])
                bm, br, wv, wi, wl = struct.unpack_from('<BBHHH', req['payload'])
                yield dict(kind='ctrl', t=req['t'], bm=bm, req=br, value=wv, index=wi, length=wl,
                           out_data=req['payload'][8:], in_data=p['payload'], status=p['status'])
        elif p['xfer'] == 3:
            if p['out'] and p['payload']:
                yield dict(kind='bulk-out', t=p['t'], ep=p['ep'], data=p['payload'])
            elif not p['out'] and p['payload']:
                yield dict(kind='bulk-in', t=p['t'], ep=p['ep'], data=p['payload'])

if __name__ == '__main__':
    path = sys.argv[1]; dev = int(sys.argv[2]) if len(sys.argv) > 2 else None
    if dev is None:
        from collections import Counter
        print(Counter((p['dev'], p['xfer']) for p in packets(path)))
        print('mill at', mill_devices(path))
        sys.exit()
    for x in transactions(path, dev):
        if x['kind'] == 'ctrl':
            print(f"{x['t']:9.4f} CTRL bm={x['bm']:02x} req={x['req']} val={x['value']:04x} idx={x['index']} len={x['length']} "
                  f"out={x['out_data'].hex()} in={x['in_data'].hex()} st={x['status']:x}")
        else:
            print(f"{x['t']:9.4f} {x['kind']} ep={x['ep']:02x} {x['data'][:80]!r}")
