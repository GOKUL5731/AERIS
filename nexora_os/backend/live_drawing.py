"""Generate editable Paint documents from trusted geometry or inert, bounded shapes.

Petals follow polar rose lobes https://mathworld.wolfram.com/RoseCurve.html
Heart parameterization https://mathworld.wolfram.com/HeartCurve.html
"""
import math
import re
import secrets
import subprocess
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageColor, PngImagePlugin

ROOT = Path.home()/"Pictures"/"Aeris"
COLORS = {"pink":"#f36b95","red":"#df344c","yellow":"#ffc027","orange":"#fa8536",
          "purple":"#a884ef","blue":"#528de3","white":"#ffffff","green":"#49ac80"}
N = 1000
S = 2


def blend(a,b,t):
    return tuple(round(x*(1-t)+y*t) for x,y in zip(ImageColor.getrgb(a),ImageColor.getrgb(b)))


class Canvas:
    def __init__(self):
        self.paths=[]
        self.image=Image.new("RGB",(N*S,N*S),"#fff9ec")
        self.draw=ImageDraw.Draw(self.image)

    def shape(self,kind,points,color,width=4):
        if kind=="ellipse" and len(points)==2:
            (a,b),(u,v)=points
            self.paths.append([((a+u+(u-a)*math.cos(i*math.pi/18))/2,
                                (b+v+(v-b)*math.sin(i*math.pi/18))/2) for i in range(37)])
        elif kind=="rectangle" and len(points)==2:
            (a,b),(u,v)=points
            self.paths.append([(a,b),(a,v),(u,v),(u,b),(a,b)])
        else:
            self.paths.append(points+points[:1] if kind=="polygon" else points)
        pts=[(round(x*S),round(y*S)) for x,y in points]
        if kind=="line":
            self.draw.line(pts,fill=color,width=width*S,joint="curve")
        elif kind=="polygon":
            self.draw.polygon(pts,fill=color)
        elif kind in ("rectangle","ellipse"):
            (x,y),(u,v)=pts
            getattr(self.draw,kind)((min(x,u),min(y,v),max(x,u),max(y,v)),fill=color)
        else:
            raise ValueError("Unsupported shape")

    def disk(self,x,y,r,color):
        self.shape("ellipse",[(x-r,y-r),(x+r,y+r)],color)


def flower(c,x,y,r,color,count):
    sin,cos,pi=math.sin,math.cos,math.pi
    green="#236960"
    def stem(t):
        return (x+r*.12*sin(t*6),y+(910-y)*t)
    c.shape("line",[stem(t/100) for t in range(101)],green,16)
    for t,side in ((.68,-1),(.87,1)):
        a,b=stem(t)
        length=r*.74
        def point(u,v):
            return a+side*length*u,b-length*(u*.75+v)
        c.shape("polygon",[point(i/80,sign*.24*sin(pi*i/80)) for sign in (1,-1)
                            for i in (range(81) if sign==1 else range(80,-1,-1))],
                green if side==1 else "#3e9782")
        c.shape("line",[point(0,0),point(.85,.01)],"#a8d884",4)
    for layer in (0,1):
        for j in range(count):
            angle=(j+layer*.5)*2*pi/count-pi/2
            def lobe(t,scale=1):
                theta=angle+t*pi/count
                radius=r*(.15+.85*max(0,cos(t*pi/2))**.46)*scale*(1-.24*layer)
                return x+radius*cos(theta),y+radius*sin(theta)
            shade=blend(color,"#8a1641",.18 if layer==0 else .02)
            c.shape("polygon",[(x,y)]+[lobe(i/60) for i in range(-60,61)],shade)
            for k in range(9):
                c.shape("polygon",[(x,y)]+[lobe(i/55,.97-k*.063) for i in range(-52,53)],
                        blend(color,"#fff4df",.04+.04*k))
            c.shape("line",[lobe(0,.28),lobe(0,.74)],"#ffedcd",3)
    c.disk(x,y,.305*r,"#793e39")
    c.disk(x,y,.269*r,"#ffbb32")
    for j in range(106):
        a=j*pi*(3-5**.5)
        d=r*.023*j**.5
        c.disk(x+d*cos(a),y+d*sin(a),r*.016,"#9e502b" if j<74 else "#ffe582")


def is_bicycle(subject):
    # "Cycle" also occurs in science diagrams. Only treat it as the vehicle
    # when the modifiers describe the bike or the drawing itself.
    if re.search(r"\b(?:bicycle|pushbike|bike)\b|சைக்கிள்",subject):
        return not re.search(r"\b(?:motor|dirt|sports|electric motor)\b",subject)
    return bool(re.fullmatch(
        r"(?:(?:a|my|the|simple|city|mountain|road|racing|pedal|vintage|kids|cool|beautiful|"
        r"black|white|grey|gray|teal|pink|red|orange|blue|yellow|purple|green|line|art|sketch|of) +)*"
        r"(?:cycle|bi-cycle|push cycle|saikil|saikkil)(?: drawing| sketch)?",subject))


def bicycle(c, color, outline):
    ink, steel, leather = "#172b36", "#587581", "#a44d2e"
    rear, front, hub = (207,580), (793,580), (454,591)
    seat, head, crown = (377,360), (673,360), (696,420)

    def stroke(points, shade=ink, width=6):
        c.shape("line",points,shade,width)

    def ring(center,radius,shade,width):
        x,y=center
        stroke([(x+radius*math.cos(i*math.pi/48),y+radius*math.sin(i*math.pi/48))
                for i in range(97)],shade,width)

    if not outline:
        c.shape("ellipse",[(25,752),(975,776)],"#eddfc8")
    for wheel in (rear,front):
        x,y=wheel
        ring(wheel,177,ink,18)
        if not outline:
            ring(wheel,170,"#e6ac69",5)
        ring(wheel,161,steel,4)
        spokes=6 if outline else 12
        for i in range(spokes):
            angle=(i+.5)*math.pi/spokes
            a,b=160*math.cos(angle),160*math.sin(angle)
            stroke([(x-a,y-b),(x+a,y+b)],"#9daeb0",2)
        c.disk(x,y,13,ink)
    # Chain, far crank, seat post and stem.
    stroke([(207,564),(454,551)],steel,5)
    stroke([(207,596),(454,631)],steel,5)
    stroke([hub,(411,537)],ink,10)
    stroke([(388,537),(434,537)],ink,12)
    stroke([seat,(353,287)],steel,12)
    stroke([head,(648,294),(695,268)],steel,12)
    # A connected diamond frame and curved fork.
    for points,width in [([rear,seat,head,crown,hub,rear],15),([seat,hub],18),
                         ([crown,(743,545),(758,567),front],13)]:
        if not outline:
            stroke(points,ink,width+4)
        stroke(points,color,width)
    c.shape("polygon",[(297,271),(320,266),(369,275),(420,277),(424,288),
                       (402,297),(348,296),(311,304),(298,294)],leather)
    stroke([(300,290),(311,304),(348,296),(410,294)],ink,6)
    stroke([(651,251),(701,270),(716,268),(733,248),(758,242)],ink,10)
    stroke([(647,250),(678,262)],leather,16)
    stroke([(733,248),(766,240)],leather,16)
    stroke([(695,270),(736,294),(736,338),crown],steel,3)
    ring(hub,40,ink,8)
    ring(hub,29,steel,4)
    for x,y in (rear,front,hub):
        c.disk(x,y,10,ink)
        if not outline:
            c.disk(x,y,5,"#faf5db")
    stroke([hub,(497,645)],ink,11)
    stroke([(474,645),(520,645)],ink,14)
    if not outline:
        stroke([(480,645),(514,645)],"#ffba50",5)
        stroke([(407,360),(472,360)],"#fff1d6",15)
        stroke([(423,360),(431,360)],color,15)


def render(subject,planner=None,*,outline=False,plan=None,paint=None):
    c=Canvas()
    subject=subject.casefold().strip().rstrip(".!?")
    words=re.findall(r"[a-z]+",subject)
    color=paint or next((COLORS[w] for w in words if w in COLORS),None)
    if is_bicycle(subject):
        finishes = {"black":"#34434e", "teal":"#138888", "gray":"#87949e", "grey":"#87949e"}
        bicycle(c, color or next((finishes[w] for w in words if w in finishes), "#0a9695"), outline)
    elif set(words)&{"flower","flowers","sunflower","daisy","rose","bouquet","poo"}:
        many="flowers" in words or "bouquet" in words
        yellow="sunflower" in words
        for x,y,r in ([(204,480,182),(790,480,182),(500,300,246)] if many else [(500,360,312)]):
            flower(c,x,y,r,color or ("#ffad09" if yellow else "#ed577c"),16 if yellow else 9)
    elif "heart" in words:
        angles=[math.pi*i/320 for i in range(641)]
        c.shape("polygon",[(500+384*math.sin(t)**3,450-24*(13*math.cos(t)-5*math.cos(2*t)
                  -2*math.cos(3*t)-math.cos(4*t))) for t in angles],color or COLORS["red"])
    elif "star" in words:
        c.shape("polygon",[(500+(420 if i%2==0 else 180)*math.sin(i*math.pi/5),
                           520-(420 if i%2==0 else 180)*math.cos(i*math.pi/5)) for i in range(10)],
                color or COLORS["yellow"])
    elif "circle" in words:
        c.disk(500,500,355,color or COLORS["blue"])
    elif "house" in words or "home" in words:
        c.disk(800,185,96,"#ffce56")
        c.shape("ellipse",[(-100,765),(1100,1120)],"#92c985")
        c.shape("rectangle",[(212,413),(788,835)],"#edc198")
        c.shape("rectangle",[(655,203),(739,400)],"#774d49")
        c.shape("polygon",[(110,455),(500,135),(890,455)],color or "#c54e3b")
        c.shape("rectangle",[(430,560),(570,835)],"#21615f")
        c.disk(545,704,11,"#ffd270")
        for x in (315,685):
            c.shape("rectangle",[(x-70,540),(x+70,700)],"#fff9ec")
            c.shape("rectangle",[(x-58,552),(x+58,688)],"#81bacc")
            c.shape("line",[(x,552),(x,690)],"#fff9ec",9)
            c.shape("line",[(x-58,620),(x+58,620)],"#fff9ec",9)
    elif planner:
        shapes=planner(subject)
        if not isinstance(shapes,list) or not 1<=len(shapes)<=36:
            raise ValueError("Invalid scene")
        for row in shapes:
            if isinstance(row,dict):
                kind,coords=row.get("kind"),row.get("points")
                if not isinstance(coords,list) or (kind=="triangle" and len(coords)!=6):
                    raise ValueError("Invalid vertices")
                if kind=="triangle":
                    kind="polygon"
                elif kind in ("rectangle","ellipse"):
                    coords=coords[:4]
                row=[kind,row.get("color"),coords]
            if not isinstance(row,list) or len(row)!=3:
                raise ValueError("Invalid row")
            kind,hexcode,coords=row
            if not isinstance(hexcode,str) or not re.fullmatch("#[0-9a-fA-F]{6}",hexcode):
                raise ValueError("Invalid color")
            if isinstance(coords,list) and 2<=len(coords)<=40 and all(
                    isinstance(pt,list) and len(pt)==2 and all(type(n)==int and 0<=n<=N for n in pt)
                    for pt in coords):
                if kind in ("ellipse","rectangle"):
                    xs,ys=zip(*coords)
                    coords=[min(xs),min(ys),max(xs),max(ys)]
                else:
                    coords=[v for pair in coords for v in pair]
            if (not isinstance(coords,list) or not 4<=len(coords)<=80 or len(coords)%2
                    or any(type(n)!=int or not 0<=n<=N for n in coords)
                    or (kind=="polygon" and len(coords)<6)
                    or (kind in ("ellipse","rectangle") and len(coords)!=4)):
                raise ValueError("Invalid coordinates")
            c.shape(kind,list(zip(coords[::2],coords[1::2])),hexcode,10)
    else:
        raise ValueError("No drawing plan")
    if plan is not None:
        plan.extend(c.paths)
    if outline:
        return c.paths
    return c.image.resize((N,N),Image.Resampling.LANCZOS)


def save(subject, image):
    ROOT.mkdir(exist_ok=True, parents=True)
    name=re.sub("[^a-z0-9]+","-",subject.lower()).strip("-")[:36]
    path=ROOT/f"Aeris-{name}-{secrets.token_hex(4)}.png"
    meta=PngImagePlugin.PngInfo()
    meta.add_text("Software","Aeris")
    with path.open("xb") as f:
        image.save(f,format="PNG",pnginfo=meta)
    with Image.open(path) as check:
        if check.tobytes()!=image.tobytes() or len(check.getcolors(2) or [])==1:
            raise OSError("PNG verification failed")
    return path


class DrawingResult(str):
    """Only attach pixels captured from this draw, never a path parsed from chat."""

    def __new__(cls, message, image, paths, source, verified, reference=None):
        from io import BytesIO
        from base64 import b64encode

        def preview(frame):
            frame = frame.convert("RGB")
            frame.thumbnail((800,800),Image.Resampling.LANCZOS)
            buf = BytesIO()
            frame.save(buf,format="PNG")
            if buf.tell()>400000:
                buf = BytesIO()
                frame.save(buf,format="JPEG",quality=85)
                return "data:image/jpeg;base64," + b64encode(buf.getvalue()).decode("ascii")
            return "data:image/png;base64," + b64encode(buf.getvalue()).decode("ascii")

        item = super().__new__(cls,message)
        item.verified = verified
        item.frame = image.convert("RGB")
        if reference is None:
            reference = Image.new("RGB",(600,600),"#112333")
            pen = ImageDraw.Draw(reference)
            for path in paths:
                if len(path)>1:
                    pen.line([(15+x*.57,15+y*.57) for x,y in path],fill="#89d8e7",width=2)
        item.drawing = dict(output=preview(image), reference=preview(reference), source=source,
                            width=image.width, height=image.height, paths=len(paths))
        return item


def reference_request(subject):
    return bool(re.fullmatch(
        r"(?:(?:from|using|based on|of) )?(?:(?:a|an|this|my|the) )?(?:reference )?(?:photo|picture|image|reference)(?: file)?",
        subject.lower().strip(" .!?")))


def from_reference(path):
    import cv2
    import numpy as np
    from PIL import ImageOps

    if path.stat().st_size > 16000000:
        raise ValueError("Choose a reference smaller than 16 MB.")
    with Image.open(path,formats=("JPEG","PNG","WEBP")) as raw:
        if raw.width*raw.height>20000000:
            raise ValueError("Choose a reference up to 20 megapixels.")
        frame = ImageOps.exif_transpose(raw).convert("RGBA")
    frame.thumbnail((930,930),Image.Resampling.LANCZOS)
    ref = Image.new("RGB",(1000,1000),"white")
    ref.paste(frame,((1000-frame.width)//2,(1000-frame.height)//2),frame)
    gray = np.array(ref.convert("L"))
    edges = cv2.Canny(cv2.GaussianBlur(gray,(5,5),1.3),45,125)
    contours,_ = cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    paths = []
    seen = set()
    for contour in sorted(contours,key=lambda c:cv2.arcLength(c,True),reverse=True):
        length = cv2.arcLength(contour,True)
        if length < 48 or len(paths)>=72:
            break
        box = tuple(round(n/10) for n in cv2.boundingRect(contour))
        if box in seen:
            continue
        points = cv2.approxPolyDP(contour,max(2.5,length*.003),True).reshape(-1,2).tolist()
        if len(points)<2 or sum(map(len,paths))+len(points)+1>2100:
            continue
        seen.add(box)
        paths.append(points+points[:1])
    if not paths:
        raise ValueError("No distinct edges found. Try a higher contrast picture.")
    return ref, paths, Image.fromarray(255-edges).convert("RGB")


def draw(subject,check_stop,planner,reference=None):
    check_stop()
    paths=[]
    if reference:
        ref,paths,image=reference
        source="Your selected image · Local edge tracing"
    else:
        ref=None
        source="Built-in bicycle geometry" if is_bicycle(subject) else "Built-in geometry"
        def make_plan(prompt):
            nonlocal source
            source="AI shape plan from your prompt"
            return planner(prompt)
        image=render(subject,make_plan,plan=paths)
        if is_bicycle(subject):
            paths=render(subject,outline=True)
    return publish(subject, image, paths, source, ref, check_stop)


def publish(subject, image, paths, source, ref, check_stop):
    import win32gui
    from backend.presence import app_windows,executable
    check_stop()
    path=save(subject,image)
    def result(ok, message):
        reply = DrawingResult(message+"\n"+str(path),image,paths,source,ok,ref)
        reply.subject = subject
        return ok, reply
    check_stop()
    try:
        subprocess.Popen([str(executable("paint")),str(path)],shell=False)
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            check_stop()
            for window in app_windows("paint")[0]:
                if path.stem.casefold() in win32gui.GetWindowText(window).casefold():
                    return result(True,"Saved the drawing and opened it in Paint.")
            time.sleep(.2)
    except OSError:
        pass
    return result(False,"Saved and checked the PNG. I couldn't verify the Paint window.")
