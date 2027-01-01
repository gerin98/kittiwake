import struct,zlib,math
from pathlib import Path
def png(n):
    u=lambda x:struct.pack('>I',x)
    chunk=lambda name,b:u(len(b))+name+b+u(zlib.crc32(name+b))
    b=bytearray()
    for j in range(n):
        b.append(0)
        y=(j+.5)*100/n-50
        for i in range(n):
            x=(i+.5)*100/n-50
            a=max(0,min(1,(18-math.hypot(max(0,abs(x)-23),max(0,abs(y)-23)))*n/100+.5))
            t=min(1,max(0,(x+y+82)/164))
            c=[int(149-83*t),int(135-98*t),int(255-66*t)]
            if abs(x)<25:
                r=abs(x)*.46
                if abs(y+10)<11.5-r:c=[255,255,255]
                elif abs(y+1-r)<3:c=[221,216,255]
                elif abs(y-10-r)<3:c=[178,170,255]
            b.extend([*c,int(a*255)])
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',u(n)+u(n)+bytes([8,6,0,0,0]))+chunk(b'IDAT',zlib.compress(b))+chunk(b'IEND',b'')
p=Path("Profiles.iconset")
p.mkdir(exist_ok=True)
for n in [16,32,64,128,256,512,1024]:
    data=png(n)
    if n not in [64,1024]:(p/f'icon_{n}x{n}.png').write_bytes(data)
    if n not in [16,128]:(p/f'icon_{n//2}x{n//2}@2x.png').write_bytes(data)
