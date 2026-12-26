"""The pictures TACMonkey saves by itself (3.0): the "stuck" and "popups" folders, kept small.

tidy() deletes the app's own pictures that are older than DAYS, and all but the newest KEEP in each
folder. It runs when TACMonkey starts and each time a picture is saved. Send report takes the last
two days' pictures, so those are still there. Only files named as the app names them
(20261226-200548_what.jpg / .png / .json) are touched; a popup's .json goes with its picture.
"""
import datetime
import re
import time

import app_config

DAYS, KEEP = 14, 20
OURS = re.compile(r"^(\d{8}-\d{6})_.+\.(jpg|png|json)$")


def folders():
    return app_config.STUCK_DIR, app_config.APP_DIR / "popups"


def tidy(folder, now=None):
    """Delete what's too old or too many in one folder. Returns how many files went."""
    groups, gone = {}, 0
    try:
        for f in folder.iterdir():
            if OURS.match(f.name) and f.is_file():
                groups.setdefault(f.stem, []).append(f)
    except OSError:
        return 0
    limit = datetime.datetime.fromtimestamp(now or time.time()) - datetime.timedelta(days=DAYS)
    oldest = limit.strftime("%Y%m%d-%H%M%S")
    for n, stem in enumerate(sorted(groups, reverse=True)):   # newest first
        if n >= KEEP or stem[:15] < oldest:
            for f in groups[stem]:
                try:
                    f.unlink()
                    gone += 1
                except OSError:   # open in a viewer: next time
                    pass
    return gone


def tidy_all():
    return sum(tidy(f) for f in folders())


def save(folder, what, jpg):
    """Save a picture (jpeg bytes) as <time>_<what>.jpg. Returns its path, or None."""
    f = folder / f"{time.strftime('%Y%m%d-%H%M%S')}_{what}.jpg"
    try:
        folder.mkdir(exist_ok=True)
        f.write_bytes(jpg)
    except OSError:
        return None
    tidy(folder)
    return f


def jpeg(frame):
    """A screen frame (BGR array) as jpeg bytes, or None."""
    ok, data = app_config.cv2.imencode(".jpg", frame, [app_config.cv2.IMWRITE_JPEG_QUALITY, 85])
    return data.tobytes() if ok else None
