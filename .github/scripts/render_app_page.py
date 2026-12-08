#!/usr/bin/env python3
"""Render this app's presentation page, with a direct download of the latest release.

Reads site/app.json, finds the newest release asset that matches the configured pattern,
and writes a static bilingual (English / French) page to _site/ for GitHub Pages.

- Public repository: the download button points at the release asset on GitHub.
- Private repository: release assets need a login, so the file is copied into the page
  itself (_site/download/) and served by GitHub Pages.

The page detects the visitor's device: an Android app shows a QR code on a computer,
and a Windows app tells phone visitors to open the page on their PC.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import markdown
import qrcode
import qrcode.image.svg

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "_site"
CFG = json.loads((ROOT / "site" / "app.json").read_text(encoding="utf-8"))
REPO = os.environ["GITHUB_REPOSITORY"]
OWNER, NAME = REPO.split("/", 1)
PRIVATE = os.environ.get("REPO_PRIVATE", "false").lower() == "true"
PAGE_URL = f"https://{OWNER.lower()}.github.io/{NAME}/"
PLATFORM = CFG["platform"]  # "android" or "windows"
ACCENT = CFG.get("accent", "#2563eb")

UI = {
    "download": {"en": "Download", "fr": "Télécharger"},
    "for_android": {"en": "for Android", "fr": "pour Android"},
    "for_windows": {"en": "for Windows", "fr": "pour Windows"},
    "no_build": {"en": "No download is published yet.", "fr": "Aucun téléchargement publié pour l'instant."},
    "scan": {"en": "Scan with your Android phone to download it there.",
             "fr": "Scannez avec votre téléphone Android pour le télécharger directement dessus."},
    "or_here": {"en": "Or download the APK to this computer with the button.",
                "fr": "Ou téléchargez l'APK sur cet ordinateur avec le bouton."},
    "ios_only_android": {"en": "This app runs on Android phones and tablets only.",
                         "fr": "Cette application fonctionne uniquement sur les téléphones et tablettes Android."},
    "phone_on_android": {"en": "Tap the button, then open the downloaded file to install.",
                         "fr": "Appuyez sur le bouton, puis ouvrez le fichier téléchargé pour l'installer."},
    "not_windows": {"en": "Made for Windows 10 and 11 PCs. Open this page on your laptop to install it.",
                    "fr": "Conçue pour les PC Windows 10 et 11. Ouvrez cette page sur votre ordinateur pour l'installer."},
    "open_web": {"en": "Open the web app", "fr": "Ouvrir l'application web"},
    "features": {"en": "What it does", "fr": "Ce qu'elle fait"},
    "screens": {"en": "Screenshots", "fr": "Captures d'écran"},
    "install": {"en": "How to install", "fr": "Installation"},
    "good_to_know": {"en": "Good to know", "fr": "Bon à savoir"},
    "whats_new": {"en": "What's new in", "fr": "Nouveautés de la version"},
    "release_notes": {"en": "Release notes", "fr": "Notes de version"},
    "all_releases": {"en": "All versions", "fr": "Toutes les versions"},
    "source": {"en": "Source code", "fr": "Code source"},
    "wiki": {"en": "Wiki", "fr": "Wiki"},
    "portfolio": {"en": "Portfolio", "fr": "Portfolio"},
    "published": {"en": "Published", "fr": "Publiée le"},
    "checksum": {"en": "SHA-256 of the file", "fr": "Empreinte SHA-256 du fichier"},
    "footer": {"en": "Part of the projects of", "fr": "Fait partie des projets de"},
}

INSTALL = {
    "android": [
        {"en": "Download the APK with the button above.",
         "fr": "Téléchargez l'APK avec le bouton ci-dessus."},
        {"en": "Open the file. If Android asks, allow your browser to install unknown apps.",
         "fr": "Ouvrez le fichier. Si Android le demande, autorisez votre navigateur à installer des applis inconnues."},
        {"en": "Tap Install, then Open.", "fr": "Appuyez sur Installer, puis sur Ouvrir."},
    ],
    "windows": [
        {"en": "Download the .exe file with the button above.",
         "fr": "Téléchargez le fichier .exe avec le bouton ci-dessus."},
        {"en": "Run it. There is no installer: the app is a single file, so keep it in a folder such as Documents.",
         "fr": "Lancez-le. Pas d'installateur : l'application tient en un seul fichier, gardez-le dans un dossier comme Documents."},
        {"en": "If Windows SmartScreen says “Windows protected your PC”, click More info, then Run anyway.",
         "fr": "Si Windows SmartScreen affiche « Windows a protégé votre ordinateur », cliquez sur Informations complémentaires, puis sur Exécuter quand même."},
    ],
}


def esc(value):
    return html.escape(str(value), quote=True)


def t(text, tag="span", cls=""):
    """Both languages of a text; CSS shows the one the visitor chose."""
    if isinstance(text, str):
        text = {"en": text, "fr": text}
    klass = f' class="{cls}"' if cls else ""
    return "".join(f'<{tag} lang="{lang}"{klass}>{esc(text[lang])}</{tag}>' for lang in ("en", "fr"))


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def latest_release():
    try:
        rel = json.loads(gh("api", f"repos/{REPO}/releases/latest"))
    except subprocess.CalledProcessError:
        return None, None
    pattern = re.compile(CFG.get("asset", r"\.apk$"), re.I)
    asset = next((a for a in rel.get("assets", []) if pattern.search(a["name"])), None)
    return rel, asset


def fetch_asset(rel, asset):
    """Download the asset to measure it and hash it; copy it into the page for a private repo."""
    tmp = Path(tempfile.mkdtemp())
    gh("release", "download", rel["tag_name"], "-R", REPO, "-p", asset["name"], "-D", str(tmp))
    path = tmp / asset["name"]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if PRIVATE:
        (OUT / "download").mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, OUT / "download" / asset["name"])
        url = "download/" + asset["name"]
    else:
        url = asset["browser_download_url"]
    return url, digest, path.stat().st_size


def copy_image(src):
    source = ROOT / src
    if not source.is_file():
        print(f"missing image {src}, skipped")
        return None
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    target = OUT / "img" / source.name
    shutil.copy2(source, target)
    return "img/" + source.name


def qr_svg(url):
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return img.to_string(encoding="unicode")


def monogram():
    letter = esc(CFG["name"][:1].upper())
    return (f'<svg viewBox="0 0 96 96" aria-hidden="true"><rect width="96" height="96" rx="22" fill="{esc(ACCENT)}"/>'
            f'<text x="48" y="63" text-anchor="middle" font-size="46" font-weight="700" fill="#fff" '
            f'font-family="system-ui,sans-serif">{letter}</text></svg>')


def main():
    OUT.mkdir(exist_ok=True)
    rel, asset = latest_release()
    dl_url = digest = None
    size = 0
    if rel and asset:
        dl_url, digest, size = fetch_asset(rel, asset)

    icon_rel = copy_image(CFG["icon"]) if CFG.get("icon") else None
    icon_html = f'<img src="{icon_rel}" alt="" width="96" height="96">' if icon_rel else monogram()
    shots = []
    for shot in CFG.get("screenshots", []):
        src = copy_image(shot["src"])
        if src:
            shots.append((src, shot.get("alt", {"en": "", "fr": ""}), shot.get("kind", "phone")))
    hero_img = next((s for s in shots if s[2] == "hero"), None)
    gallery = [s for s in shots if s[2] != "hero"]

    platform_label = UI["for_android"] if PLATFORM == "android" else UI["for_windows"]
    version = rel["tag_name"] if rel else ""
    size_mb = f"{size / 1_048_576:.1f} MB" if size else ""

    if dl_url:
        button = (f'<a class="btn primary" href="{esc(dl_url)}" download>'
                  f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m0 0-5-5m5 5 5-5M5 21h14" fill="none" '
                  f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
                  f'<span>{t(UI["download"])} {t(platform_label)}</span></a>'
                  f'<p class="meta">{esc(version)} · {esc(asset["name"])} · {esc(size_mb)} · '
                  f'{t(UI["published"])} {esc(rel["published_at"][:10])}</p>')
    else:
        button = f'<p class="meta">{t(UI["no_build"])}</p>'

    web_btn = ""
    if CFG.get("web_url"):
        web_btn = f'<a class="btn" href="{esc(CFG["web_url"])}">{t(UI["open_web"])}</a>'

    device_notes = ""
    if PLATFORM == "android":
        device_notes += f'<p class="note on-android">{t(UI["phone_on_android"])}</p>'
        device_notes += f'<p class="note on-ios">{t(CFG.get("ios_note", UI["ios_only_android"]))}</p>'
        if dl_url:
            device_notes += (f'<div class="qr on-desktop"><div class="qr-code">{qr_svg(PAGE_URL)}</div>'
                             f'<div>{t(UI["scan"], "p")}{t(UI["or_here"], "p", "muted")}</div></div>')
    else:
        device_notes += f'<p class="note on-notwindows">{t(UI["not_windows"])}</p>'

    links = []
    if rel and not PRIVATE:
        links.append(f'<a href="{esc(rel["html_url"])}">{t(UI["release_notes"])}</a>')
        links.append(f'<a href="https://github.com/{REPO}/releases">{t(UI["all_releases"])}</a>')
        links.append(f'<a href="https://github.com/{REPO}">{t(UI["source"])}</a>')
        links.append(f'<a href="https://github.com/{REPO}/wiki">{t(UI["wiki"])}</a>')
    for extra in CFG.get("links", []):
        links.append(f'<a href="{esc(extra["url"])}">{t(extra["label"])}</a>')
    links.append(f'<a href="https://bosaj.vercel.app">{t(UI["portfolio"])}</a>')

    checksum = ""
    if digest:
        checksum = (f'<details class="sum"><summary>{t(UI["checksum"])}</summary>'
                    f'<code>{digest}</code></details>')

    features = "".join(
        f'<article class="card"><h3>{t(f["title"])}</h3><p>{t(f["text"])}</p></article>'
        for f in CFG.get("features", [])
    )
    gallery_html = ""
    if gallery:
        items = "".join(
            f'<figure class="{esc(kind)}"><img src="{src}" alt="{esc(alt.get("en", ""))}" loading="lazy"></figure>'
            for src, alt, kind in gallery
        )
        gallery_html = f'<section class="band"><div class="wrap"><h2>{t(UI["screens"])}</h2><div class="gallery">{items}</div></div></section>'

    steps = CFG.get("install", INSTALL[PLATFORM])
    install_html = "".join(f"<li>{t(s)}</li>" for s in steps)
    notes = "".join(f"<li>{t(n)}</li>" for n in CFG.get("notes", []))
    notes_html = (f'<div><h2>{t(UI["good_to_know"])}</h2><ul class="ticks">{notes}</ul></div>' if notes else "")

    whats_new = ""
    if rel and rel.get("body"):
        body = markdown.markdown(rel["body"], extensions=["tables", "fenced_code", "sane_lists"])
        whats_new = (f'<section class="wrap"><details class="notes"><summary>{t(UI["whats_new"])} {esc(version)}</summary>'
                     f'<div class="md">{body}</div></details></section>')

    hero_visual = ""
    if hero_img:
        hero_visual = f'<div class="hero-visual"><img src="{hero_img[0]}" alt="{esc(hero_img[1].get("en", ""))}"></div>'

    native = f'<span class="native" lang="ar" dir="rtl">{esc(CFG["name_native"])}</span>' if CFG.get("name_native") else ""
    og_image = (PAGE_URL + (hero_img or (gallery[0] if gallery else (icon_rel, None, None)))[0]) if (hero_img or gallery or icon_rel) else ""
    description = CFG["tagline"]["en"]

    page = f"""<!doctype html>
<html lang="en" data-lang="en" data-device="desktop">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(CFG["name"])} · {esc(platform_label["en"].replace("for ", "").strip())} {esc("app")}</title>
<meta name="description" content="{esc(description)}">
<meta property="og:title" content="{esc(CFG["name"])}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(PAGE_URL)}">
{f'<meta property="og:image" content="{esc(og_image)}">' if og_image else ''}
<link rel="icon" href="{esc(icon_rel or 'data:,')}">
<script>
(function () {{
  var h = document.documentElement, ua = navigator.userAgent, d = "desktop";
  if (/Android/i.test(ua)) d = "android";
  else if (/iPhone|iPad|iPod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)) d = "ios";
  else if (/Windows/i.test(ua)) d = "windows";
  h.setAttribute("data-device", d);
  var saved = null;
  try {{ saved = localStorage.getItem("lang"); }} catch (e) {{}}
  var lang = saved || ((navigator.language || "en").toLowerCase().indexOf("fr") === 0 ? "fr" : "en");
  h.setAttribute("data-lang", lang); h.lang = lang;
  document.addEventListener("click", function (e) {{
    var b = e.target.closest("[data-set-lang]");
    if (!b) return;
    var l = b.getAttribute("data-set-lang");
    h.setAttribute("data-lang", l); h.lang = l;
    try {{ localStorage.setItem("lang", l); }} catch (err) {{}}
  }});
}})();
</script>
<style>
  :root {{
    --accent: {ACCENT};
    --bg: #ffffff; --fg: #111827; --muted: #6b7280; --line: #e5e7eb; --card: #f9fafb;
    --tint: color-mix(in srgb, var(--accent) 10%, var(--bg));
    color-scheme: light dark;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg: #0b0d12; --fg: #f3f4f6; --muted: #9ca3af; --line: #1f2430; --card: #12151d;
             --tint: color-mix(in srgb, var(--accent) 16%, var(--bg)); }}
  }}
  * {{ box-sizing: border-box; }}
  html[data-lang="en"] [lang="fr"], html[data-lang="fr"] [lang="en"] {{ display: none !important; }}
  .on-android, .on-ios, .on-desktop, .on-notwindows {{ display: none; }}
  html[data-device="android"] .on-android, html[data-device="ios"] .on-ios {{ display: block; }}
  html[data-device="desktop"] .on-desktop, html[data-device="windows"] .on-desktop {{ display: flex; }}
  html[data-device="android"] .on-notwindows, html[data-device="ios"] .on-notwindows,
  html[data-device="desktop"] .on-notwindows {{ display: block; }}
  body {{ margin: 0; background: var(--bg); color: var(--fg);
         font: 16px/1.6 system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans Arabic", sans-serif; }}
  a {{ color: var(--accent); }}
  .wrap {{ max-width: 1040px; margin: 0 auto; padding: 0 1.25rem; }}
  .top {{ display: flex; align-items: center; justify-content: space-between; padding: 1rem 0; }}
  .brand {{ display: flex; align-items: center; gap: .6rem; font-weight: 700; color: var(--fg); text-decoration: none; }}
  .brand img, .brand svg {{ width: 32px; height: 32px; border-radius: 8px; }}
  .langs button {{ font: inherit; font-size: .85rem; border: 1px solid var(--line); background: transparent; color: var(--fg);
                  padding: .25rem .6rem; border-radius: 999px; cursor: pointer; }}
  html[data-lang="en"] [data-set-lang="en"], html[data-lang="fr"] [data-set-lang="fr"] {{ background: var(--fg); color: var(--bg); }}
  .hero {{ background: linear-gradient(180deg, var(--tint), var(--bg)); border-bottom: 1px solid var(--line); }}
  .hero-grid {{ display: grid; grid-template-columns: 1.1fr .9fr; gap: 2.5rem; align-items: center; padding: 2.5rem 0 3rem; }}
  .app-icon img, .app-icon svg {{ width: 88px; height: 88px; border-radius: 22px; box-shadow: 0 8px 24px rgba(0,0,0,.15); }}
  h1 {{ font-size: clamp(2rem, 4vw, 2.8rem); line-height: 1.1; margin: 1rem 0 .25rem; letter-spacing: -.02em; }}
  .native {{ display: block; text-align: left; font-size: 1.35rem; color: var(--muted); font-weight: 600; }}
  .tagline {{ font-size: 1.12rem; color: var(--fg); opacity: .85; margin: .9rem 0 1.4rem; max-width: 36rem; }}
  .chips {{ display: flex; flex-wrap: wrap; gap: .4rem; margin-bottom: 1.4rem; }}
  .chip {{ font-size: .8rem; padding: .2rem .65rem; border-radius: 999px; border: 1px solid var(--line); background: var(--bg); }}
  .actions {{ display: flex; flex-wrap: wrap; gap: .75rem; align-items: center; }}
  .btn {{ display: inline-flex; align-items: center; gap: .55rem; padding: .85rem 1.35rem; border-radius: 12px;
         font-weight: 700; text-decoration: none; border: 1px solid var(--line); color: var(--fg); background: var(--bg); }}
  .btn svg {{ width: 20px; height: 20px; }}
  .btn.primary {{ background: var(--accent); border-color: var(--accent); color: #fff; box-shadow: 0 6px 18px color-mix(in srgb, var(--accent) 35%, transparent); }}
  .btn.primary:hover {{ filter: brightness(1.06); }}
  .meta {{ font-size: .85rem; color: var(--muted); margin: .6rem 0 0; }}
  .note {{ margin: 1rem 0 0; padding: .7rem .9rem; border-radius: 10px; background: var(--card); border: 1px solid var(--line); font-size: .95rem; }}
  .qr {{ gap: 1rem; align-items: center; margin-top: 1.25rem; padding: .9rem; border: 1px solid var(--line); border-radius: 14px; background: var(--bg); max-width: 30rem; }}
  .qr-code {{ flex: none; width: 116px; height: 116px; background: #fff; border-radius: 8px; padding: 4px; }}
  .qr-code svg {{ width: 100%; height: 100%; }}
  .qr p {{ margin: 0 0 .3rem; font-size: .92rem; }}
  .muted {{ color: var(--muted); }}
  .links {{ display: flex; flex-wrap: wrap; gap: 1rem; margin-top: 1.4rem; font-size: .9rem; }}
  .sum {{ margin-top: .8rem; font-size: .8rem; color: var(--muted); }}
  .sum code {{ display: block; word-break: break-all; margin-top: .3rem; font-size: .75rem; }}
  .hero-visual img {{ width: 100%; height: auto; border-radius: 18px; box-shadow: 0 20px 50px rgba(0,0,0,.18); }}
  .hero-phone {{ display: flex; justify-content: center; }}
  .hero-phone img {{ max-height: 520px; width: auto; border-radius: 28px; border: 6px solid #111; box-shadow: 0 20px 50px rgba(0,0,0,.25); }}
  section.block {{ padding: 3rem 0; }}
  h2 {{ font-size: 1.5rem; margin: 0 0 1.25rem; letter-spacing: -.01em; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 1rem; }}
  .card {{ padding: 1.1rem 1.2rem; border: 1px solid var(--line); border-radius: 14px; background: var(--card); }}
  .card h3 {{ margin: 0 0 .35rem; font-size: 1.02rem; }}
  .card p {{ margin: 0; color: var(--muted); font-size: .94rem; }}
  .band {{ background: var(--card); border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); padding: 3rem 0; }}
  .gallery {{ display: flex; gap: 1rem; overflow-x: auto; padding-bottom: .75rem; scroll-snap-type: x mandatory; }}
  .gallery figure {{ margin: 0; flex: none; scroll-snap-align: start; }}
  .gallery figure.phone img {{ height: 440px; width: auto; border-radius: 20px; border: 1px solid var(--line); }}
  .gallery figure.wide img {{ height: 360px; width: auto; border-radius: 14px; border: 1px solid var(--line); }}
  .two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 2.5rem; }}
  ol.steps {{ counter-reset: s; list-style: none; padding: 0; margin: 0; }}
  ol.steps li {{ counter-increment: s; position: relative; padding: 0 0 1rem 2.6rem; }}
  ol.steps li::before {{ content: counter(s); position: absolute; left: 0; top: -.1rem; width: 1.8rem; height: 1.8rem; border-radius: 50%;
                        background: var(--accent); color: #fff; font-weight: 700; display: grid; place-items: center; font-size: .9rem; }}
  ul.ticks {{ list-style: none; padding: 0; margin: 0; }}
  ul.ticks li {{ padding: 0 0 .75rem 1.6rem; position: relative; }}
  ul.ticks li::before {{ content: ""; position: absolute; left: .2rem; top: .55rem; width: .55rem; height: .55rem; border-radius: 50%; background: var(--accent); }}
  details.notes {{ border: 1px solid var(--line); border-radius: 14px; padding: 1rem 1.25rem; margin: 0 0 3rem; background: var(--card); }}
  details.notes summary {{ cursor: pointer; font-weight: 700; }}
  .md {{ font-size: .95rem; }} .md code {{ font-size: .85em; word-break: break-all; }}
  footer {{ border-top: 1px solid var(--line); padding: 1.5rem 0 2.5rem; color: var(--muted); font-size: .85rem; }}
  @media (max-width: 820px) {{
    .hero-grid, .two {{ grid-template-columns: 1fr; }}
    .hero-phone img {{ max-height: 420px; }}
    .gallery figure.phone img {{ height: 380px; }}
    .gallery figure.wide img {{ height: 220px; }}
    .btn {{ width: 100%; justify-content: center; }}
  }}
</style>
</head>
<body>
<div class="wrap top">
  <a class="brand" href="./">{icon_html if not icon_rel else f'<img src="{icon_rel}" alt="">'}<span>{esc(CFG["name"])}</span></a>
  <div class="langs"><button type="button" data-set-lang="en">EN</button> <button type="button" data-set-lang="fr">FR</button></div>
</div>
<header class="hero">
  <div class="wrap hero-grid">
    <div>
      <div class="app-icon">{icon_html}</div>
      <h1>{esc(CFG["name"])}{native}</h1>
      <p class="tagline">{t(CFG["tagline"])}</p>
      <div class="chips">{"".join(f'<span class="chip">{t(c)}</span>' for c in CFG.get("chips", []))}</div>
      <div class="actions">{button}</div>
      <div class="actions" style="margin-top:.75rem">{web_btn}</div>
      {device_notes}
      {checksum}
      <nav class="links">{"".join(links)}</nav>
    </div>
    {hero_visual or (f'<div class="hero-phone"><img src="{gallery[0][0]}" alt="{esc(gallery[0][1].get("en", ""))}"></div>' if gallery else '')}
  </div>
</header>
<main>
  <section class="block"><div class="wrap"><h2>{t(UI["features"])}</h2><div class="cards">{features}</div></div></section>
  {gallery_html}
  <section class="block"><div class="wrap two">
    <div><h2>{t(UI["install"])}</h2><ol class="steps">{install_html}</ol></div>
    {notes_html}
  </div></section>
  {whats_new}
</main>
<footer><div class="wrap">{t(UI["footer"])} <a href="https://bosaj.vercel.app">Bosaj</a>.</div></footer>
</body>
</html>
"""
    (OUT / "index.html").write_text(page, encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Rendered {PAGE_URL}: release={version or 'none'} asset={asset['name'] if asset else 'none'} "
          f"size={size_mb or '-'} private={PRIVATE} images={len(shots)}")


if __name__ == "__main__":
    main()
