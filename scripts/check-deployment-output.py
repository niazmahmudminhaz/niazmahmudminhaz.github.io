from pathlib import Path
import json
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
BASE = "https://niazmahmudminhaz.pages.dev"
OLD_HOST = "niazmahmudminhaz.github.io"
EXPECTED_HCAPTCHA_SITEKEY = "50b2fe65-b00b-4b9e-ad62-3ba471098be2"
errors = []

def require(condition, message):
    if not condition:
        errors.append(message)

for relative in [
    "index.html", "contact/index.html", "robots.txt", "sitemap.xml",
    "_headers", ".well-known/security.txt", "script.js", "contact-form.js", "llms.txt"
]:
    require((ROOT / relative).is_file(), f"Missing required output: {relative}")

if (ROOT / "sitemap.xml").is_file():
    try:
        xml_root = ET.parse(ROOT / "sitemap.xml").getroot()
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = [node.text.strip() for node in xml_root.findall("sm:url/sm:loc", ns) if node.text]
        require(len(urls) == 96, f"Expected 96 sitemap URLs, found {len(urls)}")
        require(len(urls) == len(set(urls)), "Sitemap contains duplicate URLs")
        require(all(url.startswith(BASE + "/") for url in urls), "Sitemap contains a URL outside the Cloudflare primary hostname")
    except Exception as exc:
        errors.append(f"Invalid sitemap XML: {exc}")

if (ROOT / "robots.txt").is_file():
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    require("User-agent: *" in robots and "Allow: /" in robots, "robots.txt no longer allows public crawling")
    require(f"Sitemap: {BASE}/sitemap.xml" in robots, "robots.txt sitemap directive does not use the Cloudflare primary hostname")

if (ROOT / "_headers").is_file():
    headers = (ROOT / "_headers").read_text(encoding="utf-8")
    for header in ("X-Content-Type-Options:", "Referrer-Policy:", "X-Frame-Options:", "Strict-Transport-Security:", "Permissions-Policy:"):
        require(header in headers, f"_headers is missing {header}")

for relative in ("CLAUDE.md", "CLAUDE.html", "scripts/check-indexability.py", "scripts/check-deployment-output.py", "TOPICAL_AUTHORITY_NOTES.html", "MIGRATION_NOTES.html"):
    require(not (ROOT / relative).exists(), f"Internal project file leaked into public output: {relative}")

text_extensions = {".html", ".js", ".txt", ".xml", ".json", ".css", ".svg", ".webmanifest"}
for path in ROOT.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in text_extensions:
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    require(OLD_HOST not in text, f"Legacy hostname remains in public output: {path.relative_to(ROOT)}")

html_files = list(ROOT.rglob("*.html"))
require(bool(html_files), "No HTML pages were generated")
for path in html_files:
    text = path.read_text(encoding="utf-8")
    if path.relative_to(ROOT).as_posix() == "404.html":
        continue
    robots = re.search(r'<meta\b[^>]*name=["\']robots["\'][^>]*content=["\']([^"\']+)', text, re.I)
    if robots and "noindex" in robots.group(1).lower():
        continue
    canonical_tags = [tag for tag in re.findall(r"<link\b[^>]*>", text, re.I) if re.search(r'\brel=["\']canonical["\']', tag, re.I)]
    require(len(canonical_tags) == 1, f"{path.relative_to(ROOT)} must have exactly one canonical link")
    if canonical_tags:
        href = re.search(r'\bhref=["\']([^"\']+)', canonical_tags[0], re.I)
        require(bool(href and href.group(1).startswith(BASE + "/")), f"{path.relative_to(ROOT)} canonical does not use the Cloudflare primary hostname")
    for match in re.finditer(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', text, re.I):
        try:
            json.loads(match.group(1))
        except Exception as exc:
            errors.append(f"Invalid JSON-LD in {path.relative_to(ROOT)}: {exc}")

contact_path = ROOT / "contact/index.html"
if contact_path.is_file():
    contact = contact_path.read_text(encoding="utf-8")
    require(len(re.findall(r'<form\b[^>]*id=["\']seoContactForm["\']', contact, re.I)) == 1, "Contact form is missing or duplicated")
    require(bool(re.search(r'<input\b(?=[^>]*type=["\']email["'])(?=[^>]*name=["\']email["'])', contact, re.I)), "Contact form email input is missing")
    require('action="https://api.web3forms.com/submit"' in contact, "Contact form Web3Forms endpoint changed")
    require(bool(re.search(r'<div\b[^>]*class=["\']h-captcha["\'][^>]*data-sitekey=["\']' + EXPECTED_HCAPTCHA_SITEKEY, contact, re.I)), "hCaptcha sitekey markup is missing or incorrect")
    require(contact.count("https://js.hcaptcha.com/1/api.js") == 1, "hCaptcha API script must load exactly once")
    require(contact.count('src="/contact-form.js"') == 1, "Contact form handler must load exactly once")
    require("web3forms.com/client/script.js" not in contact, "Legacy Web3Forms client script was not removed")
    require('name="botcheck"' in contact, "Web3Forms honeypot is missing")
    require("mailto:niazmahmud4368@gmail.com" in contact, "Direct email contact link is missing")
    require("email-btn" in contact, "Dedicated direct-email action is missing")
    require(contact.count("G-DBXYK9VD3N") >= 1, "GA4 measurement ID is missing from contact page")
    form_js = (ROOT / "contact-form.js").read_text(encoding="utf-8") if (ROOT / "contact-form.js").is_file() else ""
    require("h-captcha-response" in form_js and "FormData(form)" in form_js and "https://api.web3forms.com/submit" in form_js, "Contact form handler does not submit the hCaptcha response and form data to Web3Forms")

security_txt = ROOT / ".well-known/security.txt"
if security_txt.is_file():
    sec = security_txt.read_text(encoding="utf-8")
    require("Contact: mailto:" in sec and "Expires:" in sec and "Preferred-Languages:" in sec, "security.txt required fields were altered or removed")

if errors:
    print("\n".join(errors))
    raise SystemExit(f"Cloudflare deployment output check failed: {len(errors)} issue(s).")

print(f"CLOUDFLARE OUTPUT CHECK PASS: {len(html_files)} HTML files, 96 sitemap URLs, canonical/JSON-LD, contact form, analytics, security.txt, headers, and internal-file exclusion.")
