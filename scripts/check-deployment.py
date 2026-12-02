from pathlib import Path
import json
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
OLD_HOST = "niazmahmudminhaz.github.io"
BASE = "https://niazmahmudminhaz.pages.dev"
EXPECTED_HCAPTCHA_SITEKEY = "50b2fe65-b00b-4b9e-ad62-3ba471098be2"
errors = []

def require(ok, message):
    if not ok:
        errors.append(message)

required = [
    "index.html", "contact/index.html", "robots.txt", "sitemap.xml",
    "script.js", "contact-form.js", "_headers", "_redirects",
    ".well-known/security.txt", "llms.txt",
]
for item in required:
    require((ROOT / item).is_file(), f"Missing required output: {item}")

# The repo's internal instructions and build scripts must never enter public output.
for item in ("CLAUDE.md", "CLAUDE.html", "scripts", "TOPICAL_AUTHORITY_NOTES.html", "MIGRATION_NOTES.html"):
    require(not (ROOT / item).exists(), f"Internal project file leaked into output: {item}")


# Never publish local credentials, private keys, Git metadata, or build/developer tooling.
sensitive_names = [
    re.compile(r"(^|/)\.env(?:\..*)?$", re.I),
    re.compile(r"\.(?:pem|key|p12|pfx|keystore)$", re.I),
    re.compile(r"(^|/)(?:credentials?(?:\.[^/]*)?|service-account(?:\.[^/]*)?)$", re.I),
    re.compile(r"\.tfstate(?:\.backup)?$", re.I),
]
blocked_directories = {".git", ".github", ".wrangler", "node_modules"}
for path in ROOT.rglob("*"):
    if not path.exists():
        continue
    relative = path.relative_to(ROOT).as_posix()
    if path.is_dir():
        require(path.name not in blocked_directories, f"Private/tooling directory leaked into output: {relative}")
        continue
    require(not any(pattern.search(relative) for pattern in sensitive_names),
            f"Credential-like file leaked into output: {relative}")

secret_patterns = [
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"), "private-key material"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"), "GitHub fine-grained token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access-key identifier"),
]
for path in ROOT.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in {".html", ".js", ".json", ".txt", ".xml", ".css", ".svg", ".webmanifest"}:
        continue
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    for pattern, label in secret_patterns:
        require(not pattern.search(content), f"{label} pattern detected in public output: {path.relative_to(ROOT)}")


# Sitemap: preserve the existing 96 URL paths and switch only the hostname.
sitemap_path = ROOT / "sitemap.xml"
if sitemap_path.is_file():
    try:
        sitemap_root = ET.parse(sitemap_path).getroot()
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = [n.text.strip() for n in sitemap_root.findall("sm:url/sm:loc", ns) if n.text]
        require(len(urls) == 96, f"Expected 96 sitemap URLs; found {len(urls)}")
        require(len(urls) == len(set(urls)), "Sitemap contains duplicate URLs")
        require(all(url.startswith(BASE + "/") for url in urls), "Sitemap contains a non-primary hostname")
    except Exception as exc:
        errors.append(f"Invalid sitemap XML: {exc}")

robots_path = ROOT / "robots.txt"
if robots_path.is_file():
    robots = robots_path.read_text(encoding="utf-8")
    require("User-agent: *" in robots and "Allow: /" in robots, "robots.txt must allow public crawling")
    require(f"Sitemap: {BASE}/sitemap.xml" in robots, "robots.txt sitemap directive is incorrect")

# Static response headers: CSP here only controls framing; the per-page CSP meta remains service-specific.
headers_path = ROOT / "_headers"
if headers_path.is_file():
    headers = headers_path.read_text(encoding="utf-8")
    for marker in (
        "X-Content-Type-Options: nosniff",
        "Referrer-Policy: strict-origin-when-cross-origin",
        "X-Frame-Options: SAMEORIGIN",
        "Content-Security-Policy: frame-ancestors 'self'",
        "Strict-Transport-Security: max-age=31536000",
        "Permissions-Policy:",
        "X-Robots-Tag: noindex",
    ):
        require(marker in headers, f"_headers is missing: {marker}")

# Scan public text output for the previous hostname. The only allowed occurrence is the intentional
# legacy-host redirect guard in script.js.
text_extensions = {".html", ".js", ".xml", ".txt", ".json", ".css", ".svg", ".webmanifest"}
for path in ROOT.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in text_extensions:
        continue
    try:
        value = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    if path.name == "script.js":
        continue
    require(OLD_HOST not in value, f"Legacy hostname remains in public output: {path.relative_to(ROOT)}")

script_path = ROOT / "script.js"
if script_path.is_file():
    script = script_path.read_text(encoding="utf-8")
    require(f"window.location.hostname === '{OLD_HOST}'" in script, "Legacy-host redirect guard is missing")
    require("window.location.replace(BASE" not in script, "Invalid legacy redirect implementation")
    require(BASE in script, "Dynamic structured data does not use the primary hostname")

# Check all HTML canonicals and JSON-LD. 404/noindex documents are intentionally excluded.
html_files = list(ROOT.rglob("*.html"))
require(bool(html_files), "No HTML pages were generated")
for path in html_files:
    text = path.read_text(encoding="utf-8")
    rel_path = path.relative_to(ROOT).as_posix()
    if rel_path == "404.html":
        continue
    robot_match = re.search(r'<meta\b[^>]*name=["\']robots["\'][^>]*content=["\']([^"\']+)', text, re.I)
    if robot_match and "noindex" in robot_match.group(1).lower():
        continue

    tags = [tag for tag in re.findall(r"<link\b[^>]*>", text, re.I)
            if re.search(r'\brel=["\']canonical["\']', tag, re.I)]
    require(len(tags) == 1, f"{rel_path} must have exactly one canonical tag")
    if tags:
        href = re.search(r'\bhref=["\']([^"\']+)', tags[0], re.I)
        require(bool(href and href.group(1).startswith(BASE + "/")), f"{rel_path} canonical is not on the primary hostname")

    for block in re.findall(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', text, re.I):
        try:
            json.loads(block)
        except Exception as exc:
            errors.append(f"Invalid JSON-LD in {rel_path}: {exc}")

    # Validate every CSP meta tag with quote-aware attribute parsing and non-empty directives.
    for tag in re.findall(r'<meta\b[^>]*http-equiv=["\']Content-Security-Policy["\'][^>]*>', text, re.I):
        attr = re.search(r'\bcontent=(["\'])(.*?)\1', tag, re.I | re.S)
        require(bool(attr), f"{rel_path} has a malformed CSP content attribute")
        if attr:
            policy = attr.group(2)
            directives = [p.strip() for p in policy.split(";") if p.strip()]
            names = [p.split()[0].lower() for p in directives if p.split()]
            require("default-src" in names, f"{rel_path} CSP is missing default-src")
            require("script-src" in names, f"{rel_path} CSP is missing script-src")
            require("connect-src" in names, f"{rel_path} CSP is missing connect-src")
            flag_directives = {"upgrade-insecure-requests", "block-all-mixed-content"}
            invalid_directives = [p for p in directives if len(p.split()) < 2 and p.split()[0].lower() not in flag_directives]
            require(not invalid_directives, f"{rel_path} CSP contains an invalid empty directive")

contact_path = ROOT / "contact/index.html"
if contact_path.is_file():
    contact = contact_path.read_text(encoding="utf-8")
    form = re.search(r'<form\b[^>]*id=["\']seoContactForm["\'][^>]*>([\s\S]*?)</form>', contact, re.I)
    require(bool(form), "Contact form is missing")
    if form:
        form_text = form.group(0)
        require('action="https://api.web3forms.com/submit"' in form_text, "Web3Forms endpoint changed")
        require(bool(re.search(r'<input\b(?=[^>]*type=["\']email["\'])(?=[^>]*name=["\']email["\'])', form_text, re.I)), "Email input missing")
        require('name="access_key"' in form_text, "Web3Forms access key field missing")
        require('name="botcheck"' in form_text, "Web3Forms honeypot missing")
        require(f'data-sitekey="{EXPECTED_HCAPTCHA_SITEKEY}"' in form_text, "hCaptcha sitekey missing or incorrect")
    require(contact.count("https://js.hcaptcha.com/1/api.js") == 1, "hCaptcha API must load exactly once")
    require(contact.count('src="/contact-form.js"') == 1, "Contact form handler must load exactly once")
    require("web3forms.com/client/script.js" not in contact, "Legacy Web3Forms client script remains")
    inline_scripts = re.findall(r'<script\b(?![^>]*\bsrc=)[^>]*>([\s\S]*?)</script>', contact, re.I)
    require(not any("seoContactForm" in block and "addEventListener" in block for block in inline_scripts),
            "Legacy inline contact submit listener remains")
    require("mailto:niazmahmud4368@gmail.com" in contact, "Direct email link missing")
    require("Email Directly" in contact, "Dedicated email action missing")
    require("G-DBXYK9VD3N" in contact and "GTM-NKHP3LS4" in contact, "GA4/GTM IDs missing from contact page")

form_js_path = ROOT / "contact-form.js"
if form_js_path.is_file():
    form_js = form_js_path.read_text(encoding="utf-8")
    require("h-captcha-response" in form_js, "Contact form handler does not check hCaptcha response")
    require("FormData(form)" in form_js, "Contact form handler does not submit form data")
    require("https://api.web3forms.com/submit" in form_js, "Contact form handler endpoint changed")

homepage_path = ROOT / "index.html"
if homepage_path.is_file():
    homepage = homepage_path.read_text(encoding="utf-8")
    require("G-DBXYK9VD3N" in homepage and "GTM-NKHP3LS4" in homepage, "Homepage GA4/GTM IDs missing")

security_txt_path = ROOT / ".well-known/security.txt"
if security_txt_path.is_file():
    sec = security_txt_path.read_text(encoding="utf-8")
    require("Contact: mailto:" in sec and "Expires:" in sec and "Preferred-Languages:" in sec,
            "security.txt required fields missing")

redirects_path = ROOT / "_redirects"
if redirects_path.is_file():
    rules = [line for line in redirects_path.read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    require(len(rules) == 17, f"Expected 17 retired-path redirects; found {len(rules)}")
    require(all(line.rstrip().endswith("301") for line in rules), "Every retired-path redirect must be permanent (301)")

if errors:
    print("\n".join(errors))
    raise SystemExit(f"Deployment audit failed with {len(errors)} issue(s).")

print(f"Deployment audit passed: {len(html_files)} HTML files, 96 sitemap URLs, contact/hCaptcha/email, analytics, JSON-LD, security headers, redirects and internal-file exclusion.")
