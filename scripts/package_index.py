"""Generate the public artifact lookup table with no tokens or private URLs."""
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys


def simplify(rows):
    result = []
    for row in rows:
        if row["expired"] or not re.fullmatch(r"sha256:[a-f0-9]{64}", row.get("digest") or ""):
            continue
        if not row["name"].startswith(("BakaSU_kernel-android", "Specifications-android")):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", row["name"]):
            continue
        source = row.get("workflow_run") or {}
        if source.get("head_branch") != "main" or not source.get("id"):
            continue
        result.append({"name":row["name"],"id":int(row["id"]),"run":int(source["id"]),
                       "expires":row["expires_at"],"digest":row["digest"],"bytes":int(row["size_in_bytes"])})
    return result


def index():
    path="repos/femmynuppu/android-gki-build/actions/artifacts?per_page=100"
    pages = json.loads(subprocess.check_output(["gh","api","--paginate","--slurp",path], timeout=120))
    items = simplify([row for page in pages for row in page["artifacts"]])
    return {"items":items, "checked": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()}


if __name__ == "__main__":
    data=index()
    Path(sys.argv[1]).write_text(json.dumps(data,separators=(",",":"))+"\n",encoding="utf-8")
    print(f"Staged metadata for {len(data['items'])} unexpired artifacts")
