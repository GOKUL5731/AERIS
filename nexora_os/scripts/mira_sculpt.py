"""Mira portrait sculpture in reference-space units, with a deformable surface."""
import numpy as np
from pathlib import Path
from numpy import sin,cos,pi,exp,sqrt,abs,clip
parts={}
def patch(name,x,y,d,color,flip=False):
    x,y,d=np.broadcast_arrays(x,y,d)
    v=np.stack([x,-d,128-y],-1)*.00109+[0,0,1.443]
    ids=np.arange(x.size).reshape(x.shape)
    f=np.stack([ids[:-1,:-1],ids[1:,:-1],ids[1:,1:],ids[:-1,1:]],-1).reshape(-1,4)
    parts[name+'V']=v.reshape(-1,3).astype('f')
    parts[name+'F']=(f[:,::-1] if flip else f).astype('i')
    parts[name+'C']=np.broadcast_to(color,v.shape).reshape(-1,3).astype('f')
def grid(w,h):
    return np.meshgrid(np.linspace(0,1,w),np.linspace(0,1,h))
def spline(t,seq):
    a=np.array([seq[0],*seq,seq[-1]],float)
    u=clip(t,0,.999999)*(len(seq)-1)
    i=u.astype(int)
    u=(u-i)[...,None]
    p,q,r,s=a[i],a[i+1],a[i+2],a[i+3]
    return (q+.5*u*(r-p+u*(2*p-5*q+4*r-s+u*(3*(q-r)+s-p))))
def G(x,y,w,h):return exp(-(x/w)**2-(y/h)**2)
def smooth(y,xp,fp):
    return sum(np.interp(y+i,xp,fp) for i in np.linspace(-4,4,17))/17
def radius(y):
    width=smooth(y,[11,16,24,36,52,75,95,115,138,150,160,170,180,190,201,209,214,217,218],
        [.4,32,52,69,80,85,85,82,78,75,73,70,64,56,42,29,17,9,.2])
    q=clip((y-193)/17,0,1)
    return width+(sqrt(clip(218-y,0,30))*9.6-width)*(q*q*(3-2*q))
def depth(x,y):
    a=abs(x)
    u=x/radius(y)
    r=smooth(y,[11,25,56,80,114,158,181,197,209,218],[0,55,91,101,99,99,98,93,82,87])
    surf=-23+r*sqrt(clip(1-u*u,0,1))
    q=clip((y-190)/28,0,1)**2
    surf=surf+(42-surf)*q
    surf+=8.9*G(a-44,y-153,31,24)-4.1*G(a-34,y-127,25,15)+2.1*G(a-31,y-102,33,13)
    surf+=G(x,y-138,11,28)*8+G(x,y-156,11,10)*11+G(a-9,y-161,5.5,4.6)*3.85-1.26*G(a-7,y-164,2.9,1.8)
    surf+=3.45*G(x,y-183,29,14)+1.9*G(x,y-203,26,14)-1.25*G(a-26,y-178,4,4)+.84*G(a-3,y-172,2,6)
    return surf
def tint(c):return np.array(c,float)
def mix(c,c2,m):
    return c+(np.array(c2)-c)*m[...,None]
u,v=grid(245,227)
theta=(u-.5)*2*pi
y=11+206.99*v
x=radius(y)*sin(theta)
a=abs(x)
d=np.where(cos(theta)>=0,depth(x,y),-23+radius(y)*cos(theta)+(42+23-radius(y)*cos(theta))*clip((y-190)/28,0,1)**2)
skin=tint([.88,.492,.344])
c=mix(skin,[.98,.205,.202],.72*G(a-48,y-156,25,17)+.49*G(x,y-157,15,11))
c=mix(c,[.395,.132,.086],.59*G(a-35,y-116,24,12)+.24*G(x,y-166,10,2.45)+.19*G(x,y-196,16,4)+.43*G(a-26,y-178,3,2))
c=mix(c,[.18,.036,.024],.87*G(a-7,y-164,2.45,1.18))
c=mix(c,[.81,.218,.191],.52*G(x,y-184,22,8))
c=mix(c,[.53,.162,.124],.41*G(a-36,y-115,28,13)+.33*G(a-13,y-161,4,5)+.32*G(a-27,y-178,5,2.8))
# Continue the root colour behind the part, including the crown.
line=41+.008*x*x+clip((15-d)*.98,0,56)
roots=clip((line-y)/4,0,1)
c=mix(c,[.071,.025,.015],roots*(.985+.015*cos(theta*64)))
patch("Skin",x,y-8*roots,d,c)
def band(name,sign,lo,hi,upper,lower,lift,col,w=68):
    t,v=grid(w,9)
    x=(lo+(hi-lo)*t)*sign
    y=upper(t)*(1-v)+lower(t)*v
    patch(name+str(sign),x,y,depth(x,y)+lift(t,v),col,sign<0)
def ellipse(name,xc,yc,w,h,dh,color):
    u,v=grid(67,21)
    x=xc+w*v*cos(2*pi*u)
    y=yc+h*v*sin(2*pi*u)
    patch(name,x,y,depth(x,y)+dh(x,y),color(v,x,y) if callable(color) else color,True)
for s in [-1,1]:
    tag=str(s)
    def top(t):return 134.2-6.4*t-14.45*sin(pi*t)**.62
    def bottom(t):return 134.2-6.4*t+7.6*sin(pi*t)**.61
    def eye(x,y):return .64+4.42*clip(1-((abs(x)-35)/20)**2-((y-129)/13)**2,0,1)
    t,v=grid(82,34)
    x=s*(17+37*t)
    y=top(t)*(1-v)+bottom(t)*v
    patch("Sclera"+tag,x,y,depth(x,y)+eye(x,y),mix(tint([.925,.915,.908]),[.45,.31,.31],.86*exp(-v*3.2)),s<0)
    def iris(r,x,y):
        q=np.arctan2(y-128,x-s*34)
        glow=clip(.5+.5*(y-128)/10,0,1)*(.86+.14*cos(29*q+sin(14*q)))
        c=mix(tint([.022,.007,.005]),[.315,.088,.021],glow)
        return mix(c,[.009,.003,.004],clip((r-.8)*7,0,1)+clip((.63-r)*22,0,1))
    ellipse("Iris"+tag,s*34,127.8,10.88,10.88,lambda x,y:eye(x,y)+.34,iris)
    for i,(dx,dy,r) in enumerate([(-3.5,-3.4,1.41),(3.9,3.1,.76)]):
        ellipse("Glint"+tag+str(i),s*34+dx,127.8+dy,r,r,lambda x,y:eye(x,y)+.8,[1,1,.98])
    # Rolled eyelid margins join the eyeball to the socket.
    for upper in (True,False):
        t,v=grid(82,13)
        x=s*(17+37*t)
        edge=top(t) if upper else bottom(t)
        y=edge+(-1 if upper else 1)*(5.5 if upper else 4.9)*v*sin(pi*t)**.45
        height=(eye(x,edge)+.18)*(1-v)**2+.95*sin(pi*v)*sin(pi*t)-.15*v
        color=mix(tint([.238,.061,.044] if upper else [.53,.213,.125]),tint([.482,.193,.118]) if upper else skin,v**.95)
        patch("Lid"+tag+str(upper),x,y,depth(x,y)+height,color,(s<0)!=upper)
    ink=[.035,.012,.009]
    band("Liner",s,17,54,lambda t:top(t)-3.35*t**.65*(1-t**20),lambda t:top(t)+2.44*sin(pi*t),lambda t,v:eye(s*(17+37*t),top(t))+.75,ink)
    band("Base",s,17,54,bottom,lambda t:bottom(t)+1.02*sin(pi*t)**.54,lambda t,v:eye(s*(17+37*t),bottom(t))+.32,[.245,.089,.056])
    for k in range(5):
        start=.685+.061*k
        yy=top(start)
        band("Lash"+str(k),s,17+37*start,17+37*start+5+.53*k,lambda t:yy-1.8-t*t*3.1,lambda t:yy+.14-t*t*3.1-1.94*t,lambda t,v:3.85,ink,18)
    def brow(t):return 103-6*sin(t*pi)-.3*t
    band("Arch",s,13,63,lambda t:brow(t)-2.51*sin(pi*t**.63)**.66,lambda t:brow(t)+4.6*sin(pi*t**.62)**.77,lambda t,v:.14+.39*sin(v*pi),[.127,.055,.036])
    # Fade brow hairs toward the bridge and break up the solid edge.
    browColor=parts['Arch'+tag+'C'].reshape(9,68,3)
    row,col=np.indices((9,68))
    browColor[:]=mix(browColor,skin,.34*exp(-col/6)+.16*(abs(row-4)/4)**3+.045*(1+cos(2*col+.83*row)))
    ellipse("Stud"+tag,s*73,159,2.2,2.2,lambda x,y:1.4,[.95,.68,.38])
t,v=grid(99,16)
x=(t-.5)*56
p=abs(2*t-1)
mid=184-7.5*p**2.24
for upper in [True,False]:
    h=(-6+1.36*cos(4*pi*t))*(1-p*p) if upper else 9.25*(1-p**1.78)
    y=mid+v*h
    col=mix(tint([.543,.057,.064] if upper else [.937,.121,.115]),[.91,.359,.253],v**2.1*.78)
    patch("Lip"+str(upper),x,y,depth(x,y)+(.04+2.55*sin(pi*(.19+.81*v)))*(1-p**2),col,upper)
patch("Smile",x,mid+(v-.5)*(1.31-.9*p),depth(x,mid)+1.85,[.239,.038,.029])
# Swept ribbon cross sections with fine longitudinal grooves.
def wave(tag,points,shade):
    t,a=grid(83,46)
    a*=2*pi
    x,y,z,w,h=np.moveaxis(spline(t,points),-1,0)
    dx=np.gradient(x,axis=1)
    dy=np.gradient(y,axis=1)
    length=np.maximum(1.e-4,np.hypot(dx,dy))
    radius=1+.006*cos(24*a+2*t)+.003*sin(41*a)
    width=w*radius*cos(a)
    pigment=(.78+.19*cos(14*a+2*t)+.09*sin(25*a)+.095*sin(6*a))[:,:,None]*tint(shade)
    xx=x-dy/length*width
    yy=y+dx/length*width
    if "sweep" not in tag:
        shift=np.interp(yy,[0,40,64,84,115,145,169,193,209,230,244,265],
            [0,3,12,14,6,9,13,21,16,0,-7,-4] if tag[0]=="-" else [0,3,10,9,4,4,0,-7,-10,0,1,-4])
        xx-=np.sign(xx)*shift*clip((abs(xx)-52)/46,0,1)
        xx-=np.sign(xx)*clip((abs(xx)-92)/30,0,1)*clip((yy-237)/19,0,1)*10
        if "curl" in tag:
            yy+=clip((abs(xx)-86)/43,0,1)*clip((yy-192)/30,0,1)*(5 if tag[0]=="-" else -3)
            yy+=G(abs(xx)-75,yy-244,29,19)*4
    else:
        yy+=G(abs(xx)-100,yy-128,35,28)*6
        xx-=np.sign(xx)*G(abs(xx)-115,yy-138,17,19)*(1 if tag[0]=="-" else 9)
    patch("Wave"+tag,xx,yy,z+h*radius*sin(a),pigment*tint([.72,.81,1.03]),True)
for s in [-1,1]:
    for j in range(8):
        q=j/7
        wave(str(s)+"back"+str(j),[(-s*7,15,-5,7,15),(s*23,23,-55+46*q,16,31),(s*(38+23*q),50,-82+70*q,22,39),(s*(32+48*q),74,-95+58*q,25,37),(s*(33+54*q),139,-108+76*q,21,40),(s*(28+51*q),195,-95+72*q,28,46),(s*(39+52*q),236-q*10,-79+60*q,22,26),(s*(55+63*q),250-22*q,-67+47*q,.15,.15)],[.091,.032,.017])
    for j in range(5):
        i=j/4
        wave(str(s)+"curl"+str(j),[(s*5,20,17,9,22),(s*(58+6*i),60,9+i*28,21,30),(s*(95-6*i),130,8+i*22,19,25),(s*(83-12*i),194,6+i*21,21,25),(s*(103-33*i),234+8*i,14+i*18,17,21),(s*(129-74*i**3),216+38*i,14+i*24,.25,.2)],[.123+.042*i,.044+.016*i,.025+.01*i])
    for j in range(4):
        i=j/3
        wave(str(s)+"sweep"+str(j),[(-s*5,44+i*10,48,1,2),(s*16,22+17*i,59+i*22,16,17),(s*48,31+20*i,54+i*27,23-i*9,24),(s*73,65+13*i,37+i*34,20-9*i,21),(s*94,116-3*i,27+29*i,11-4*i,13),(s*(122+1*i),140-i,30+i*19,.22,.3)],[.12+.033*i,.046+.013*i,.032+.008*i])
# Separate layers for the tailored portrait pose.
def tube(name,points,c):
    t,angle=grid(50,45)
    angle*=2*pi
    x,y,z,w,h=np.moveaxis(spline(t,points),-1,0)
    dx,dy=np.gradient(x,axis=1),np.gradient(y,axis=1)
    r=np.maximum(.0001,np.hypot(dx,dy))
    patch(name,x-dy/r*w*cos(angle),y+dx/r*w*cos(angle),z+h*sin(angle),c,True)
def loft(name,points,c,pleat=0):
    u,v=grid(128,70)
    a=(u-.5)*2*pi
    y,w,h,d=np.moveaxis(spline(v,points),-1,0)
    fold=pleat*sin(18*a+2*v)*sin(pi*v)**2
    x=(w+fold)*sin(a)
    z=d+(h+fold)*cos(a)
    if name=="Shirt":
        c=mix(tint(c),skin,clip((343-y-1.9*abs(x))*.66,0,1)*(z>0))
    if name in ("Trousers","Belt","Shirt"):
        x*=np.interp(y,[260,300,400,480,515,550,605,680],[.92,.96,.955,.92,.823,.846,.87,.98])
        x+=np.interp(y,[260,400,510,600],[0,4,5,3])
    patch(name,x,y,z,c)
cream=[.819,.818,.888]
cotton=[.705,.716,.804]
denim=[.047,.039,.061]
loft('Skin neck',[(174,32,36,-18),(219,26,40,-12),(257,31,45,-3),(289,38,59,-2),(330,5,60,6)],skin)
loft('Shirt',[(266,32,29,-14),(276,79,49,-9),(296,119,63,-4),(338,113,76,-1),(395,113,94,1),(460,97,80,0),(511,94,69,-3),(535,80,56,-6)],cotton,1.7)
loft('Trousers',[(515,92,76,-3),(552,98,77,-4),(606,124,86,-6),(683,131,88,-8)],denim,1)
loft('Belt',[(530,96,79,-3),(533,98,80,-3),(547,100,81,-3),(550,98,79,-3)],[.29,.082,.028])
def panel(name,rows,color):
    u,v=grid(18,38)
    x,y,z,w,b,h=np.moveaxis(spline(v,rows),-1,0)
    patch(name,x*(1-u)+u*w,y*(1-u)+u*b,z*(1-u)+u*h+2*sin(pi*u),color)
panel('Button placket',[(-8,329,74,8,328,74),(-6,377,96,10,377,96),(-6,417,97,10,417,97),(-6,467,85,10,467,85)],cream)
for y,z in [(373,99),(416,100),(449,93)]:
    tube('Button'+str(y),[(3,y-5,z,.1,.1),(3,y-3,z,4,2),(3,y,z,5,3),(3,y+3,z,4,2),(3,y+5,z,.1,.1)],cream)
gold=[.912,.621,.347]
for s in [-1,1]:
    k=str(s)
    tube("Ear"+k,[(s*73,126,12,2,2),(s*77,138,16,10,10),(s*70,161,22,6,7),(s*68,165,24,1,2)],skin)
    tube("Buckle"+k,[(s*16+6,530,80,2,2),(s*16+6,540,80,2,2),(s*16+6,550,80,2,2)],gold)
    tube("Bar"+k,[(-11,540+s*10,80,2,2),(23,540+s*10,80,2,2)],gold)
    tube("Loop"+k,[(s*55,525,60,5,3),(s*56,551,60,5,3)],denim)
    panel("Collar"+k,[(s*29,239,-5,s*31,241,2),(s*29,258,34,s*49,266,35),(s*23,282,57,s*63,295,61),(s*72,311,65,s*73,311,65)],cream)
    panel("Fold"+k,[(s*28,258,35,s*34,259,43),(s*24,283,57,s*41,285,60),(s*12,310,72,s*29,310,74),(0,333,78,s*11,338,82)],cream)
    tube("Sleeve"+k,[(s*86+4,294,-4,9,12),(s*104+5,320,0,33,45),(s*108+6,372,12,35,46),(s*106+6,438,40,36,47),(s*100,489,76,36,42),(s*95,512,91,25,25)],cotton)
    tube("Cuff"+k,[(s*109+6,449,44,33,49),(s*111+6,462,64,36,49),(s*112+6,490,104,35,46),(s*108+6,511,106,28,40),(s*103+6,519,110,20,28),(s*99+6,522,110,7,13)],cream)
    z=165 if s==1 else 129
    y=495 if s==1 else 510
    tube("Skin arm"+k,[(s*107+6,y-9,z-68,7,10),(s*97+6,y-2,z-23,22,23),(s*60+6,y-5,z,24,27),(6,480 if s==1 else 501,z,20,22),(-s*58+6,470,z-14,15,16),(-s*79+6,454,z-21,13,12)],skin)
    tube("Skin palm"+k,[(-s*53+6,471,z-16,12,12),(-s*79+6,454,z-19,18,18),(-s*97+6,442,z-23,22,17),(-s*110+6,442,z-32,15,10)],skin)
    for j in range(4):
        x=[150,153,148,141][j]
        yy=413+13*j+(5 if s==1 else 0)
        tube("Skin finger"+k+str(j),[(-s*89+6,yy+13,z-29,5,7),(-s*108+6,yy+2,z-28,6.7,8),(-s*124+6,yy,z-25,6.2,7),(-s*(x-9)+6,yy+10,z-32,5.6,6),(-s*x+6,yy+19,z-39,3.9,4),(-s*(x+2)+6,yy+22,z-43,.45,.3)],skin)

out=Path(__file__).resolve().parents[1]/'art/characters'
np.savez(out/'Mira-next.npz',**parts)
(out/'Mira-next.npz').replace(out/'Mira-sculpt.npz')
