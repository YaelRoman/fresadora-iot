import sys,re,struct,collections,pefile
from capstone import *
V="/mnt/c/Program Files (x86)/VPanel for SRM20/"
for n in ['SRM20ControlAPI.dll','VPanel for SRM20.exe']:
    d=open(V+n,'rb').read(); pe=pefile.PE(data=d); base=pe.OPTIONAL_HEADER.ImageBase
    print('\n#####',n,'base',hex(base))
    txt=[s for s in pe.sections if s.Name.startswith(b'.text')][0]; va=base+txt.VirtualAddress; code=txt.get_data()
    md=Cs(CS_ARCH_X86,CS_MODE_32); ins=list(md.disasm_lite(code,va)); print('instructions',len(ins))
    iat={i.address:i.name.decode() for e in pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name}
    def s(a):
        try:
            o=pe.get_offset_from_rva(a-base); m=re.match(rb'[ -~\r\n\t]{2,120}',d[o:o+121]); return m.group(0).decode() if m else None
        except Exception: return None
    watch={'DeviceIoControl','CreateFileA','WritePrinter','ReadFile','WriteFile','StartDocPrinterA','OpenPrinterA','send','recv','connect'}
    calls=collections.Counter(); ioctl=collections.Counter(); ptrs=set()
    for k,(ad,sz,mn,op) in enumerate(ins):
        for h in re.findall(r'0x[0-9a-f]{6,8}',op):
            v=int(h,16); t=s(v) if base<=v<base+pe.OPTIONAL_HEADER.SizeOfImage else None
            if t and len(t)>=2 and mn in('push','mov','lea'): ptrs.add(t)
        if mn=='call' and op.startswith('dword ptr ['):
            m=re.search(r'\[(0x[0-9a-f]+)\]',op)
            nm=iat.get(int(m.group(1),16)) if m else None
            if nm in watch:
                calls[nm]+=1
                if nm=='DeviceIoControl':
                    for a2,_,m2,o2 in ins[max(0,k-14):k]:
                        if m2=='push' and o2.startswith('0x') and int(o2,16)>=0x10000: ioctl[o2]+=1
    print('calls',dict(calls)); print('IOCTL candidates',ioctl.most_common(10))
    cmd=sorted(t for t in ptrs if re.search(r'^[!A-Z^][A-Z!;,%0-9a-z .\-+]{0,30}$',t) or re.search(r'%[dfsx].*[;,]|;|\\\\\\\\|LPT|USB',t))
    print('short command-like strings',len(cmd)); print(cmd[:140])
    rt=sorted(set(m.decode() for m in re.findall(rb'\.\?AV[A-Za-z0-9_@]+',d)))
    print('RTTI',len(rt)); print([r for r in rt if re.search(r'API|Control|Remote|Connect|USB|Usb|Port|Comm|Device|Machine|Command|Status|State|Simul',r)][:90])
