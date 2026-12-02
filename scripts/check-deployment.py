from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET

ROOT = Path("_site")
OLD_HOST = "niazmahmudminhaz.github.io"
BASE = "https://niazmahmudminhaz.pages.dev"
errors = []

required = [
    "index.html", "contact/index.html", "robots.txt", "sitemap.xml",
    "script.js", "contact-form.js", "_headers", "_redirects",
    ".well-known/security.txt",
]
for item in required:
    if not (ROOT / item).is_file():
        errors.append(f"Missing required output: {item}")

for item in ["CLAUDE.md", "CLAUDE.html"]:
    if (ROOT / item).exists():
        errors.append(f"Internal project document was published: {item}")
if (ROOT / "scripts").exists():
    errors.append("Internal scripts directory was published.")

sitemap_path = ROOT / "sitemap.xml"
if sitemap_path.exists():
    doc = ET.parse(sitemap_path).getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [node.text.strip() for node in doc.findall("sm:url/sm:loc", ns) if node.text]
    if len(urls) != 96 or len(urls) != len(set(urls)):
        errors.append(f"Expected 96 unique sitemap URLs; found {len(urls)}.")
    if any(not url.startswith(BASE + "/") for url in urls):
        errors.append("Sitemap contains a URL outside the primary host.")

robots_path = ROOT / "robots.txt"
if robots_path.exists():
    robots = robots_path.read_text(encoding="utf-8")
    if f"Sitemap: {BASE}/sitemap.xml" not in robots or "Allow: /" not in robots:
        errors.append("robots.txt does not allow crawling and reference the primary sitemap.")

for path in ROOT.rglob("*"):
    if not path.is_file() or path.name == "script.js":
        continue
    if path.suffix.lower() not in {".html", ".xml", ".txt", ".json", ".js"}:
        continue
    content = path.read_text(encoding="utf-8", errors="replace")
    if OLD_HOST in content:
        errors.append(f"Old hostname remains in public output: {path}")

script_path = ROOT / "script.js"
if script_path.exists():
    script = script_path.read_text(encoding="utf-8")
    if f"window.location.hostname === '{OLD_HOST}'" not in script:
        errors.append("Legacy-host redirect guard is missing from script.js.")
    if BASE not in script:
        errors.append("Dynamic structured data does not use the new primary host.")

for path in ROOT.rglob("*.html"):
    content = path.read_text(encoding="utf-8", errors="replace")
    canonical_tag = re.search(
        r'''<link\b[^>]*\brel=["']canonical["'][^>]*>''',
        content,
        re.I,
    )
    canonical_url = None
    if canonical_tag:
        href = re.search(r'''\bhref=["']([^"']+)''', canonical_tag.group(0), re.I)
        canonical_url = href.group(1) if href else None
    if canonical_tag and (not canonical_url or not canonical_url.startswith(BASE + "/")):
        errors.append(f"Canonical is not on the primary host: {path}")

    jsonld_blocks = re.findall(
        r'''<script[^>]*type=["']application/ld\+json["'][^>]*>(.*?)</script>''',
        content,
        re.I | re.S,
    )
    for block in jsonld_blocks:
        try:
            json.loads(block)
        except Exception as exc:
            errors.append(f"Invalid JSON-LD in {path}: {exc}")

contact_path = ROOT / "contact/index.html"
if contact_path.exists():
    contact = contact_path.read_text(encoding="utf-8")
    for marker in [
        "data-sitekey=", "js.hcaptcha.com/1/api.js", "/contact-form.js",
        "api.web3forms.com/submit", 'name="email"', 'name="botcheck"',
        "mailto:niazmahmud4368@gmail.com",
    ]:
        if marker not in contact:
            errors.append(f"Contact page missing: {marker}")

for page in ["index.html", "contact/index.html"]:
    path = ROOT / page
    if path.exists():
        content = path.read_text(encoding="utf-8")
        if "G-DBXYK9VD3N" not in content:
            errors.append(f"GA4 ID missing from {page}.")
        if "GTM-NKHP3LS4" not in content:
            errors.append(f"GTM ID missing from {page}.")

headers_path = ROOT / "_headers"
if headers_path.exists():
    headers = headers_path.read_text(encoding="utf-8")
    if "frame-ancestors" not in headers or "Strict-Transport-Security" not in headers:
        errors.append("_headers is missing required security directives.")
    if "X-Robots-Tag: noindex" not in headers:
        errors.append("Preview deployments are missing the noindex header.")

redirects_path = ROOT / "_redirects"
if redirects_path.exists():
    rules = [
        line for line in redirects_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if len(rules) != 13 or any(not line.rstrip().endswith("301") for line in rules):
        errors.append(f"Expected 13 permanent legacy-path redirects; found {len(rules)}.")

if errors:
    print("\n".join(errors))
    raise SystemExit(f"Deployment audit failed with {len(errors)} issue(s).")
print("Deployment audit passed: host, sitemap, canonicals, JSON-LD, contact, analytics, security and redirect files.")
