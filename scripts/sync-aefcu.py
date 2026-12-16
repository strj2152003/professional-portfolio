#!/usr/bin/env python3
"""Publish all static AEFCU views from the same slide PDF.

Run from the repository root after updating Aeagle/member-solutions-center.pdf.
Requires PyMuPDF and Pillow. The default also rebuilds the landscape
Letter handout; --keep-letter checks the existing print file instead.
Commit the PDF, Letter handout, images and both HTML pages together.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MASTER = ROOT / "Aeagle/member-solutions-center.pdf"
LETTER = ROOT / "Aeagle/AEFCU_Handout_Letter.pdf"
EAGLE = ROOT / "eagle/index.html"
VIEWER = ROOT / "Aeagle/index.html"


def git_blob(path):
    content = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()


def rebuild_letter(master):
    # Landscape US Letter, 0.5-inch side margins; center the complete slide.
    # Keep the content and hyperlinks vector/selectable.
    with fitz.open() as document:
        mappings = []
        for slide in master:
            page = document.new_page(width=792, height=612)
            scale = min(720 / slide.rect.width, 540 / slide.rect.height)
            w, h = slide.rect.width * scale, slide.rect.height * scale
            target = fitz.Rect((792-w)/2, (612-h)/2, (792+w)/2, (612+h)/2)
            page.show_pdf_page(target, master, slide.number)
            mappings.append((scale, target))
        for slide in master:
            scale, target = mappings[slide.number]
            page = document[slide.number]
            for old in slide.get_links():
                link = {k:v for k,v in old.items() if k not in ("xref", "id")}
                source = old["from"]
                link["from"] = fitz.Rect(
                    target.x0+source.x0*scale, target.y0+source.y0*scale,
                    target.x0+source.x1*scale, target.y0+source.y1*scale)
                if link["kind"] == fitz.LINK_NAMED and str(link.get("page","")).isdigit():
                    link = {"kind":fitz.LINK_GOTO, "from":link["from"], "page":int(link["page"])-1, "to":fitz.Point(0,0)}
                if link["kind"] == fitz.LINK_GOTO:
                    dest_scale, dest_rect = mappings[link["page"]]
                    point = link.get("to", fitz.Point(0,0))
                    link["to"] = fitz.Point(dest_rect.x0+point.x*dest_scale,
                                            dest_rect.y0+point.y*dest_scale)
                if link["kind"] in (fitz.LINK_URI, fitz.LINK_GOTO):
                    page.insert_link(link)
                else:
                    raise ValueError(f"Unsupported PDF link on page {slide.number+1}: {old}")
        output = LETTER.with_suffix(".tmp.pdf")
        document.save(output, garbage=4, deflate=True)
        output.replace(LETTER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-letter", action="store_true")
    args = parser.parse_args()
    revision = git_blob(MASTER)[:8]
    asset_dir = ROOT / "Aeagle/pages" / revision
    asset_dir.mkdir(parents=True, exist_ok=True)
    with fitz.open(MASTER) as master:
        eagle = EAGLE.read_text()
        titles = re.findall(r'<option value="\d+">\d+\s+(.+?)</option>', eagle)
        assert len(master) == len(titles), "Slide count differs from interactive version"
        if not args.keep_letter:
            rebuild_letter(master)
        with fitz.open(LETTER) as paper:
            assert len(master) == len(paper), "Different PDF page counts"
            for number, (slide, printed) in enumerate(zip(master,paper), 1):
                assert slide.get_text() == printed.get_text(), f"Page {number}: content differs"
                assert printed.rect == fitz.Rect(0,0,792,612), f"Page {number}: not landscape Letter"
                assert len(slide.get_links()) == len(printed.get_links()), f"Page {number}: different link count"
        images = []
        for number, page in enumerate(master,1):
            pix = page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False)
            im = Image.frombytes("RGB", (pix.width,pix.height), pix.samples)
            name = f"slide-{number:02}.webp"
            im.save(asset_dir/name, "WEBP", quality=94, method=6)
            images.append(f"/Aeagle/pages/{revision}/{name}")

    # The interactive viewer and projected PDF viewer resolve this same manifest.
    eagle, replacements = re.subn(
        r'(<script type="application/json" id="images">).*?(</script>)',
        lambda m: m[1]+json.dumps(images, separators=(",",":"))+m[2], eagle, flags=re.S)
    assert replacements == 1
    EAGLE.write_text(eagle)
    viewer = VIEWER.read_text()
    viewer = re.sub(r'member-solutions-center\.pdf\?v=[a-zA-Z0-9-]+',
                    f'member-solutions-center.pdf?v={revision}',viewer)
    viewer = re.sub(r'AEFCU_Handout_Letter\.pdf\?v=[a-zA-Z0-9-]+',
                    f'AEFCU_Handout_Letter.pdf?v={git_blob(LETTER)[:8]}',viewer)
    viewer = re.sub(r"fetch\('/eagle/\?v=[a-zA-Z0-9-]+'",
                    f"fetch('/eagle/?v={revision}-shared'",viewer)
    VIEWER.write_text(viewer)
    print(f"Verified and synchronized {len(images)} slides, revision {revision}")


if __name__ == "__main__":
    main()
