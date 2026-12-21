"""Stage the public Pages files. Exclude repository sources, logs and local files."""
import shutil
import sys
from pathlib import Path

from gki_plan import ROOT
from batch_plan import read_releases

out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "web/dist"
out.mkdir(parents=True, exist_ok=True)
if any(out.iterdir()):
    raise SystemExit("Choose a new or empty directory for the website.")
read_releases()
names = ["index.html", "app.js", "theme.js", "style.css", "media/board.webp", "media/board-small.webp",
         "media/phone.webp", "media/package-motion.mp4", "media/package-motion-small.mp4", "media/package-still.webp",
         "media/mark.svg", "media/catalog-banner.png", "fonts/space-grotesk.woff2", "fonts/ibm-plex-mono.woff2",
         "fonts/space-grotesk-OFL.txt", "fonts/ibm-plex-mono-OFL.txt"]
for name in names:
    dest = out / name
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "web" / name, dest)
shutil.copyfile(ROOT / "config/google-releases.json", out / "google-releases.json")
(out / "downloads.json").write_text('{"items": [], "checked": null}\n')
(out / ".nojekyll").touch()
print(f"Staged {len(names) + 3} files in {out}")
