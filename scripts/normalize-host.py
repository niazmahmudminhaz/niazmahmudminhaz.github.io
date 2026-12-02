from pathlib import Path

OLD_HOST = "https://niazmahmudminhaz.github.io"
NEW_HOST = "https://niazmahmudminhaz.pages.dev"
ROOT = Path(".")
TEXT_SUFFIXES = {".html", ".xml", ".txt", ".json"}
SKIP_PARTS = {".git", "_site", "vendor", "scripts", ".github"}

changed = 0
for path in ROOT.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
        continue
    if any(part in SKIP_PARTS for part in path.parts):
        continue
    try:
        original = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    updated = original.replace(OLD_HOST, NEW_HOST)
    if updated != original:
        path.write_text(updated, encoding="utf-8")
        changed += 1

print(f"Normalized the primary hostname in {changed} public source file(s).")
