"""Choose a headset mic only for the active Windows headphone output."""
import re
import sys
import time
from contextlib import ExitStack, contextmanager

_previous = None
_failed = {}
_missing = {}
_reported = None
_refresh_pending = False


def headset(output, inputs):
    match = re.fullmatch(r"(?:headphones|headset|earbuds) \((.+)\)", output, re.I)
    if not match or re.search(r"virtual|streaming|loopback|cable", output, re.I):
        return None

    def key(value):
        return re.sub(r"\s+hands[- ]free(?: ag audio)?$", "", value.casefold()).strip()

    matches = []
    for name in inputs:
        mic = re.fullmatch(r"(?:headset|microphone|headset microphone) \((.+)\)", name, re.I)
        if mic and key(mic[1]) == key(match[1]):
            matches.append(name)
    return matches[0] if len(matches) == 1 else None


def endpoints():
    if sys.platform != "win32":
        return None
    try:
        import comtypes
        comtypes.CoInitialize()
        try:
            from pycaw.pycaw import AudioUtilities as audio
            output = audio.GetSpeakers().FriendlyName
            live = tuple(d.FriendlyName for d in audio.GetAllDevices(1, 1))
            return headset(output, live), live, audio.CreateDevice(audio.GetMicrophone()).FriendlyName
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return None


def retry_due(route):
    """Recheck a busy mic during silence, even if Windows reports no change."""
    return bool(route and route[0] in _failed and time.monotonic() >= _failed[route[0]])


def choose(sd, route, rate):
    global _previous, _refresh_pending
    # PortAudio caches device indices. Only refresh between streams under
    # the shared microphone lock, never from the polling worker.
    changed = route and _previous and _previous[1:] != route[1:]
    if changed:
        _missing.clear()
    stale = route and route[0] in _missing and retry_due(route)
    if not _refresh_pending and (changed or stale):
        sd._terminate()
        _refresh_pending = True
    if _refresh_pending:
        # A driver can disappear mid-refresh. On retry initialize directly,
        # even when endpoint discovery cannot yet return a route.
        sd._initialize()
        _refresh_pending = False
        _previous = None
        _failed.clear()
    if not route:
        return None
    _previous = route
    name = route[0]
    if not name or time.monotonic() < _failed.get(name, 0):
        return None
    _failed.pop(name, None)
    try:
        mme = next(i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME")
        ids = [i for i, d in enumerate(sd.query_devices()) if d["hostapi"] == mme
               and d["max_input_channels"] and d["name"] == name[:31]]
        if not ids:
            # Windows can publish the endpoint before MME sees it. A new query
            # alone reads the same cached index list. Refresh between streams
            # after an idle interval, backing off if the device stays absent.
            delay = min(300, _missing.get(name, 7.5) * 2)
            _missing[name] = delay
            _failed[name] = time.monotonic() + delay
            return None
        _missing.pop(name, None)
        if len(ids) == 1:
            sd.check_input_settings(device=ids[0], channels=1, samplerate=rate, dtype="float32")
            return ids[0]
    except sd.PortAudioError:
        _failed[name] = time.monotonic() + 15
    except (StopIteration, ValueError):
        pass
    return None


@contextmanager
def microphone(sd, route, rate, block):
    global _reported
    device = choose(sd, route, rate)
    with ExitStack() as stack:
        def start(index):
            opened=sd.InputStream(device=index, channels=1, samplerate=rate,
                                  dtype="float32", blocksize=block)
            try:
                return stack.enter_context(opened)
            except Exception:
                # __enter__ starts an already open stream. ExitStack only
                # registers __exit__ after start succeeds.
                opened.close()
                raise
        try:
            stream = start(device)
        except sd.PortAudioError:
            if device is None:
                raise
            _failed[route[0]] = time.monotonic() + 15
            device = None
            stream = start(None)
        label = "paired headset" if device is not None else "system default"
        if label != _reported:
            print("Aeris microphone source:", label, flush=True)
            _reported = label
        yield stream
