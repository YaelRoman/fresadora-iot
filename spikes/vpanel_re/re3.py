import re,struct,collections,pefile
from capstone import *
d=open("/mnt/c/Program Files (x86)/VPanel for SRM20/SRM20ControlAPI.dll",'rb').read(); pe=pefile.PE(data=d); B=pe.OPTIONAL_HEADER.ImageBase
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]; V=B+t.VirtualAddress; C=t.get_data(); E=V+len(C)
I=list(Cs(CS_ARCH_X86,CS_MODE_32).disasm_lite(C,V)); ix={a:k for k,(a,_,_,_) in enumerate(I)}
iat={i.address:i.name.decode() for e in pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name}
def u32(a):
    try: return struct.unpack('<I',pe.get_data(a-B,4))[0]
    except Exception: return None
def start(a):
    k=ix[a]
    while k>0 and not (I[k-1][2] in('ret','nop','int3') ): k-=1
    return I[k][0]
GET=0x10004650; SET=start(0x10004740); print('GET',hex(GET),'SET',hex(SET))
for w,name in ((GET,'GET'),(SET,'SET')):
    print('\n==',name,'callers')
    for k,(a,_,m,o) in enumerate(I):
        if m in('call','jmp') and o==hex(w):
            pu=[x[3] for x in I[max(0,k-9):k] if x[2]=='push'][::-1]
            print(hex(a),'in',hex(start(a)),'pushes(last first):',pu[:6])
# vtables: runs of code pointers in rdata/data
vt=[]; 
for s in pe.sections:
    if s.Name.startswith(b'.text'): continue
    b=s.get_data(); base=B+s.VirtualAddress; i=0
    while i+4<=len(b):
        j=i; p=[]
        while j+4<=len(b):
            v=struct.unpack_from('<I',b,j)[0]
            if V<=v<E and v in ix: p.append(v); j+=4
            else: break
        if len(p)>=4: vt.append((base+i,p)); i=j
        else: i+=4
print('\n== candidate vtables'); 
for a,p in vt: print(hex(a),len(p))
print('\n== API globals')
for g in (0x10025950,0x10025958,0x10025960):
    print(hex(g),hex(u32(g) or 0),hex(u32(g+4) or 0))
    for k,(a,_,m,o) in enumerate(I):
        if hex(g) in o and m in('mov','lea'):print('   ref',hex(a),m,o)
print('\n=== slots')
def q(a): return u32(a)
for tb in vt:
    for i,p in enumerate(tb[1]):
        if p in (GET,SET,0x100045d0): print('vt',hex(tb[0]),'slot',i,'off',hex(i*4),hex(p))
def body(a,mx=220):
    k=ix[a]; o=[]; seen=0
    for r in I[k:k+mx]:
        o.append(r)
        if r[2]=='ret': break
    return o
def summ(a):
    b=body(a); calls=[x[3] for x in b if x[2]=='call']; imm=[x[3] for x in b if x[2]=='push' and x[3].startswith('0x')]
    cmpi=[x[3].split(', ')[1] for x in b if x[2] in('cmp','mov') and re.search(r', 0x[0-9a-f]+$',x[3])]
    return len(b),calls[:7],imm[:9],cmpi[:6]
for name,a,n in (('RemoteControl',0x1001c408,19),('RemoteConnect',0x1001c454,9),('SRM20Control',0x1001c478,70)):
    print('\n##',name)
    for i in range(n):
        p=q(a+4*i)
        if p not in ix: print(i,'end',hex(p or 0)); break
        print(i,hex(p),*summ(p))
print('\n=== XREF')
for w in (GET,SET,0x100045d0,0x10004580):
    raw=struct.pack('<I',w); hits=[m.start() for m in re.finditer(re.escape(raw),d)]
    print(hex(w),'raw hits',[hex(pe.get_rva_from_offset(h)+B) for h in hits][:6])
print('vt62 neighbours',[hex(q(0x1001c62c+4*i)) for i in range(50,87)])
print('\n=== impl')
for a in (0x10003420,0x10003620,0x10003710,0x10003640,0x10003730,0x10003850,0x10003a60,0x10003c90,0x10003e70,0x10004190):
    print('\n--',hex(a))
    for x in body(a,38): print(f'{x[0]:08x} {x[2]} {x[3]}')
print('\n=== IDS')
targets={0x100025f0:'SET',0x10002950:'GET',0x100023e0:'GET8?'}
rows=[]
for k,(a,_,m,o) in enumerate(I):
    if m=='call' and o.startswith('0x') and int(o,16) in targets:
        w=[x[3] for x in I[max(0,k-8):k] if x[2]=='push'][::-1]
        rows.append((targets[int(o,16)],w[0] if w else '?',w[2] if len(w)>2 else '?',hex(start(a))))
impl2slot={}
for i in range(70):
    p=q(0x1001c478+4*i)
    if p in ix:
        for x in body(p,60):
            if x[2] in('call','jmp') and x[3].startswith('0x') and int(x[3],16) in ix: impl2slot.setdefault(int(x[3],16),[]).append(i)
for r in sorted(rows,key=lambda r:int(r[1],16) if r[1].startswith('0x') else 0):
    print(r[0],'id',r[1],'len',r[2],'fn',r[3],'slots',impl2slot.get(int(r[3],16),[]))
print('total',len(rows))
for a in (0x100025f0,0x10002950):
    print('\n--',hex(a))
    for x in body(a,70): print(f'{x[0]:08x} {x[2]} {x[3]}')
print('\n=== WIRE')
for k,(a,_,m,o) in enumerate(I):
    if m=='call' and '[' in o:
        n=re.search(r'\[(0x[0-9a-f]+)\]',o)
        if n and iat.get(int(n.group(1),16)) in('ReadFile','WriteFile','send','recv','connect','WSAStartup','socket'):
            print(iat[int(n.group(1),16)],'at',hex(a),'fn',hex(start(a)))
print('wsock',[ (i.name.decode() if i.name else i.ordinal) for e in pe.DIRECTORY_ENTRY_IMPORT if e.dll.lower().startswith(b'wsock') for i in e.imports])
for a in (0x10002830,0x10002660):
    if a in ix:
        print('\n--',hex(a))
        for x in body(a,75): print(f'{x[0]:08x} {x[2]} {x[3]}')
print('\nvtable around transport',[ (hex(0x1001c700+4*i),hex(q(0x1001c700+4*i) or 0)) for i in range(0,20)])
