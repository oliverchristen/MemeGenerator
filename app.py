"""Meme generator: prompt -> Claude picks a known template + writes text per
panel -> we fetch the template image -> Pillow renders text fitted into each
template's real text boxes. Each request offers Claude only a small random
shortlist of templates that haven't been used recently, so memes stay varied."""

import io
import os
import json
import random
import sys
import threading
from collections import deque
from urllib.parse import urlsplit

import requests
from flask import Flask, render_template, request, send_file, abort
from PIL import Image, ImageDraw, ImageFont

import anthropic

app = Flask(__name__)


def resolve_font_path():
    """Find an Impact-style (or at least bold) TTF on Windows, macOS or Linux.
    Set the FONT_PATH env var to force a specific font."""
    override = os.environ.get("FONT_PATH")
    if override and os.path.exists(override):
        return override
    candidates = [
        r"C:\Windows\Fonts\impact.ttf",                       # Windows
        "/System/Library/Fonts/Supplemental/Impact.ttf",      # macOS
        "/Library/Fonts/Impact.ttf",                          # macOS (older)
        "/usr/share/fonts/truetype/impact/impact.ttf",        # Linux (if installed)
        # Bold fallbacks that still read clearly as a meme:
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # most Linux
        "/Library/Fonts/Arial Bold.ttf",                      # macOS
        r"C:\Windows\Fonts\arialbd.ttf",                      # Windows
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None  # fall back to Pillow's built-in scalable font


FONT_PATH = resolve_font_path()


def get_font(size):
    """Load the meme font at `size`, falling back to Pillow's default font."""
    if FONT_PATH:
        return ImageFont.truetype(FONT_PATH, size)
    return ImageFont.load_default(size)


_api_key = os.environ.get("ANTHROPIC_API_KEY")
if not _api_key:
    raise SystemExit(
        "\nERROR: ANTHROPIC_API_KEY is not set.\n"
        "  Set it in your environment, then restart. For example:\n"
        '    PowerShell:   $env:ANTHROPIC_API_KEY = "sk-ant-..."\n'
        '    macOS/Linux:  export ANTHROPIC_API_KEY="sk-ant-..."\n'
        "  Get a key at https://console.anthropic.com -> API Keys.\n"
    )
if _api_key != _api_key.strip():
    raise SystemExit(
        "\nERROR: ANTHROPIC_API_KEY has leading/trailing whitespace.\n"
        "  Re-set it without surrounding spaces or newlines, then restart.\n"
    )
if not _api_key.startswith("sk-ant-"):
    raise SystemExit(
        "\nERROR: ANTHROPIC_API_KEY looks malformed.\n"
        f"  It starts with {_api_key[:7]!r} but every valid key starts with 'sk-ant-'.\n"
        "  A common cause is a dropped leading 's' when copy/pasting the key.\n"
        "  Re-set it with the full key, then restart. For example:\n"
        '    PowerShell:   $env:ANTHROPIC_API_KEY = "sk-ant-..."\n'
        '    macOS/Linux:  export ANTHROPIC_API_KEY="sk-ant-..."\n'
        "  Get a key at https://console.anthropic.com -> API Keys.\n"
    )

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment

# Curated famous templates. "boxes" are (x, y, w, h) as fractions of the image
# size, so they scale with any resize. "hints" tell Claude what each box means.
TEMPLATES = {
    "Drake Hotline Bling": {
        "url": "https://i.imgflip.com/30b1gx.jpg",
        "boxes": [(0.50, 0.02, 0.48, 0.46), (0.50, 0.52, 0.48, 0.46)],
        "hints": ["thing being rejected", "preferred thing"],
    },
    "Distracted Boyfriend": {
        "url": "https://i.imgflip.com/1ur9b0.jpg",
        "boxes": [(0.61, 0.55, 0.36, 0.22), (0.40, 0.18, 0.22, 0.18),
                  (0.02, 0.45, 0.26, 0.22)],
        "hints": ["girlfriend (current thing)", "the boyfriend (you)",
                  "other woman (new temptation)"],
    },
    "Two Buttons": {
        "url": "https://i.imgflip.com/1g8my4.jpg",
        "boxes": [(0.05, 0.04, 0.42, 0.13), (0.53, 0.02, 0.42, 0.13),
                  (0.28, 0.80, 0.58, 0.17)],
        "hints": ["button option 1", "button option 2",
                  "who is sweating over the choice"],
    },
    "Gru's Plan": {
        "url": "https://i.imgflip.com/26jxvz.jpg",
        "boxes": [(0.04, 0.02, 0.42, 0.20), (0.54, 0.02, 0.42, 0.20),
                  (0.54, 0.50, 0.42, 0.20)],
        "hints": ["plan step 1", "plan step 2",
                  "the flaw he just realised (also shown in panel 4)"],
    },
    "Expanding Brain": {
        "url": "https://i.imgflip.com/1jwhww.jpg",
        "boxes": [(0.02, 0.02, 0.46, 0.21), (0.02, 0.27, 0.46, 0.21),
                  (0.02, 0.52, 0.46, 0.21), (0.02, 0.77, 0.46, 0.21)],
        "hints": ["basic idea", "better idea", "smarter idea",
                  "galaxy-brain absurd idea"],
    },
    "Change My Mind": {
        "url": "https://i.imgflip.com/24y43o.jpg",
        "boxes": [(0.28, 0.55, 0.58, 0.20)],
        "hints": ["the hot take written on the sign"],
    },
    "One Does Not Simply": {
        "url": "https://i.imgflip.com/1bij.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.20), (0.04, 0.74, 0.92, 0.24)],
        "hints": ["top: 'One does not simply'", "bottom: the hard thing"],
    },
    "Disaster Girl": {
        "url": "https://i.imgflip.com/23ls.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top setup", "the chaos you caused"],
    },
    "Success Kid": {
        "url": "https://i.imgflip.com/1bhk.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top setup", "the small win"],
    },
    # ---- expanded set ----
    "This Is Fine": {
        "url": "https://i.imgflip.com/wxica.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.16), (0.04, 0.82, 0.92, 0.16)],
        "hints": ["top: the disaster around you", "bottom: 'this is fine'"],
    },
    "Ancient Aliens": {
        "url": "https://i.imgflip.com/26am.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.16), (0.04, 0.82, 0.92, 0.16)],
        "hints": ["top setup", "bottom: the absurd 'aliens' explanation"],
    },
    "Roll Safe Think About It": {
        "url": "https://i.imgflip.com/1h7in3.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top setup", "bottom: the (bad) clever logic"],
    },
    "Futurama Fry": {
        "url": "https://i.imgflip.com/1bgw.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top: 'Not sure if X'", "bottom: 'or Y'"],
    },
    "Hide the Pain Harold": {
        "url": "https://i.imgflip.com/gk5el.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top setup", "bottom: the quiet suffering"],
    },
    "Oprah You Get A": {
        "url": "https://i.imgflip.com/gtj5t.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top: 'You get an X!'", "bottom: 'everybody gets an X!'"],
    },
    "Leonardo Dicaprio Cheers": {
        "url": "https://i.imgflip.com/39t1o.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top setup", "bottom: the smug toast-worthy punchline"],
    },
    "Mocking Spongebob": {
        "url": "https://i.imgflip.com/1otk96.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top: the normal statement",
                  "bottom: same words mocking (will look like ranDoM cAps)"],
    },
    "Tuxedo Winnie The Pooh": {
        "url": "https://i.imgflip.com/2ybua0.png",
        "boxes": [(0.40, 0.04, 0.56, 0.40), (0.40, 0.55, 0.56, 0.40)],
        "hints": ["plain Pooh: the basic version",
                  "fancy Pooh: the same thing said fancily"],
    },
    "Bernie I Am Once Again Asking For Your Support": {
        "url": "https://i.imgflip.com/3oevdk.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top setup", "bottom: 'I am once again asking ...'"],
    },
    "Woman Yelling At Cat": {
        "url": "https://i.imgflip.com/345v97.jpg",
        "boxes": [(0.02, 0.04, 0.46, 0.22), (0.52, 0.60, 0.46, 0.22)],
        "hints": ["the woman yelling (the accusation)",
                  "the smug cat (the unbothered reply)"],
    },
    "Always Has Been": {
        "url": "https://i.imgflip.com/46e43q.png",
        "boxes": [(0.04, 0.06, 0.92, 0.16), (0.45, 0.74, 0.52, 0.18)],
        "hints": ["astronaut: 'Wait, it's all X?'",
                  "astronaut with gun: 'Always has been'"],
    },
    "Sleeping Shaq": {
        "url": "https://i.imgflip.com/1nck6k.jpg",
        "boxes": [(0.30, 0.04, 0.66, 0.20), (0.30, 0.56, 0.66, 0.20)],
        "hints": ["top (asleep): the boring/ignored thing",
                  "bottom (hyped): the exciting thing"],
    },
    "Left Exit 12 Off Ramp": {
        "url": "https://i.imgflip.com/22bdq6.jpg",
        "boxes": [(0.06, 0.14, 0.38, 0.14), (0.54, 0.14, 0.40, 0.14),
                  (0.38, 0.80, 0.48, 0.16)],
        "hints": ["straight-ahead sign (sensible option)",
                  "exit-ramp sign (reckless option taken)",
                  "the car swerving (who is doing it)"],
    },
    "Epic Handshake": {
        "url": "https://i.imgflip.com/28j0te.jpg",
        "boxes": [(0.00, 0.04, 0.34, 0.34), (0.66, 0.04, 0.34, 0.34),
                  (0.28, 0.72, 0.44, 0.20)],
        "hints": ["left arm (group 1)", "right arm (group 2)",
                  "the handshake (their common ground)"],
    },
    "They're The Same Picture": {
        "url": "https://i.imgflip.com/2za3u1.jpg",
        "boxes": [(0.16, 0.18, 0.30, 0.14), (0.54, 0.18, 0.30, 0.14),
                  (0.05, 0.82, 0.90, 0.16)],
        "hints": ["left photo label", "right photo label",
                  "bottom: 'they're the same picture'"],
    },
    "Buff Doge vs. Cheems": {
        "url": "https://i.imgflip.com/43a45p.png",
        "boxes": [(0.02, 0.04, 0.46, 0.16), (0.52, 0.04, 0.46, 0.16),
                  (0.02, 0.78, 0.46, 0.18), (0.52, 0.78, 0.46, 0.18)],
        "hints": ["strong dog: bold past claim", "weak dog (Cheems): sad now version",
                  "strong dog: extra flex", "weak dog: extra whimper"],
    },
    "UNO Draw 25 Cards": {
        "url": "https://i.imgflip.com/3lmzyx.jpg",
        "boxes": [(0.04, 0.22, 0.42, 0.26), (0.52, 0.58, 0.46, 0.18)],
        "hints": ["card: 'do X' (the easy thing they refuse)",
                  "the guy holding 25 cards (who refuses)"],
    },
    "Anakin Padme 4 Panel": {
        "url": "https://i.imgflip.com/5c7lwq.png",
        "boxes": [(0.02, 0.36, 0.46, 0.13), (0.52, 0.36, 0.46, 0.13),
                  (0.52, 0.86, 0.46, 0.13)],
        "hints": ["Anakin: states his plan",
                  "Padme, smiling: '... for the good reason, right?'",
                  "Padme, worried: same question again (Anakin stays silent)"],
    },
    "Batman Slapping Robin": {
        "url": "https://i.imgflip.com/9ehk.jpg",
        "boxes": [(0.03, 0.02, 0.42, 0.20), (0.53, 0.02, 0.44, 0.20)],
        "hints": ["Robin: the dumb thing he starts to say",
                  "Batman, slapping him: the correction"],
    },
    "Is This A Pigeon": {
        "url": "https://i.imgflip.com/1o00in.jpg",
        "boxes": [(0.02, 0.02, 0.55, 0.13), (0.60, 0.32, 0.38, 0.12),
                  (0.02, 0.86, 0.96, 0.13)],
        "hints": ["the clueless guy (who)", "the butterfly (the thing)",
                  "'Is this X?' (the wrong label)"],
    },
    "Trade Offer": {
        "url": "https://i.imgflip.com/54hjww.jpg",
        "boxes": [(0.02, 0.25, 0.46, 0.17), (0.52, 0.25, 0.46, 0.17)],
        "hints": ["i receive: (the great thing)",
                  "you receive: (the terrible thing)"],
    },
    "Evil Kermit": {
        "url": "https://i.imgflip.com/1e7ql7.jpg",
        "boxes": [(0.02, 0.70, 0.46, 0.28), (0.52, 0.70, 0.46, 0.28)],
        "hints": ["Kermit: 'Me: <good intention>'",
                  "hooded Kermit: 'Also me: <bad temptation>'"],
    },
    "Spider-Man Pointing at Spider-Man": {
        "url": "https://i.imgflip.com/1tkjq9.jpg",
        "boxes": [(0.02, 0.72, 0.46, 0.26), (0.52, 0.72, 0.46, 0.26)],
        "hints": ["left Spider-Man (thing A)",
                  "right Spider-Man (thing B, basically identical)"],
    },
    "Scooby Doo Mask Reveal": {
        "url": "https://i.imgflip.com/2eeunw.jpg",
        "boxes": [(0.02, 0.02, 0.45, 0.12), (0.02, 0.36, 0.44, 0.12),
                  (0.02, 0.86, 0.44, 0.12)],
        "hints": ["Fred: 'Let's see who this really is'",
                  "the mask (what it pretends to be)",
                  "unmasked (what it really is)"],
    },
    "Boardroom Meeting Suggestion": {
        "url": "https://i.imgflip.com/m78d.jpg",
        "boxes": [(0.30, 0.01, 0.59, 0.08), (0.05, 0.38, 0.21, 0.05),
                  (0.33, 0.39, 0.16, 0.05), (0.61, 0.38, 0.29, 0.10)],
        "hints": ["boss asks the room a question", "first lame idea",
                  "second lame idea",
                  "the sensible idea (that guy gets thrown out the window)"],
    },
    "Mother Ignoring Kid Drowning In A Pool": {
        "url": "https://i.imgflip.com/46hhvr.jpg",
        "boxes": [(0.30, 0.08, 0.40, 0.09), (0.62, 0.20, 0.37, 0.10),
                  (0.02, 0.53, 0.45, 0.08), (0.02, 0.70, 0.40, 0.10)],
        "hints": ["happy girl (the new favourite)", "mother (who gives attention)",
                  "drowning kid (the neglected thing)",
                  "skeleton at the bottom (the long-forgotten thing)"],
    },
    "Clown Applying Makeup": {
        "url": "https://i.imgflip.com/38el31.jpg",
        "boxes": [(0.02, 0.02, 0.52, 0.21), (0.02, 0.27, 0.52, 0.21),
                  (0.02, 0.52, 0.52, 0.21), (0.02, 0.77, 0.52, 0.21)],
        "hints": ["first questionable decision", "doubling down",
                  "even worse justification", "full clown: the final result"],
    },
    "Panik Kalm Panik": {
        "url": "https://i.imgflip.com/3qqcim.png",
        "boxes": [(0.03, 0.03, 0.43, 0.27), (0.03, 0.36, 0.43, 0.27),
                  (0.03, 0.69, 0.43, 0.27)],
        "hints": ["scary situation (panik)", "reassuring twist (kalm)",
                  "worse twist (panik again)"],
    },
    "X, X Everywhere": {
        "url": "https://i.imgflip.com/1ihzfe.jpg",
        "boxes": [(0.02, 0.02, 0.96, 0.18), (0.02, 0.80, 0.96, 0.18)],
        "hints": ["top: 'X'", "bottom: 'X everywhere'"],
    },
    "The Scroll Of Truth": {
        "url": "https://i.imgflip.com/21tqf4.jpg",
        "boxes": [(0.18, 0.54, 0.17, 0.28)],
        "hints": ["the uncomfortable truth written on the scroll (keep very short)"],
    },
    "Bad Luck Brian": {
        "url": "https://i.imgflip.com/1bip.jpg",
        "boxes": [(0.04, 0.02, 0.92, 0.18), (0.04, 0.80, 0.92, 0.18)],
        "hints": ["top: something that should go well", "bottom: the unlucky outcome"],
    },
    "The Rock Driving": {
        "url": "https://i.imgflip.com/grr.jpg",
        "boxes": [(0.57, 0.05, 0.40, 0.15), (0.59, 0.38, 0.38, 0.14)],
        "hints": ["The Rock: an innocent question/statement",
                  "passenger: the alarming reply (he looks horrified)"],
    },
    "Imagination Spongebob": {
        "url": "https://i.imgflip.com/3i7p.jpg",
        "boxes": [(0.02, 0.02, 0.96, 0.16), (0.02, 0.82, 0.96, 0.16)],
        "hints": ["top setup", "bottom: 'imagination' / the wild solution"],
    },
    "Bike Fall": {
        "url": "https://i.imgflip.com/1b42wl.jpg",
        "boxes": [(0.04, 0.06, 0.28, 0.28), (0.04, 0.42, 0.40, 0.12),
                  (0.04, 0.71, 0.55, 0.10)],
        "hints": ["the rider (who)", "the stick he jams in his own wheel (self-sabotage)",
                  "on the ground: blaming something else"],
    },
}


# Variety control. Left to choose freely from the whole catalog, Claude falls
# back on the same few favourites. So each request offers it only a random
# shortlist, and templates used in the last few memes are left out.
RECENT_LIMIT = min(15, len(TEMPLATES) // 2)  # how many recent templates to block
SHORTLIST_SIZE = 6                           # how many options Claude sees
RECENT = deque(maxlen=RECENT_LIMIT)
_recent_lock = threading.Lock()


def pick_shortlist() -> list:
    """Return a random set of templates, leaving out recently used ones."""
    with _recent_lock:
        recent = set(RECENT)
    pool = [n for n in TEMPLATES if n not in recent]
    return random.sample(pool, min(SHORTLIST_SIZE, len(pool)))


def remember(name: str) -> None:
    with _recent_lock:
        RECENT.append(name)


def write_meme_text(prompt: str, shortlist: list) -> dict:
    """Ask Claude to pick one template from `shortlist` and write one caption
    per text box."""
    catalog = {name: TEMPLATES[name]["hints"] for name in shortlist}
    msg = client.messages.create(
        model="claude-opus-4-8",
        max_tokens=400,
        messages=[{
            "role": "user",
            "content": (
                "You are a meme writer. Pick the template from the list below "
                "that fits the idea best, then write the text for EACH of its boxes in order. Return "
                'ONLY JSON: {"template": <exact name>, "boxes": [<text per box>]}. '
                "The boxes array length MUST equal the number of boxes for that "
                "template. Captions are short, punchy, UPPERCASE.\n\n"
                "Templates (name -> what each box means):\n"
                f"{json.dumps(catalog, indent=2)}\n\n"
                f"Idea: {prompt}"
            ),
        }],
    )
    text = msg.content[0].text.strip()
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def fetch_image(url: str) -> Image.Image:
    img = requests.get(url, timeout=8, headers={"User-Agent": "MemeGenerator"})
    return Image.open(io.BytesIO(img.content)).convert("RGB")


def fit_text(draw, text, box_w, box_h):
    """Largest Impact font + line wrapping so `text` fits inside box_w x box_h."""
    text = text.upper()
    for size in range(int(box_h), 9, -2):
        font = get_font(size)
        words, lines, cur = text.split(), [], ""
        for w in words:
            test = (cur + " " + w).strip()
            if not cur or draw.textlength(test, font=font) <= box_w:
                cur = test
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        line_h = size * 1.15
        widest = max((draw.textlength(l, font=font) for l in lines), default=0)
        if line_h * len(lines) <= box_h and widest <= box_w:
            return font, lines, line_h
    return font, lines, line_h


def draw_box(draw, img, text, box):
    """Render `text` centered inside a fractional (x, y, w, h) box with outline."""
    if not text:
        return
    W, H = img.size
    bx, by, bw, bh = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    font, lines, line_h = fit_text(draw, text, bw, bh)
    y = by + (bh - line_h * len(lines)) / 2
    for line in lines:
        w = draw.textlength(line, font=font)
        x = bx + (bw - w) / 2
        for dx in (-2, 0, 2):
            for dy in (-2, 0, 2):
                draw.text((x + dx, y + dy), line, font=font, fill="black")
        draw.text((x, y), line, font=font, fill="white")
        y += line_h


def make_meme(prompt: str) -> io.BytesIO:
    shortlist = pick_shortlist()
    data = write_meme_text(prompt, shortlist)
    name = data.get("template")
    if name not in shortlist:
        name = random.choice(shortlist)  # Claude went off-list
    remember(name)

    template = TEMPLATES[name]
    boxes_text = data.get("boxes", [])

    img = fetch_image(template["url"])
    img.thumbnail((900, 900))
    draw = ImageDraw.Draw(img)
    for box, text in zip(template["boxes"], boxes_text):
        draw_box(draw, img, text, box)

    out = io.BytesIO()
    img.save(out, format="PNG")
    out.seek(0)
    return out


@app.route("/")
def index():
    return render_template("index.html", max_prompt_length=MAX_PROMPT_LENGTH)


MAX_PROMPT_LENGTH = 300
CLIENT_HEADER = "X-Meme-Generator"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", os.environ.get("HOST", "127.0.0.1")}


# Every meme spends Anthropic credit. Other websites can make the browser send
# requests to this local server, and a DNS rebinding attack can make them look
# same-origin. So only requests for a local host name, from this page, pass.
@app.before_request
def reject_foreign_requests():
    if urlsplit("//" + request.host).hostname not in LOCAL_HOSTS:
        abort(403)
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        abort(403)


@app.route("/meme", methods=["POST"])
def meme():
    if request.headers.get(CLIENT_HEADER) != "1":
        abort(403)
    body = request.get_json(silent=True)
    prompt = body.get("prompt") if isinstance(body, dict) else None
    if not isinstance(prompt, str) or not prompt.strip():
        abort(400, description="A prompt is required.")
    if len(prompt) > MAX_PROMPT_LENGTH:
        abort(400, description=f"The prompt is longer than {MAX_PROMPT_LENGTH} characters.")
    try:
        return send_file(make_meme(prompt.strip()), mimetype="image/png")
    except Exception:
        app.logger.exception("Meme generation failed")
        abort(500, description="Meme generation failed. See the server log.")


if __name__ == "__main__":
    # pythonw.exe (the Windows startup shortcut) has no console: sys.stdout and
    # sys.stderr are None, and the Flask server then never starts listening.
    if sys.stdout is None or sys.stderr is None:
        log = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.log"), "a", buffering=1, encoding="utf-8")
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "").lower() in ("1", "true", "yes")
    print(f"Meme generator running on http://{host}:{port}")
    app.run(host=host, port=port, debug=debug)
