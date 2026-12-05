# The J.A.R.V.I.S Notch — Universal Live Activity Plugins

Any `.py` file placed in this folder (not starting with `_`) that defines `register(registry)` is **loaded automatically on startup** in its own background daemon thread.

## Included Out of the Box
1. **`universal_apps.py`** — Automatically mirrors live Windows app tasks into the Notch with zero configuration:
   - File Explorer copies/moves (`42% complete`)
   - 7-Zip / WinRAR extractions & archives
   - Blender / Premiere Pro / After Effects / DaVinci Resolve / HandBrake renders & exports
   - Epic Games / qBittorrent / IDM downloads & installers
   - OBS Studio active screen recordings & streams (`OBS Recording 02:14`)
   - Clicking the pill focuses that app window; finishing flashes the green tickmark.
2. **`../browser_extension/`** — Universal Manifest V3 extension for Chrome / Edge / Brave:
   - Open `chrome://extensions` (or `edge://extensions`), enable **Developer mode**, click **Load unpacked**, and select the `browser_extension` folder.
   - Automatically mirrors browser downloads, food delivery ETAs (Foodpanda, Uber Eats, Uber, DoorDash, Deliveroo), GitHub/Vercel/Netlify deploys, YouTube uploads, Google live sports scores, plus **1-click "Pin This Tab to Notch"** on any site!

## Writing Your Own Plugin (10 Lines)

```python
import time

def register(registry):
    while True:
        registry.upsert({
            "id": "my_plugin",
            "app": "MyApp",
            "left_text": "Syncing files",
            "right_text": "68%",
            "color": "#38bdf8",
            "progress": 0.68,          # optional 0.0..1.0 bottom bar
            "click_url": "focus:myapp", # focus:<app>, https://..., or local path
            "ttl_sec": 15,
        })
        time.sleep(3)
```

Or push directly from any external script/language via HTTP:
- `POST http://127.0.0.1:18765/live-activity/update`
- `POST http://127.0.0.1:18765/live-activity/end` (`{"id":"my_plugin","show_tick":true}`)
