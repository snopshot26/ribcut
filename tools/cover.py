"""Orthographic turntable of the two exported binary meshes. NumPy, Numba, Pillow."""
from pathlib import Path
import json
import numpy as np
from numba import njit
from PIL import Image, ImageDraw, ImageFont


def stl(path):
    raw = Path(path).read_bytes()
    records = np.dtype([('normal', '<f4', 3), ('vertices', '<f4', (3,3)), ('attr', '<u2')])
    return np.frombuffer(raw[84:], records)['vertices'].astype(float)


@njit
def paint(screen, color, scale, cx, cy, mesh, angle):
    depth = np.full(screen.shape[:2], -np.inf)
    ca, sa = np.cos(angle), np.sin(angle)
    cp, sp = np.cos(.59), np.sin(.59)
    axes = np.array([[ca, sa, 0.], [sa*sp,-ca*sp,-cp], [sa*cp,-ca*cp,sp]])
    for face in mesh:
        q = np.ascontiguousarray(face) @ axes.T
        dx, dy, dz = q[1] - q[0]
        ex, ey, ez = q[2] - q[0]
        det = dx*ey - dy*ex
        if det >= -1e-12:
            continue
        nx, ny, nz = dz*ey-dy*ez, dx*ez-dz*ex, -det
        length = np.sqrt(nx*nx + ny*ny + nz*nz)
        light = .50 + .52*max(0.,(-.56*nx-.73*ny+.39*nz)/length)
        x0, y0, z0 = q[0]
        for y in range(int(cy+q[:,1].min()*scale), int(cy+q[:,1].max()*scale)+1):
            for x in range(int(cx+q[:,0].min()*scale), int(cx+q[:,0].max()*scale)+1):
                if y<0 or x<0 or x>=depth.shape[1] or y>=depth.shape[0]:
                    continue
                u, v = (x-cx)/scale-x0, (y-cy)/scale-y0
                a, b = (u*ey-v*ex)/det, (v*dx-u*dy)/det
                if a < -1e-8 or b < -1e-8 or a+b > 1.00000001:
                    continue
                z = z0+a*dz+b*ez
                if z > depth[y,x]:
                    depth[y,x]=z
                    for c in range(3):
                        screen[y,x,c] = min(255,color[c]*light)


source=stl('examples/bracket.stl')
trial=stl('examples/trials/02.stl')
info=json.loads(Path('examples/trials/manifest.json').read_text())
saved=1-info['variants'][1]['volume_mm3']/info['source_volume_mm3']
frames=[]
for i in range(30):
    angle=.54+.53*np.sin(2*np.pi*i/30)
    im=Image.new('RGB',(2000,800),'#ecf0ed')
    d=ImageDraw.Draw(im)
    for x in range(0,2000,36):
        for y in range(178,640,36):
            d.point((x,y),'#94a39c')
    for x,w in [(500,386),(1510,268)]:
        d.ellipse((x-w,404,x+w,553),'#d9e2df')
    raw=np.array(im)
    paint(raw,(80,142,161),9.7,500,441,source,angle)
    paint(raw,(255,147,63),15.7,1510,501,trial,angle)
    im=Image.fromarray(raw)
    d=ImageDraw.Draw(im)
    def label(x,y,s,size=32,bold=False,col='#183546'):
        face='DejaVuSans-Bold.ttf' if bold else 'DejaVuSansMono.ttf'
        d.text((x,y),s,col,ImageFont.truetype(face,size))
    label(66,40,'RibCut',70,True)
    label(1400,68,'FreeCAD    /    Ø4.2 mm')
    d.line((935,385,1120,385),'#254656',6)
    d.polygon([(1090,365),(1128,385),(1090,405)],'#254656')
    label(68,658,'Original bracket',43,True)
    label(68,723,'64 × 44 mm   /   4 mounting holes')
    label(1108,658,'Trial 02     ·     24 × 24 mm',43,True)
    label(1108,723,f'{saved:.1%} less solid volume')
    frames.append(im.resize((1000,400),Image.Resampling.LANCZOS).quantize(64,dither=Image.Dither.NONE))
frames[0].save('assets/coupon.gif',save_all=True,append_images=frames[1:],duration=95,loop=0)
