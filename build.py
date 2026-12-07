#!/usr/bin/env python3
"""Build the static site in docs/.

    python build.py            # regenerate docs/*.html and docs/diytools.zip
    DIY_SITE_URL=https://example.com/DIY python build.py

Needs only jinja2. The generated files are committed, so serving docs/ is enough.
"""

import os
import re
import zipfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

import content

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
SITE = os.environ.get("DIY_SITE_URL", "https://larsenv.github.io/DIY").rstrip("/")

env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)


def strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


def breadcrumbs(*items):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": f"{SITE}/{page}"}
            for i, (name, page) in enumerate(items, start=1)
        ],
    }


def tool_jsonld(tool):
    return [
        {
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": tool["name"],
            "url": f"{SITE}/{tool['page']}",
            "description": tool["description"],
            "applicationCategory": "MultimediaApplication",
            "operatingSystem": "Any (web browser)",
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        },
        {
            "@context": "https://schema.org",
            "@type": "HowTo",
            "name": f"How to use {tool['name']}",
            "step": [
                {"@type": "HowToStep", "position": i, "text": strip_tags(s)}
                for i, s in enumerate(tool["steps"], 1)
            ],
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": strip_tags(a)}}
                for q, a in tool["faq"]
            ],
        },
        breadcrumbs(("Home", ""), (tool["name"], tool["page"])),
    ]


def render(name: str, out: str, **ctx) -> None:
    ctx.setdefault("site", SITE)
    ctx.setdefault("tools", content.TOOLS)
    ctx.setdefault("canonical", "/" + ctx["page"] if ctx["page"] != "index.html" else "/")
    ctx.setdefault("jsonld", [])
    (DOCS / out).write_text(env.get_template(name).render(**ctx), encoding="utf-8")


def build_pages() -> None:
    render(
        "index.html",
        "index.html",
        page="index.html",
        title="WarioWare D.I.Y. Tools: MIDI, Image and Comic Converters",
        description=(
            "Free tools for WarioWare D.I.Y.: convert MIDI files to music records, "
            "images to microgame cels and PNG panels to comics, then listen to the result in your browser."
        ),
        jsonld=[
            {
                "@context": "https://schema.org",
                "@type": "WebSite",
                "name": "WarioWare D.I.Y. Tools",
                "url": SITE + "/",
                "inLanguage": "en",
            }
        ],
    )
    for key, tool in content.TOOLS.items():
        render(
            "tool.html",
            tool["page"],
            key=key,
            tool=tool,
            page=tool["page"],
            title=tool["title"],
            description=tool["description"],
            jsonld=tool_jsonld(tool),
        )
    render(
        "format.html",
        "mio-format.html",
        page="mio-format.html",
        facts=content.MIO_FACTS,
        title="WarioWare D.I.Y. MIO File Format: Music, Comic and Sprite Limits",
        description=(
            "Reference for the WarioWare D.I.Y. .mio record format: file sizes, music voices, "
            "tempo range, block layout, instruments, drum sets and comic panel format."
        ),
        jsonld=[breadcrumbs(("Home", ""), ("MIO format", "mio-format.html"))],
    )
    render(
        "404.html",
        "404.html",
        page="404.html",
        title="Page not found | WarioWare D.I.Y. Tools",
        description="This page does not exist.",
        canonical="/",
    )
    pages = ["index.html"] + [t["page"] for t in content.TOOLS.values()] + ["mio-format.html"]
    urls = "".join(f"<url><loc>{SITE}/{'' if p == 'index.html' else p}</loc></url>" for p in pages)
    (DOCS / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
        encoding="utf-8",
    )
    (DOCS / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n", encoding="utf-8")


def build_bundle() -> None:
    """Zip the converters; the web worker unpacks this into Pyodide's file system."""
    target = DOCS / "diytools.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted((ROOT / "diytools").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                info = zipfile.ZipInfo(str(path.relative_to(ROOT)), date_time=(2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, path.read_bytes())  # fixed timestamp: reproducible output


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    (DOCS / ".nojekyll").touch()
    build_pages()
    build_bundle()
    print("built", DOCS)
