import json, struct, numpy as np
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = root / "frontend/public/aeris-mira.vrm"
raw = source.read_bytes()
n = struct.unpack_from("<I", raw, 12)[0]
g = json.loads(raw[20 : 20 + n])
data = bytearray(raw[28 + n :])
prims = g["meshes"][0]["primitives"]


def read(i):
    a = g["accessors"][i]
    v = g["bufferViews"][a["bufferView"]]
    return (
        np.frombuffer(
            data,
            dtype={5126: "f", 5123: "H", 5121: "B", 5125: "I"}[a["componentType"]],
            count=a["count"] * dict(VEC3=3, VEC4=4, SCALAR=1, VEC2=2)[a["type"]],
            offset=v.get("byteOffset", 0) + a.get("byteOffset", 0),
        )
        .reshape(a["count"], -1)
        .copy()
    )


# Build new skinned garments in Mira's bind pose. Keep the source VRM intact.
import io
from PIL import Image, ImageDraw, ImageFont
from math import sin, cos, pi, exp

bones = g["extensions"]["VRMC_vrm"]["humanoid"]["humanBones"]


def joint(name):
    return g["skins"][0]["joints"].index(bones[name]["node"])


def append(blob):
    data.extend(bytes(-len(data) % 4))
    g["bufferViews"].append(dict(buffer=0, byteOffset=len(data), byteLength=len(blob)))
    data.extend(blob)
    return len(g["bufferViews"]) - 1


def attr(values, kind, code=5126):
    arr = np.asarray(values, dtype={5126: "<f4", 5123: "<u2"}[code])
    info = dict(
        bufferView=append(arr.tobytes()), componentType=code, count=len(arr), type=kind
    )
    if kind == "VEC3":
        info.update(min=arr.min(0).tolist(), max=arr.max(0).tolist())
    g["accessors"].append(info)
    return len(g["accessors"]) - 1


def material(name, color, texture=None):
    p = dict(baseColorFactor=[*color, 1], metallicFactor=0, roughnessFactor=0.91)
    if texture:
        stream = io.BytesIO()
        texture.save(stream, format="PNG")
        g["images"].append(
            dict(bufferView=append(stream.getvalue()), mimeType="image/png")
        )
        g["textures"].append(dict(source=len(g["images"]) - 1))
        p["baseColorTexture"] = dict(index=len(g["textures"]) - 1)
    g["materials"].append(dict(name=name, doubleSided=True, pbrMetallicRoughness=p))
    return len(g["materials"]) - 1


# UV artwork for the center panel. Arch each glyph along the chest.
fabric = Image.new("RGB", (2048, 1024), "#632337")
draw = ImageDraw.Draw(fabric)
for label, size, y, spacing in [("BROOKLYN", 109, 377, 62), ("NEW YORK", 36, 492, 26)]:
    font = ImageFont.truetype("C:/Windows/Fonts/ROCKB.TTF", size)
    for i, c in enumerate(label):
        x = (i - (len(label) - 1) / 2) * spacing
        draw.text(
            (1024 + x, y + int(41 * (x / 231) ** 2)),
            c,
            font=font,
            anchor="mm",
            fill="#fff6ed",
        )
# Fine irregular yarn and mottled dye across the cotton.
rng=np.random.default_rng(84)
def cotton(tex,strength):
    arr=np.array(tex,dtype=float)
    h,w=arr.shape[:2]
    m=rng.normal(0,strength,(h,w))
    m+=rng.normal(0,.015,(1,w))+rng.normal(0,.014,(h,1))
    return Image.fromarray(np.clip(arr*(1+m[:,:,None]),0,255).astype("uint8"))
fabric=cotton(fabric,.052)
top = material("Brooklyn varsity print", [1] * 3, fabric)
wine = material("Burgundy fleece", [0.115, 0.016, 0.032])
rib = material("Burgundy rib knit", [0.083, 0.007, 0.018])
lining = material("Hood lining", [0.043, 0.004, 0.009])
stripe = Image.new("RGB", (1024, 512), "#b7b3b8")
for x in (362, 662):
    d = ImageDraw.Draw(stripe)
    d.rectangle((x - 22, 0, x + 22, 511), fill="#faf7ed")
    d.rectangle((x - 11, 0, x + 11, 511), fill="#26222a")
pants = material("Double piping", [1] * 3, cotton(stripe,.066))
grey = material("Jogger waistband", [0.425, 0.40, 0.43])


def blend(y, points):
    for (a, u), (b, v) in zip(points, points[1:]):
        if y <= b:
            t = max(0, (y - a) / (b - a))
            return [joint(u), joint(v), 0, 0], [1 - t, t, 0, 0]
    return [joint(points[-1][1]), 0, 0, 0], [1, 0, 0, 0]


def body(y):
    return blend(
        y, [(0.91, "hips"), (0.99, "spine"), (1.08, "chest"), (1.19, "upperChest")]
    )


# Quad strips with shared seam normals, smooth joint transitions and cloth gathers.
def surface(mat, rows, point, reverse=False, closed=True, N=48):
    xyz = []
    uv = []
    joints = []
    weights = []
    idx = []
    # Subdivide profiles with corner cutting, then drape each ring around the limb.
    if isinstance(rows[0], tuple):
        for _ in range(2):
            rows = (
                [rows[0]]
                + [
                    tuple(a * t + b * (1 - t) for a, b in zip(l, r))
                    for l, r in zip(rows, rows[1:])
                    for t in (0.75, 0.25)
                ]
                + [rows[-1]]
            )
    colors = []
    for i, r in enumerate(rows):
        for j in range(N + 1):
            p, t, (a, b) = point(r, j / N)
            shade = 1
            if point.__name__ in ("leg", "arm", "trunk"):
                v = r[0]
                if point.__name__ == "leg":
                    shade = (
                        0.94
                        - 0.31 * exp(-(((v - 0.817) / 0.04) ** 2))
                        - 0.24 * exp(-(((v - 0.142) / 0.017) ** 2))
                    )
                elif point.__name__ == "arm":
                    shade = (
                        0.94
                        - 0.27 * exp(-(((v - 0.44) / 0.016) ** 2))
                        - 0.21 * exp(-(((v - 0.312) / 0.018) ** 2))
                    )
                else:
                    shade = (
                        1
                        - 0.32 * exp(-(((v - 1.264) / 0.033) ** 2))
                        - 0.28 * exp(-(((v - 0.854) / 0.02) ** 2))
                    )
            colors.append([shade] * 3)
            xyz.append(p)
            uv.append(t)
            joints.append(a)
            weights.append(b)
            k = len(xyz) - 1
            if i and j:
                idx.extend([[k - N - 2, k - N - 1, k], [k - N - 2, k, k - 1]])
    tri = np.array(idx)[:, ::-1] if reverse else np.array(idx)
    pos = np.array(xyz)
    normals = np.zeros_like(pos)
    a, b, c = pos[tri].transpose(1, 0, 2)
    for col in tri.T:
        np.add.at(normals, col, np.cross(b - a, c - a))
    if closed:
        for k in range(0, len(pos), N + 1):
            normals[k] = normals[k + N] = normals[k] + normals[k + N]
    normals /= np.maximum(1e-9, np.linalg.norm(normals, axis=1, keepdims=True))
    at = dict(
        COLOR_0=attr(colors, "VEC3"),
        POSITION=attr(pos, "VEC3"),
        NORMAL=attr(normals, "VEC3"),
        TEXCOORD_0=attr(uv, "VEC2"),
        JOINTS_0=attr(joints, "VEC4", 5123),
        WEIGHTS_0=attr(weights, "VEC4"),
    )
    prims.append(
        dict(
            attributes=at,
            indices=attr(tri.flatten(), "SCALAR", 5123),
            material=mat,
            mode=4,
        )
    )


# Remove old uniform and leg surfaces under the joggers.
skin, _, shoes, _, hair = prims
prims[:] = [skin, shoes, hair]
p = read(skin["attributes"]["POSITION"])
f = read(skin["indices"]).reshape(-1, 3)
x, y, z = p[f].mean(axis=1).T
skin["indices"] = attr(
    f[((y > 1.238) & (abs(x)<.072) | (y>1.35)) | ((abs(x) > 0.52) & (y > 1.2))].flatten(), "SCALAR", 5123
)
# Build complete sneakers, weighted to the existing foot joints.
prims.remove(shoes)
canvas=material("Dove canvas",[.67,.666,.70])
rubber=material("Foam sole",[.97,.96,.965])
binding=material("Foxing",[.45,.44,.49])
thread=material("Top stitch",[.16,.028,.046])
for sign,side in [(1,"left"),(-1,"right")]:
    foot=([joint(side+"Foot"),0,0,0],[1,0,0,0])
    def shoe(row,u):
        y,width,depth,center=row
        t=2*pi*(u-.5)
        def curve(x):
            return np.sign(x)*abs(x)**.74
        return (sign*.077+width*curve(sin(t))*(1+.09*cos(t)),y,center+depth*curve(cos(t))),(u,y),foot
    surface(rubber,[(.001,.001,.001,.03),(.002,.048,.113,.031),(.006,.051,.116,.031),(.024,.051,.116,.031),(.027,.049,.114,.031)],shoe)
    surface(binding,[(.024,.051,.116,.031),(.028,.051,.116,.031),(.03,.05,.114,.031)],shoe)
    surface(canvas,[(.027,.05,.115,.031),(.044,.049,.114,.031),(.058,.047,.103,.024),(.065,.042,.088,.014),(.084,.04,.076,.004),(.115,.042,.061,-.006),(.12,.03,.05,-.006),(.12,.001,.001,0)],shoe)
    for i in range(4):
        def lace(x,u):
            t=u*2*pi
            return (sign*.077+x,.067+.008*i-.007*(x/.031)**2+.003*cos(t),.104-.011*i+.003*sin(t)+x*.06*(-1)**i),(u,x),foot
        surface(rubber,np.linspace(-.031,.031,14),lace,N=10)
def trunk(r, u):
    y, w, d = r
    t = 2 * pi * (u - 0.5)
    s = 1 + 0.015 * cos(9 * t + 16 * y) + 0.022 * sin(6 * t - 19 * y)
    gather = exp(-(((y - 0.90) / 0.065) ** 2))
    s += gather * (0.042 * sin(15 * t + 28 * y) + 0.026 * cos(24 * t - 44 * y))
    dip = max(0, cos(t)) ** 16 * max(0, y - 1.19) * 0.72
    return (
        (
            s * w * sin(t),
            y - dip + 0.009 * sin(4 * t + 11 * y) * gather,
            0.006 + s * d * cos(t),
        ),
        (u, (1.36 - y) / 0.53),
        body(y),
    )


surface(
    rib,
    [
        (0.816, 0.161, 0.121),
        (0.825, 0.171, 0.132),
        (0.854, 0.173, 0.134),
        (0.862, 0.156, 0.12),
    ],
    trunk,
)
surface(
    top,
    [
        (0.851, 0.161, 0.124),
        (0.864, 0.184, 0.134),
        (0.89, 0.19, 0.139),
        (0.915, 0.177, 0.137),
        (0.927, 0.18, 0.134),
        (0.94, 0.181, 0.137),
        (0.99, 0.171, 0.136),
        (1.07, 0.164, 0.132),
        (1.16, 0.17, 0.145),
        (1.21, 0.17, 0.146),
        (1.27, 0.163, 0.119),
        (1.305, 0.14, 0.098),
        (1.326, 0.089, 0.075),
        (1.33, 0.045, 0.044),
    ],
    trunk,
)


# Open hood, folded rim, with the two fronts overlapping below the throat.
def hood(r,u):
    h,w,d=r
    t=2*pi*(u-.5)
    front=max(0,cos(t))
    side=abs(sin(t))
    drop=front**5
    tip=front**20
    y=h-(h-1.237)*drop-.009*tip+.006*sin(4*t)
    z=-.026+d*cos(t)+.045*drop
    return (w*sin(t),y,z),(u,h),body(1.3)
surface(wine,[(1.264,.125,.119),(1.28,.162,.138),(1.29,.167,.139),(1.296,.156,.13),(1.308,.165,.14),(1.34,.148,.132),(1.367,.131,.125),(1.377,.129,.129),(1.382,.122,.12)],hood)
surface(lining,[(1.382,.122,.12),(1.373,.117,.114),(1.341,.103,.102),(1.299,.078,.08),(1.265,.048,.052)],hood)
def piping(t,u):
    (x,y,z),uv,b=hood((1.29,.167,.139),.5+t/(2*pi))
    return (x+.003*sin(t)*sin(2*pi*u),y+.003*cos(2*pi*u),z+.003*cos(t)*sin(2*pi*u)),uv,b
surface(rib,np.linspace(-pi,pi,110),piping,N=10)

def pocket(r, u):
    y, w, d = r
    t = w * (u - 0.5)
    return (
        (
            0.18 * sin(t),
            y + 0.005 * cos(5 * t),
            0.023 + d * cos(t) + 0.004 * sin(8 * t + 38 * y),
        ),
        (u, y),
        body(y),
    )


surface(
    material("Pocket", [0.103, 0.009, 0.024]),
    [
        (0.855,1.46,.096),(.865,1.48,.122),
        (0.89, 1.64, 0.14),
        (0.91, 1.6, 0.138),
        (0.99, 1.11, 0.137),
        (1.017, 1.08, 0.134),
        (1.027, 1.06, 0.102),
    ],
    pocket,
    closed=False,
)
for sign, side in [(1, "left"), (-1, "right")]:

    def edge(y,u):
        a=(y-.905)/.12
        theta=sign*(.80-.27*a)
        t=2*pi*u
        return (.18*sin(theta)+.003*sin(t),y,.024+.138*cos(theta)+.004*sin(8*theta+38*y)+.003*cos(t)),(u,y),body(y)
    surface(rib,np.linspace(.905,1.012,28),edge,N=10)
    def arm(r, u):
        a, w = r
        t = 2 * pi * u
        radius = w * (1 + 0.061 * sin(5 * t + 36 * a) + 0.027 * cos(7 * t - 28 * a))
        fold = a + 0.022 * sin(t + 24 * a + sign) + 0.012 * sign * cos(t - 19 * a)
        radius += 0.009 * sin(102 * fold + sign) * exp(-(((a - 0.41) / 0.108) ** 2))
        radius -= 0.015 * exp(-(((fold - 0.388) / 0.012) ** 2))
        return (
            (sign * a, 1.293 + radius * cos(t), 0.004 + radius * sin(t)),
            (u, a),
            blend(
                a,
                [
                    (0.05, "upperChest"),
                    (0.14, side + "UpperArm"),
                    (0.275, side + "UpperArm"),
                    (0.38, side + "LowerArm"),
                ],
            ),
        )

    surface(
        wine,
        [
            (0.045, 0.039),
            (0.085, 0.057),
            (0.109, 0.062),
            (0.127, 0.065),
            (0.146, 0.069),
            (0.18, 0.076),
            (0.24, 0.063),
            (0.29, 0.07),
            (0.312, 0.068),
            (0.345, 0.084),
            (0.366, 0.073),
            (0.39, 0.082),
            (0.422, 0.076),
            (0.44, 0.068),
            (0.454, 0.078),
            (0.48, 0.078),
            (0.497, 0.065),
            (0.513, 0.048),
        ],
        arm,
        sign < 0,
    )
    surface(
        rib,
        [(0.496, 0.047), (0.505, 0.052), (0.544, 0.046), (0.553, 0.031)],
        arm,
        sign < 0,
    )

    def leg(r, u):
        y, w, d = r
        t = 2 * pi * (u - 0.5)
        s = 1 + 0.035 * sin(6 * t + 12 * y) + 0.023 * cos(9 * t - 17 * y)
        # Folds spiral over the ankle, tapering to long pleats above the knee.
        h = y + 0.056 * sign * sin(t + 7 * y) + 0.010 * sin(3 * t - 8 * y)
        s += 0.086 * cos(5 * t + 4 * y + sign) + 0.023 * sin(11 * t + 16 * y)
        s += 0.089 * sin(77 * h + sign) * exp(-(((y - 0.166) / 0.106) ** 2))
        s -= 0.15 * exp(-(((h - 0.208) / 0.019) ** 2))
        s -= 0.057 * exp(-(((h - 0.51) / 0.024) ** 2))
        a = 0.077
        if y > 0.71 and sign * sin(t) < 0:
            w += min(0.044, (y - 0.71) * 0.44)
            d += min(0.017, (y - 0.71) * 0.19)
        return (
            (
                sign * a + w * s * sin(t),
                y + 0.031 * cos(t + y * 11 + sign) * max(0, 1 - y * 3),
                0.008 + d * s * cos(t),
            ),
            (u if (u - 0.5) * sign > 0 else 0.5, y),
            blend(
                y,
                [
                    (0.35, side + "LowerLeg"),
                    (0.45, side + "LowerLeg"),
                    (0.58, side + "UpperLeg"),
                    (0.8, side + "UpperLeg"),
                    (0.91, "hips"),
                ],
            ),
        )

    surface(
        pants,
        [
            (0.064, 0.055, 0.065),
            (0.077, 0.075, 0.081),
            (0.101, 0.078, 0.084),
            (0.123, 0.08, 0.09),
            (0.14, 0.07, 0.076),
            (0.166, 0.092, 0.096),
            (0.189, 0.086, 0.092),
            (0.213, 0.083, 0.084),
            (0.255, 0.09, 0.092),
            (0.31, 0.085, 0.09),
            (0.36, 0.087, 0.087),
            (0.41, 0.085, 0.088),
            (0.495, 0.077, 0.085),
            (0.54, 0.079, 0.088),
            (0.61, 0.079, 0.09),
            (0.68, 0.081, 0.093),
            (0.72, 0.084, 0.097),
            (0.793, 0.08, 0.091),
            (0.835, 0.067, 0.075),
            (0.89, 0.055, 0.064),
        ],
        leg,
    )

    def cord(y, u):
        t = 2 * pi * u
        return (
            (
                sign * (0.035 + 0.005 * sin(24 * y + sign)) + 0.0021 * sin(t),
                y,
                0.154 + 0.0021 * cos(t),
            ),
            (u, y),
            body(y),
        )

    surface(rib, [1.076+sign*.006,1.084,1.085,1.12,1.16,1.20,1.24,1.248], cord, N=10)

data.extend(bytes(-len(data) % 4))
g["buffers"][0]["byteLength"] = len(data)
js = json.dumps(g, separators=(",", ":")).encode()
js += b" " * (-len(js) % 4)
preview = root / "docs/artifacts/companion/brooklyn-v2"
preview.mkdir(parents=True, exist_ok=True)
(preview / "mira-brooklyn.vrm").write_bytes(
    struct.pack("<4sIIII", b"glTF", 2, 28 + len(js) + len(data), len(js), 0x4E4F534A)
    + js
    + struct.pack("<II", len(data), 0x004E4942)
    + data
)

