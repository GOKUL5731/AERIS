"""Bounded Windows chat revisions. No filesystem input from chat."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
import re
import secrets
from threading import Lock
import time

from PIL import Image, ImageChops, ImageColor
from backend import live_drawing as art

PALETTE = {
    **art.COLORS,
    "black": "#17212a",
    "gray": "#868b92",
    "grey": "#868b92",
    "teal": "#0a9695",
    "brown": "#88472d",
    "gold": "#df9716",
    "navy": "#153666",
}
TTL = 900
MAX_FRAMES = 10
_lock = Lock()
_cache = {}
# Set only inside the Windows relay after it validates a registered device.
_device = ContextVar("drawing_device", default=None)


@contextmanager
def phone_session(fingerprint):
    if not re.fullmatch("[0-9a-f]{64}", fingerprint):
        raise ValueError("Missing registration")
    token = _device.set(fingerprint)
    try:
        yield
    finally:
        _device.reset(token)


def has_phone_session():
    return _device.get() is not None


def current_phone():
    """Server-only binding for an in-flight request from a registered phone."""
    return _device.get()



@dataclass(frozen=True)
class Frame:
    image: Image.Image
    subject: str
    builtin: bool
    count: int
    previous: str = ""
    turns: int = 0
    mirrored: bool = False
    original: Image.Image | None = None


def remember(reply):
    frame = getattr(reply, "revision", None)
    if frame is None:
        frame = Frame(
            reply.frame,
            getattr(reply, "subject", "sketch"),
            reply.drawing["source"].startswith("Built-in"),
            reply.drawing["paths"],
            original=reply.frame,
        )
    token = secrets.token_hex(16)
    with _lock:
        now = time.monotonic()
        for key in list(_cache):
            if _cache[key][0] <= now:
                del _cache[key]
        while len(_cache) >= MAX_FRAMES:
            del _cache[next(iter(_cache))]
        _cache[(_device.get(), token)] = (now + TTL, frame)
    return token


def lookup(token):
    token = (_device.get(), token)
    with _lock:
        if token in _cache:
            expires, frame = _cache[token]
            if expires > time.monotonic():
                return frame
            del _cache[token]
    return None


def parse(text):
    query = re.sub(
        r"^(?:(?:kai|mira|aeris)[, ]+)?(?:please )?", "", text.strip().lower()
    ).rstrip(" .!?")
    if query in (
        "undo",
        "undo that",
        "undo last edit",
        "undo the last change",
        "go back to the previous drawing",
    ):
        return "undo", ""
    target = r"(?:it|this|that|the (?:drawing|picture|image|bike|bicycle|cycle|frame|flower|petals|roof))"
    if re.fullmatch(r"(?:mirror|flip) " + target + r"(?: horizontally)?", query):
        return "transform", "mirror"
    if re.fullmatch(r"flip " + target + r" vertically", query):
        return "transform", "flip"
    turn = re.fullmatch(
        r"(?:rotate|turn) "
        + target
        + r" (?:90 degrees )?(left|right|clockwise|counterclockwise|anticlockwise)",
        query,
    )
    if turn:
        return "transform", "right" if turn[1] in ("right", "clockwise") else "left"
    color = re.fullmatch(
        r"(?:make|change|colour|color|paint|recolor|recolour|turn) "
        + target
        + r"(?: (?:color|colour))?(?: to| in)? ([a-z]+)",
        query,
    )
    if not color:
        color = re.fullmatch(
            r"([a-z]+) (?:color |colour )?(?:pannu|pannunga|la maathu|ah maathu)", query
        )
    if color and color[1] in PALETTE:
        return "paint", color[1]
    return None


def transform(image, action):
    return image.transpose(
        {
            "mirror": Image.Transpose.FLIP_LEFT_RIGHT,
            "flip": Image.Transpose.FLIP_TOP_BOTTOM,
            "left": Image.Transpose.ROTATE_90,
            "right": Image.Transpose.ROTATE_270,
        }[action]
    )


def tint(image, color):
    # Use distance from the paper colour for coverage, retaining antialiasing.
    paper = image.getpixel((0, 0))
    bands = ImageChops.difference(image, Image.new("RGB", image.size, paper)).split()
    mask = ImageChops.lighter(ImageChops.lighter(*bands[:2]), bands[2])
    return Image.composite(
        Image.new("RGB", image.size, ImageColor.getrgb(color)),
        Image.new("RGB", image.size, paper),
        mask,
    )


def revise(token, edit, stop):
    frame = lookup(token)
    if frame is None:
        return "That drawing is no longer available for edits. Draw it again to start a new version."
    stop()
    kind, value = edit
    if kind == "undo":
        new = lookup(frame.previous)
        if new is None:
            return "No previous version is available. Your saved files are unchanged."
        label = "Previous version restored"
    elif kind == "transform":
        label = {
            "mirror": "Mirrored",
            "flip": "Flipped vertically",
            "left": "Rotated left",
            "right": "Rotated right",
        }[value]
        new = replace(
            frame,
            image=transform(frame.image, value),
            previous=token,
            # Canonical orientation is a horizontal mirror followed by quarter turns.
            turns=(
                (frame.turns + (1 if value == "right" else -1))
                if value in ("right", "left")
                else -frame.turns + (2 if value == "flip" else 0)
            )
            % 4,
            mirrored=frame.mirrored ^ (value in ("mirror", "flip")),
        )
    else:
        color = PALETTE[value]
        if frame.builtin:
            image = art.render(frame.subject, paint=color)
            label = "Recolored " + value
        else:
            image = tint(frame.original, color)
            label = "Tinted " + value
        if frame.mirrored:
            image = transform(image, "mirror")
        for _ in range(frame.turns):
            image = transform(image, "right")
        new = replace(frame, image=image, previous=token)
    if not ImageChops.difference(new.image, frame.image).getbbox():
        return "That edit would look the same. I kept the current drawing."
    stop()
    _, reply = art.publish(
        "revision", new.image, range(new.count), label, frame.image, stop
    )
    reply.revision = new
    reply.drawing["revised"] = True
    return reply
