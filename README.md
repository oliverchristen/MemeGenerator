# 🤡 Meme Generator

Type an idea, and the app uses **Claude** to pick a famous meme template and write
the caption, then renders it in classic Impact-font meme style — right in your browser.

![status](https://img.shields.io/badge/stack-Flask%20%2B%20Pillow%20%2B%20Claude-blueviolet)

![The meme generator in the browser](docs/screenshot.png)

---

## Features

- **Prompt → meme.** Describe a situation; Claude picks the funniest fitting template
  and writes the text for each panel.
- **44 well-known templates** (Drake, Distracted Boyfriend, Two Buttons, This Is Fine,
  Expanding Brain, They're The Same Picture, …) with **per-panel text placement**.
- **Varied output** — the 15 most recently used templates are left out of the next picks.
- **▶ Auto Demo** — cycles a curated list of funny prompts hands-free, great for a
  live presentation. Press **⏹ Stop** to end it.
- **📋 Copy** the current meme straight to your clipboard.
- **Empty + Generate = surprise me** — leave the box blank and it picks a random funny
  prompt for you.
- **Cross-platform** — runs on Windows, macOS and Linux (see *Fonts* below).

---

## Examples

Each meme below came from the one-line prompt under it.

| | |
|:---:|:---:|
| ![Expanding Brain meme about estimates](docs/examples/estimates.png) | ![The Rock Driving meme about "works on my machine"](docs/examples/works-on-my-machine.png) |
| *estimating how long a task will take* | *when someone says it works on my machine* |
| ![Two Buttons meme about standups](docs/examples/standup.png) | ![Roll Safe meme about Friday deploys](docs/examples/friday-deploy.png) |
| *monday morning standup meetings* | *deploying to production on a friday afternoon* |

---

## Quick start

> Requires **Python 3.10+** (tested on 3.14) and an **Anthropic API key**.

The API key is read **only from your environment** — it is never written to a file.

### Windows (PowerShell)
```powershell
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-...your-key..."
python app.py
```

### macOS / Linux
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-...your-key..."
python app.py
```

Then open **http://localhost:5000** and start memeing.

> Tip: the env var only lasts for the current terminal session. To persist it, add the
> `export ...` line to your `~/.zshrc` / `~/.bashrc`, or set it via
> `setx ANTHROPIC_API_KEY "sk-ant-..."` (new terminals) on Windows.

### Getting an API key
1. Go to **https://console.anthropic.com** and sign in.
2. **Billing** → add a few dollars of credit (captions cost a fraction of a cent each).
3. **API Keys** → **Create Key** → set it as the `ANTHROPIC_API_KEY` env var.

---

## How to use

| Action | What it does |
|--------|--------------|
| Type an idea + **Generate** | Claude writes a meme from your prompt |
| **Generate** with an empty box | Picks a random funny prompt for you |
| **▶ Auto Demo** | Auto-cycles funny prompts (~5s each) until you press **⏹ Stop** |
| **📋 Copy** | Copies the shown meme to your clipboard (paste into Slack/Teams/…) |

---

## Configuration

All optional except the key — set as environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `ANTHROPIC_API_KEY` | _(required)_ | Your Anthropic key (env var only) |
| `HOST` | `127.0.0.1` | Set to `0.0.0.0` to reach it from other devices on your network |
| `PORT` | `5000` | Port to serve on |
| `FLASK_DEBUG` | `0` | `1` enables auto-reload while developing |
| `FONT_PATH` | _(auto-detected)_ | Force a specific Impact-style `.ttf` |

### Fonts (cross-platform)
On startup the app auto-detects a meme font:
1. `FONT_PATH` if you set it,
2. **Impact** in the standard Windows / macOS location,
3. a bold fallback (**DejaVu Sans Bold** on Linux, **Arial Bold** on macOS/Windows),
4. Pillow's built-in font if nothing else is found (always works).

For the authentic look on Linux, install Impact (it ships in the
`ttf-mscorefonts-installer` package on Debian/Ubuntu) or point `FONT_PATH` at any
heavy display font (e.g. **Anton**).

---

## How it works

```
Browser  ──prompt──▶  Flask (/meme)
                         │
                         ├─▶ Claude: pick template + write per-box captions
                         ├─▶ download the chosen Imgflip template image
                         └─▶ Pillow: draw outlined meme text into each box
                         ◀── PNG ──
```

- **`app.py`** — Flask server, the `TEMPLATES` catalog (image URL + box coordinates as
  fractions of the image + hints describing each panel), Claude call, font
  auto-detection, and Pillow rendering.
- **`templates/index.html`** — the single-page UI (generate, auto-demo, copy).

### Adding a template
Add an entry to the `TEMPLATES` dict in `app.py`:

```python
"My Template Name": {
    "url": "https://i.imgflip.com/XXXXXX.jpg",   # canonical Imgflip URL
    "boxes": [(x, y, w, h), ...],                # each as fractions 0.0–1.0
    "hints": ["what box 1 means", "what box 2 means"],
},
```

`hints` tell Claude what to write in each panel; `boxes` tell Pillow where to put it.

---

## Project layout

```
MemeGenerator/
├─ app.py              # Flask app + meme rendering
├─ templates/
│  └─ index.html       # web UI
├─ LICENSE           # MIT License
├─ docs/               # README screenshot and example memes
├─ requirements.txt    # pinned dependencies
├─ renovate.json       # weekly dependency updates
├─ start.ps1           # install dependencies and start
├─ .gitignore
└─ README.md
```

---

## Troubleshooting

- **`ANTHROPIC_API_KEY is not set`** — set the env var in your current terminal
  (see Quick start) and restart the app.
- **`pydantic-core ... is incompatible with ... pydantic`** — your environment drifted.
  Reinstall the pinned pair: `pip install -r requirements.txt --force-reinstall`.
- **Captions look cut off or mis-placed** — a template's box coordinates are
  hand-tuned; adjust its `boxes` fractions in `app.py`.
- **Copy button does nothing** — the Clipboard API needs a secure context; `localhost`
  qualifies, but a plain `http://<lan-ip>` may not in some browsers.
- **Text doesn't look like Impact (macOS/Linux)** — install Impact or set `FONT_PATH`
  to a heavy display font (see *Fonts*).

---

## Notes
- Each generation (including every Auto Demo step) is a real Claude API call and uses
  a small amount of credit. **Stop** the demo to end usage.
- Meme template images are fetched from Imgflip at request time.

---

## License

The code is licensed under the [MIT License](LICENSE). The license does not cover the meme
template images: they are fetched from Imgflip at request time and belong to their owners.
