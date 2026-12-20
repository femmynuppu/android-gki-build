"""Stage the public Pages files. Exclude repository sources, logs and local files."""
import shutil
import sys
from pathlib import Path

from gki_plan import ROOT, targets

out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "web/dist"
out.mkdir(parents=True, exist_ok=True)
if any(out.iterdir()):
    raise SystemExit("Choose a new or empty directory for the website.")
targets()
names = ["index.html", "app.js", "theme.js", "style.css", "media/gki.webp", "media/gki-small.webp",
         "media/mark.svg", "media/banner.png", "fonts/space-grotesk.woff2", "fonts/ibm-plex-mono.woff2",
         "fonts/space-grotesk-OFL.txt", "fonts/ibm-plex-mono-OFL.txt"]
for name in names:
    dest = out / name
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "web" / name, dest)
shutil.copyfile(ROOT / "config/build-targets.json", out / "build-targets.json")
(out / ".nojekyll").touch()
print(f"Staged {len(names) + 2} files in {out}")
