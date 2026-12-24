"""Simple A4 papers made from HTML. Every value must be escaped by `e` before it goes in."""
from __future__ import annotations

import html
import io
from typing import Any

import pymupdf

CSS = "body{font-family:sans-serif;font-size:10px}h1{font-size:18px}h2{font-size:12px;margin-top:10px}td,th{border:1px solid #999;padding:3px;text-align:left}table{border-collapse:collapse;width:100%}"


def e(v: Any) -> str:
    return html.escape(str(v))


def rows(heads: list, data: list) -> str:
    return "<table><tr>" + "".join(f"<th>{e(x)}</th>" for x in heads) + "</tr>" + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in d) + "</tr>" for d in data) + "</table>"


def pdf(parts: list[str], files: pymupdf.Archive | None = None) -> bytes:
    story, out, box = pymupdf.Story("".join(parts), CSS, archive=files or pymupdf.Archive()), io.BytesIO(), pymupdf.paper_rect("a4")
    writer, more = pymupdf.DocumentWriter(out), 1
    while more:
        page = writer.begin_page(box)
        more, _ = story.place(box + (40, 40, -40, -40))
        story.draw(page)
        writer.end_page()
    writer.close()
    return out.getvalue()
