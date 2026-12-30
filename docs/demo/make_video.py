#!/usr/bin/env python3
"""Step 2 of the video: draw it from texts.json and capture.json, as an MP4 and as a GIF for the readme.

  python3 make_video.py                     writes ../handaround.mp4 and ../handaround.gif
  python3 make_video.py --look FOLDER       only three pictures from every scene, in seconds: do this first

Needs Pillow, ffmpeg and two fonts (Inter and DejaVu Sans Mono; name others with --sans, --bold and --mono).

MEMORY: only one picture exists at a time. It is drawn, handed to ffmpeg through a pipe, and drawn over. Fonts are the
only things kept, and there are a dozen of them.

FOR ANOTHER NAME OR OTHER HELPERS: change texts.json, run capture.py, then this. A text that no longer fits its place
stops the run and says which one, so nothing is ever cut off without notice.
"""

import argparse
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1280, 720, 24  # everything below is measured on a 1280 x 720 page
S = 2  # drawn at twice that size, so that edges are smooth
GIF_W, GIF_FPS = 960, 10

# The two helpers keep their colour through the whole film. Every colour stands out enough on its ground to be read, and
# no meaning hangs on the colour alone.
PAPER, CARD, LINE, INK, SOFT = "#EEF1EC", "#FFFFFF", "#CDD5CC", "#17231E", "#53635B"
SLATE, SLATE_TEXT, SLATE_SOFT = "#17231E", "#EAF1EC", "#93A79C"
ONLINE, LOCAL, GOOD, BAD = "#2B62C4", "#B4550C", "#1D7A4C", "#B3303A"
ONLINE_ON_DARK, LOCAL_ON_DARK = "#8DB6FF", "#FFB170"

# FONT_FILES: from a kind such as "bold" to its file, set by main(). FONTS: what is loaded so far.
FONT_FILES, FONTS = {}, {}


def font(kind, size):
    """A font in a size, loaded once and then kept. Loading one for every text would take most of the time."""
    if (kind, size) not in FONTS:
        FONTS[kind, size] = ImageFont.truetype(FONT_FILES[kind], round(size * S))
    return FONTS[kind, size]


def ease(x):
    """How far a movement has come at x (0 to 1): fast at first, then slower, so that nothing stops with a jerk."""
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


class Page:
    """Drawing in page measures; the doubling happens only here."""

    def __init__(self, image):
        """image is the one picture that everything is drawn on."""
        self.d = ImageDraw.Draw(image)

    def width(self, text, kind, size):
        """How wide a text will be. Needed before drawing, to see whether it fits."""
        return self.d.textlength(text, font=font(kind, size)) / S

    def text(self, x, y, text, kind="sans", size=30, fill=INK, room=None):
        """One line with its top at y. "room" is the width it has to fit in."""
        if room and self.width(text, kind, size) > room:
            sys.exit("This text is too long for its place, shorten it in texts.json: " + text)
        self.d.text((x * S, (y + size) * S), text, font=font(kind, size), fill=fill, anchor="ls")

    def wrap(self, text, kind, size, room):
        """A text cut into lines that fit the room. Its own line ends are kept."""
        lines = []
        for part in text.split("\n"):
            line = ""
            for word in part.split():
                if line and self.width(line + " " + word, kind, size) > room:
                    lines.append(line)
                    line = word
                else:
                    line = (line + " " + word).strip()
            lines.append(line)
        return lines

    def block(self, x, y, text, kind, size, fill, room, height, letters=None):
        """Several lines; "letters" shows only so many of them, without moving the rest."""
        lines, step = self.wrap(text, kind, size, room), size * 1.42
        if len(lines) * step > height + size * 0.42:
            sys.exit("This text is too long for its place, shorten it in texts.json: " + text)
        for line in lines:
            shown = line if letters is None else line[: max(0, letters)]
            self.text(x, y, shown, kind, size, fill)
            if letters is not None:
                letters -= len(line) + 1
            y += step
        return y

    def box(self, x, y, w, h, fill=CARD, edge=None, r=14, thick=2):
        """A box with round corners, filled, with an edge if a colour is given for it."""
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], r * S, fill, edge, thick * S if edge else 0)

    def line(self, points, fill, thick):
        """A line through these points. Its bends are round."""
        self.d.line([(x * S, y * S) for x, y in points], fill=fill, width=round(thick * S), joint="curve")

    def mark(self, x, y, ok):
        """A tick or a cross in a disc, 44 wide. The shape tells it too, not only the colour."""
        self.d.ellipse([x * S, y * S, (x + 44) * S, (y + 44) * S], fill=GOOD if ok else BAD)
        if ok:
            self.line([(x + 12, y + 23), (x + 19, y + 30), (x + 32, y + 15)], CARD, 5)
        else:
            self.line([(x + 14, y + 14), (x + 30, y + 30)], CARD, 5)
            self.line([(x + 30, y + 14), (x + 14, y + 30)], CARD, 5)

    def lock(self, x, y, fill):
        """A small padlock beside a file that is held back, for those who do not read the words."""
        self.d.arc([(x + 5) * S, y * S, (x + 23) * S, (y + 22) * S], 180, 360, fill, 4 * S)
        self.box(x, y + 11, 28, 20, fill, r=4)


# ---- the scenes: each draws itself for the time t, in seconds since it began --------------------------------------
def caption(p, t, n):
    """The number and heading of a scene."""
    p.box(64, 50, 58, 58, INK, r=29)
    w = p.width(str(n), "bold", 34)
    p.text(93 - w / 2, 57, str(n), "bold", 34, PAPER)
    p.text(142, 50, t["captions"][n - 1], "bold", 48, INK, room=W - 142 - 64)


def scene_title(p, s, t, c):
    """The name, and one line that becomes two side by side: the whole idea in one picture."""
    p.text(96, 176, t["name"], "monobold", 150, INK, room=W - 190)
    p.text(100, 376, t["title"], "bold", 42, INK, room=W - 200)
    p.text(100, 446, t["subtitle"], "sans", 30, SOFT, room=W - 200)
    p.box(100, 536, 330, 14, INK, r=7)  # one line that becomes two, side by side
    p.box(450, 522, 330, 14, ONLINE, r=7)
    p.box(450, 550, 330, 14, LOCAL, r=7)
    p.box(800, 536, 330, 14, GOOD, r=7)


def scene_ask(p, s, t, c):
    """What the person asks for, letter by letter as if it were typed."""
    caption(p, t, 1)
    p.box(64, 190, W - 128, 330, CARD, LINE)
    p.text(108, 222, t["you"], "bold", 30, SOFT)
    p.block(108, 284, t["request"], "sans", 52, INK, W - 216, 230, letters=int(s * 26))


def scene_split(p, s, t, c):
    """The one command with its two jobs, then who gets them."""
    caption(p, t, 2)
    p.box(64, 170, W - 128, 270, SLATE)
    lines = [[("$ ", SLATE_SOFT), (t["name"] + " team", SLATE_TEXT), (" --repo " + t["project"], SLATE_TEXT)]]
    for who, colour, q in (
        ("online", ONLINE_ON_DARK, t["online_question"]),
        ("local", LOCAL_ON_DARK, t["local_question"] + " ..."),
    ):
        lines.append([("    --job ", SLATE_TEXT), (t[who]["job"], colour), (' "%s"' % q, SLATE_TEXT)])
    for n, parts in enumerate(lines):
        if s < 0.3 + n * 1.1:
            break
        x = 100
        for text, colour in parts:
            p.text(x, 204 + n * 66, text, "mono", 32, colour, room=W - 100 - x)
            x += p.width(text, "mono", 32)
    for n, (who, colour) in enumerate((("online", ONLINE), ("local", LOCAL))):
        if s < 1.4 + n * 1.1:
            break
        x = 64 + n * 588
        p.box(x, 470, 564, 136, CARD, colour, thick=4)
        p.text(x + 32, 488, t[who]["name"], "bold", 40, colour, room=500)
        p.text(x + 32, 544, t[who]["where"], "sans", 30, INK, room=510)


def scene_private(p, s, t, c):
    """Which files go to Google. The two private ones stay, with the reason in the script's own words."""
    caption(p, t, 3)
    p.box(64, 160, 640, 480, CARD, LINE)
    p.text(96, 176, t["kept_label"], "bold", 32, INK, room=570)
    p.box(752, 160, 464, 480, CARD, ONLINE, thick=4)
    p.text(784, 176, t["sent_label"], "bold", 32, ONLINE, room=400)
    sent = 0
    for n, name in enumerate(c["files"]):
        y, why = 236 + n * 98, c["kept_back"].get(name)
        if why:
            held = s > 2.6
            p.box(92, y, 584, 86, "#FBEBDD" if held else PAPER, LOCAL if held else LINE, r=10, thick=3 if held else 2)
            p.text(116, y + (8 if held else 24), name, "mono", 28, INK, room=480)
            if held:  # the script's own words
                p.text(116, y + 45, "left out, " + why, "sans", 25, LOCAL, room=490)
                p.lock(626, y + 26, LOCAL)
        else:
            p.box(92, y, 584, 86, PAPER, LINE, r=10)
            p.text(116, y + 24, name, "mono", 28, INK, room=530)
            at = ease((s - 0.8 - 0.35 * sent) / 0.9)
            if at > 0:  # a copy glides over; the file itself stays
                x, to_y = 92 + (780 - 92) * at, y + (236 + sent * 98 - y) * at
                p.box(x, to_y, 408, 86, "#E4ECFA", ONLINE, r=10, thick=3)
                p.text(x + 24, to_y + 24, name, "mono", 28, INK, room=360)
            sent += 1


def scene_together(p, s, t, c):
    """Both helpers at work side by side, with the times and the words that capture.json has from the real run."""
    caption(p, t, 4)
    for n, (who, colour, bright) in enumerate((("online", ONLINE, ONLINE_ON_DARK), ("local", LOCAL, LOCAL_ON_DARK))):
        x, w = 64 + n * 588, 564
        p.box(x, 156, w, 490, SLATE)
        p.box(x, 156, w, 120, colour)
        p.box(x, 254, w, 30, SLATE, r=0)
        p.text(x + 28, 166, t[who]["name"], "bold", 34, CARD, room=510)
        p.text(x + 28, 208, t[who]["where"], "sans", 25, CARD, room=510)
        # This helper's part of what the script printed: from its "=====" line to "Answered by".
        lines, mine = [], False
        for l in c["lines"]:
            if l["on"] == "out":
                if l["text"].startswith("====="):
                    mine = (", %s, " % t[who]["job"]) in l["text"]
                if mine:
                    lines.append(l)
        if s < lines[0]["at"]:  # still working: a bar that runs, and the seconds
            p.text(x + 28, 286, "working, %d s" % s, "mono", 28, bright)
            p.box(x + 28, 340, w - 56, 14, "#33443C", r=7)
            at = (s * 0.55) % 1.0
            at = 1 - abs(2 * at - 1)
            p.box(x + 28 + at * (w - 56 - 130), 340, 130, 14, bright, r=7)
            continue
        p.text(x + 28, 280, lines[0]["text"], "mono", 23, bright, room=w - 48)
        p.block(x + 28, 326, "\n".join(l["text"] for l in lines[1:-1]), "sans", 30, SLATE_TEXT, w - 56, 262)
        p.text(x + 28, 596, lines[-1]["text"], "sans", 24, SLATE_SOFT, room=w - 48)


def scene_check(p, s, t, c):
    """The two findings, one right and one wrong. This is why somebody has to check the answers."""
    caption(p, t, 5)
    for n, k in enumerate(t["checks"]):
        y = 160 + n * 162
        if s < 0.3 + n * 1.7:
            break
        p.box(64, y, W - 128, 144, CARD, LINE)
        p.text(184, y + 22, k["claim"], "bold", 38, INK, room=W - 270)
        if s > 1.1 + n * 1.7:
            p.mark(100, y + 50, k["ok"])
            p.text(184, y + 80, k["found"], "sans", 32, GOOD if k["ok"] else BAD, room=W - 270)


def scene_answer(p, s, t, c):
    """What the person gets in the end."""
    caption(p, t, 6)
    p.box(64, 160, W - 128, 480, CARD, GOOD, thick=4)
    p.text(108, 188, t["boss"], "bold", 32, GOOD)
    y = 250
    for part in t["reply"]:
        y = p.block(108, y, part, "sans", 40, INK, W - 216, 590 - y) + 22
    p.text(108, 584, t["credit"], "sans", 28, SOFT, room=W - 216)


# How long each scene stays, in seconds: long enough to read it without haste.
SCENES = [
    (scene_title, 3.5),
    (scene_ask, 5.0),
    (scene_split, 6.0),
    (scene_private, 7.0),
    (scene_together, 11.5),
    (scene_check, 8.0),
    (scene_answer, 7.0),
]


def main():
    """Draw all scenes and write the video, or with --look a few pictures of each."""
    a = argparse.ArgumentParser()
    a.add_argument("--texts", default=os.path.join(HERE, "texts.json"))
    a.add_argument("--capture", default=os.path.join(HERE, "capture.json"))
    a.add_argument("--out", default=os.path.join(HERE, "..", "handaround"), help="path and name without an ending")
    a.add_argument("--look", default="", help="a folder for a few pictures from every scene; makes no video")
    a.add_argument("--sans", default="/usr/share/fonts/opentype/inter/Inter-Medium.otf")
    a.add_argument("--bold", default="/usr/share/fonts/opentype/inter/Inter-Bold.otf")
    a.add_argument("--mono", default="/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
    a.add_argument("--monobold", default="/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")
    a = a.parse_args()
    FONT_FILES.update(sans=a.sans, bold=a.bold, mono=a.mono, monobold=a.monobold)
    with open(a.texts, encoding="utf-8") as f:
        t = json.load(f)
    with open(a.capture, encoding="utf-8") as f:
        c = json.load(f)

    image = Image.new("RGB", (W * S, H * S))  # the one picture, drawn over again and again
    page, mp4 = Page(image), a.out + ".mp4"

    def draw(scene, s):
        """Draw one moment of a scene over whatever the picture shows now."""
        page.d.rectangle([0, 0, W * S, H * S], fill=PAPER)
        scene(page, s, t, c)
        page.text(64, 672, t["footer"], "sans", 24, SOFT, room=W - 128)

    if a.look:
        os.makedirs(a.look, exist_ok=True)
        for n, (scene, seconds) in enumerate(SCENES, 1):
            for part in (0.25, 0.5, 1.0):
                draw(scene, seconds * part)
                image.resize((W, H), Image.LANCZOS).save(os.path.join(a.look, "%d-%03d.png" % (n, part * 100)))
        return
    # No sound track at all. yuv420p and faststart let the film play in every browser, and begin before it has all
    # arrived.
    ff = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "%dx%d" % (W * S, H * S),
            "-r",
            str(FPS),
            "-i",
            "-",
            "-vf",
            "scale=1920:1080:flags=lanczos,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "20",
            "-movflags",
            "+faststart",
            mp4,
        ],
        stdin=subprocess.PIPE,
    )
    try:
        for scene, seconds in SCENES:
            for i in range(round(seconds * FPS)):
                draw(scene, i / FPS)
                ff.stdin.write(image.tobytes())
    finally:
        # Closing the pipe is what tells ffmpeg that the film is complete. Also after a fault, or it would wait for
        # ever.
        ff.stdin.close()
        if ff.wait():
            sys.exit("ffmpeg could not write the video")
    # The GIF: one set of colours for the whole film, and only what changes from picture to picture is stored.
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            mp4,
            "-filter_complex",
            "fps=%d,scale=%d:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=full[p];"
            "[b][p]paletteuse=dither=none:diff_mode=rectangle" % (GIF_FPS, GIF_W),
            "-loop",
            "0",
            a.out + ".gif",
        ],
        check=True,
    )
    for end in (".mp4", ".gif"):
        print("%s  %.2f MB" % (os.path.normpath(a.out + end), os.path.getsize(a.out + end) / 1e6))


if __name__ == "__main__":
    main()
