"""Generate the Final Audit PDF with every drawing annotation + appended Measurement Sheet, BOQ, BOM, and Audit Log."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pymupdf as fitz


def _trunc(text: Any, limit: int = 44) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _annot_color(annotation: Dict[str, Any], measurement: Optional[Dict[str, Any]]) -> tuple[float, float, float]:
    status = annotation.get("audit_status", "pending")
    if status == "flagged":
        return (0.76, 0.14, 0.12)
    if status == "verified":
        return (0.08, 0.50, 0.28)
    if measurement and measurement.get("deduct"):
        return (0.76, 0.43, 0.0)
    kind = annotation.get("kind")
    if kind == "line":
        return (0.78, 0.18, 0.18)
    if kind == "area":
        return (0.09, 0.45, 0.58)
    return (0.12, 0.40, 0.74)


def _format_dims(m: Dict[str, Any]) -> str:
    parts = []
    if m.get("nos") not in (None, 1, 1.0):
        parts.append(f"N={m['nos']:g}")
    if m.get("length") is not None:
        parts.append(f"L={m['length']:g}")
    if m.get("breadth") is not None:
        parts.append(f"B={m['breadth']:g}")
    if m.get("height") is not None:
        parts.append(f"H={m['height']:g}")
    if m.get("dia_mm") is not None:
        parts.append(f"Ø{m['dia_mm']:g}")
    if m.get("sides") not in (None, 1):
        parts.append(f"S={m['sides']}")
    return ", ".join(parts) or "–"


class _Pen:
    """Collects everything drawn on one page and writes it once. Writing after each mark reads the whole page again, which never ends on a big drawing."""

    def __init__(self, page: fitz.Page) -> None:
        self.shape = page.new_shape()

    def draw_rect(self, rect: fitz.Rect, **look: Any) -> None:
        self.shape.draw_rect(rect)
        self.shape.finish(**{"closePath": True, **look})

    def draw_polyline(self, points: List[fitz.Point], **look: Any) -> None:
        self.shape.draw_polyline(points)
        self.shape.finish(**look)

    def draw_circle(self, centre: fitz.Point, radius: float, **look: Any) -> None:
        self.shape.draw_circle(centre, radius)
        self.shape.finish(**look)

    def insert_text(self, at: fitz.Point, text: str, **look: Any) -> None:
        self.shape.insert_text(at, text, **look)

    def done(self) -> None:
        self.shape.commit()


def build_audit_pdf(
    source_pdf_path: str,
    out_pdf_path: str,
    annotations_by_page: Dict[str, List[Dict[str, Any]]],
    measurements: List[Dict[str, Any]],
    scales: Dict[str, float],
    project: Optional[Dict[str, Any]] = None,
    boq: Optional[List[Dict[str, Any]]] = None,
    bom: Optional[Dict[str, float]] = None,
    audit_events: Optional[List[Dict[str, Any]]] = None,
    qty_by_item: Optional[Dict[str, Dict[str, Any]]] = None,
    rule_version: int = 1,
    flow_status: str = "draft",
) -> str:
    """Annotate every drawing page and append full audit register, BOQ, BOM, and event trail pages."""
    meas_by_id = {m["item_id"]: m for m in measurements}
    qty_map = qty_by_item or {}
    boq_lines = boq or []
    bom_map = bom or {}
    events = audit_events or []
    proj = project or {}

    with fitz.open(source_pdf_path) as doc:
        total_drawing_pages = len(doc)
        # 1. Stamp and draw every annotation onto drawing pages
        for page_idx in range(total_drawing_pages):
            page = doc[page_idx]
            pen = _Pen(page)
            derot = page.derotation_matrix
            rect = page.rect
            scale_val = scales.get(str(page_idx))
            scale_str = f"{(1.0 / scale_val):.2f} pt/m" if scale_val else "Not calibrated"
            banner = (
                f"AUDIT PLAN | {proj.get('name', 'BOQ Studio Project')} "
                f"| Page {page_idx + 1}/{total_drawing_pages} | Scale: {scale_str} "
                f"| Rules v{rule_version} | Status: {flow_status.upper()}"
            )
            bar_rect = fitz.Rect(rect.x0 + 12, rect.y0 + 8, rect.x1 - 12, rect.y0 + 26)
            pen.draw_rect(bar_rect, color=(0.18, 0.24, 0.36), fill=(0.95, 0.97, 1.0), fill_opacity=0.88, width=0.8)
            pen.insert_text(
                fitz.Point(rect.x0 + 18, rect.y0 + 20),
                _trunc(banner, 130),
                fontsize=8.5,
                color=(0.10, 0.16, 0.28),
            )

            annots = annotations_by_page.get(str(page_idx), [])
            for idx, ann in enumerate(annots, start=1):
                item_id = ann.get("id", "")
                m = meas_by_id.get(item_id)
                color = _annot_color(ann, m)
                pts = [fitz.Point(*p) * derot for p in ann.get("points", [])]
                kind = ann.get("kind")
                if ann.get("parts") is not None:  # one work item drawn in many places
                    for part in ann["parts"]:
                        ps = [fitz.Point(*p) * derot for p in part]
                        if kind == "areas":
                            pen.draw_polyline(ps, color=color, fill=color, fill_opacity=0.12, width=1.0, closePath=True)
                        elif len(ps) >= 2:
                            pen.draw_polyline(ps, color=color, width=2.0, closePath=False)
                        else:
                            pen.draw_circle(ps[0], 5, color=color, fill=color)
                elif kind == "line" and len(pts) >= 2:
                    pen.draw_polyline(pts, color=color, width=2.2, closePath=False)
                    for pt in pts:
                        pen.draw_circle(pt, 3.0, color=color, fill=color)
                elif kind == "area" and len(pts) >= 3:
                    dashes = "[4 3] 0" if (m and m.get("deduct")) else None
                    pen.draw_polyline(
                        pts, color=color, fill=color, fill_opacity=0.14,
                        width=1.6, closePath=True, dashes=dashes,
                    )
                else:
                    for n_idx, pt in enumerate(pts, start=1):
                        pen.draw_circle(pt, 6.5, color=color, fill=color, width=0.6)
                        pen.insert_text(
                            fitz.Point(pt.x - 2.5, pt.y + 3),
                            str(n_idx), fontsize=7.5, color=(1, 1, 1),
                        )

                lpos = ann.get("label_pos") or (ann["points"][0] if ann.get("points") else [40, 40])
                pos = fitz.Point(*lpos) * derot
                q_info = qty_map.get(item_id, {})
                qty_str = f"{q_info['quantity']:g} {q_info['unit']}" if q_info.get("quantity") is not None else ""
                audit_tag = ann.get("audit_status", "pending").upper()
                badge_text = f"#{idx} {ann.get('label', item_id)}"
                if qty_str:
                    badge_text += f" | {qty_str}"
                if audit_tag != "PENDING":
                    badge_text += f" [{audit_tag}]"
                badge_text = _trunc(badge_text, 96)

                # Draw readable pill background for label
                est_w = max(72.0, len(badge_text) * 4.3 + 12)
                bx = max(rect.x0 + 10, min(pos.x - est_w / 2, rect.x1 - est_w - 10))
                by = max(rect.y0 + 30, min(pos.y - 18, rect.y1 - 24))
                pill = fitz.Rect(bx, by, bx + est_w, by + 14)
                pen.draw_rect(pill, color=color, fill=(1, 1, 1), fill_opacity=0.90, width=0.9)
                pen.insert_text(fitz.Point(bx + 5, by + 10), badge_text, fontsize=7.5, color=color)
            pen.done()

        # 2. Append Audit Summary, Measurement Sheet, BOQ, BOM, and Event Trail pages (A4 Landscape)
        W, H = 842.0, 595.0
        MARGIN = 32.0

        def new_report_page(title: str, subtitle: str) -> tuple[fitz.Page, float]:
            pg = doc.new_page(width=W, height=H)
            pg.draw_rect(fitz.Rect(MARGIN, 22, W - MARGIN, 56), color=(0.18, 0.26, 0.45), fill=(0.95, 0.97, 1.0), width=1)
            pg.insert_text((MARGIN + 12, 39), title, fontsize=12, color=(0.10, 0.16, 0.30))
            pg.insert_text((MARGIN + 12, 51), subtitle, fontsize=8.5, color=(0.35, 0.40, 0.50))
            return pg, 74.0

        def draw_table(
            title: str,
            headers: List[tuple[str, float]],
            rows: List[List[str]],
            start_page: Optional[fitz.Page] = None,
            start_y: float = 74.0,
        ) -> tuple[fitz.Page, float]:
            pg = start_page
            y = start_y
            if pg is None or y > H - 90:
                pg, y = new_report_page(
                    f"FINAL AUDIT REPORT — {proj.get('name', 'BOQ Studio')}",
                    f"Project ID: {proj.get('project_id', 'session')} | Rules v{rule_version} | Status: {flow_status.upper()}",
                )

            def draw_header(cur_pg: fitz.Page, cur_y: float, cont: bool = False) -> float:
                cur_pg.insert_text((MARGIN, cur_y), f"{title}{' (cont.)' if cont else ''}", fontsize=10.5, color=(0.12, 0.18, 0.32))
                cur_y += 6
                cur_pg.draw_rect(fitz.Rect(MARGIN, cur_y, W - MARGIN, cur_y + 18), color=(0.82, 0.85, 0.90), fill=(0.93, 0.95, 0.98), width=0.6)
                x = MARGIN + 4
                for col_name, col_w in headers:
                    cur_pg.insert_text((x, cur_y + 12), col_name, fontsize=8, color=(0.25, 0.30, 0.40))
                    x += col_w
                return cur_y + 20

            y = draw_header(pg, y, cont=False)
            if not rows:
                pg.insert_text((MARGIN + 6, y + 12), "None recorded.", fontsize=8.5, color=(0.45, 0.50, 0.58))
                return pg, y + 26

            for r_idx, row in enumerate(rows):
                if y > H - 42:
                    pg, y = new_report_page(
                        f"FINAL AUDIT REPORT — {proj.get('name', 'BOQ Studio')}",
                        f"Project ID: {proj.get('project_id', 'session')} | Rules v{rule_version} | Status: {flow_status.upper()}",
                    )
                    y = draw_header(pg, y, cont=True)
                if r_idx % 2 == 1:
                    pg.draw_rect(fitz.Rect(MARGIN, y, W - MARGIN, y + 16), fill=(0.98, 0.985, 0.995), width=0)
                pg.draw_line((MARGIN, y + 16), (W - MARGIN, y + 16), color=(0.88, 0.90, 0.93), width=0.4)
                x = MARGIN + 4
                for (col_name, col_w), val in zip(headers, row):
                    max_chars = max(6, int(col_w / 4.4))
                    pg.insert_text((x, y + 11), _trunc(val, max_chars), fontsize=7.8, color=(0.14, 0.18, 0.25))
                    x += col_w
                y += 16
            return pg, y + 18

        # Cover / Governance Summary
        pg, y = new_report_page(
            f"FINAL AUDIT CERTIFICATE & TRACEABILITY REPORT — {proj.get('name', 'BOQ Studio')}",
            f"Project ID: {proj.get('project_id', 'session')} | Code: {proj.get('code') or '—'} | Client: {proj.get('client') or '—'}",
        )
        users = ", ".join(m["name"] for m in proj.get("members", []) if m.get("role") == "user") or "Session User"
        evaluators = ", ".join(m["name"] for m in proj.get("members", []) if m.get("role") == "evaluator") or "Session Evaluator"
        grand_total = sum(float(l.get("amount", 0)) for l in boq_lines)
        pg.draw_rect(fitz.Rect(MARGIN, y, W - MARGIN, y + 66), color=(0.82, 0.85, 0.90), fill=(0.985, 0.99, 1.0), width=0.8)
        pg.insert_text((MARGIN + 10, y + 16), f"Drawing: {proj.get('pdf_name') or 'Attached Plan'} ({total_drawing_pages} page(s))", fontsize=9, color=(0.15, 0.2, 0.3))
        pg.insert_text((MARGIN + 10, y + 31), f"Assigned Users: {users}", fontsize=8.5, color=(0.2, 0.25, 0.35))
        pg.insert_text((MARGIN + 10, y + 46), f"Assigned Evaluators: {evaluators}", fontsize=8.5, color=(0.2, 0.25, 0.35))
        pg.insert_text((MARGIN + 430, y + 16), f"Workflow Status: {flow_status.upper()}", fontsize=9, color=(0.08, 0.45, 0.26) if flow_status == "signed_off" else (0.2, 0.25, 0.35))
        pg.insert_text((MARGIN + 430, y + 31), f"Rule Version: v{rule_version}", fontsize=8.5, color=(0.2, 0.25, 0.35))
        pg.insert_text((MARGIN + 430, y + 46), f"Estimated BOQ Total: {grand_total:,.2f} (verify sample rates)", fontsize=8.5, color=(0.15, 0.2, 0.3))
        y += 82

        # Measurement Sheet Table
        annot_lookup: Dict[str, tuple[int, Dict[str, Any]]] = {}
        for p_key, plist in annotations_by_page.items():
            for idx, a in enumerate(plist, start=1):
                annot_lookup[a["id"]] = (int(p_key) + 1, {**a, "_num": idx})

        meas_rows = []
        for m in measurements:
            mid = m["item_id"]
            pnum, a_info = annot_lookup.get(mid, (None, {}))
            q_info = qty_map.get(mid, {})
            meas_rows.append([
                f"{mid} ({'#' + str(a_info['_num']) if a_info else 'manual'})",
                str(pnum or (m["page_num"] + 1 if m.get("page_num") is not None else "—")),
                m.get("description", ""),
                _format_dims(m),
                "DEDUCT" if m.get("deduct") else "Add",
                q_info.get("activity_id") or m.get("activity_id") or "—",
                f"{q_info['quantity']:g} {q_info['unit']}" if q_info.get("quantity") is not None else f"— {m.get('measure_as', '')}",
                (a_info.get("audit_status") or ("manual" if not a_info else "pending")).upper(),
            ])
        pg, y = draw_table(
            "1. Measurement Sheet & Drawing Annotation Traceability",
            [("Item / Ref", 92), ("Pg", 26), ("Description", 210), ("Dimensions", 145), ("Sign", 46), ("Activity", 64), ("Qty", 95), ("Audit", 100)],
            meas_rows,
            pg,
            y,
        )

        # BOQ Table
        boq_rows = [
            [
                l.get("activity_id", ""),
                l.get("name", ""),
                l.get("unit", ""),
                f"{l.get('quantity', 0):g}",
                f"{l.get('rate', 0):,.2f}",
                f"{l.get('amount', 0):,.2f}",
                l.get("rate_source", ""),
            ]
            for l in boq_lines
        ]
        if boq_rows:
            boq_rows.append(["", "GRAND TOTAL", "", "", "", f"{grand_total:,.2f}", ""])
        pg, y = draw_table(
            "2. Bill of Quantities (BOQ)",
            [("Activity", 68), ("Description", 250), ("Unit", 46), ("Quantity", 74), ("Rate", 80), ("Amount", 96), ("Rate Source", 164)],
            boq_rows,
            pg,
            y,
        )

        # BOM Table
        bom_rows = []
        for key, qty in bom_map.items():
            mat, unit = key.split("|", 1) if "|" in key else (key, "")
            bom_rows.append([mat, unit, f"{qty:g}"])
        pg, y = draw_table(
            "3. Bill of Materials (BOM)",
            [("Material", 420), ("Unit", 120), ("Quantity", 238)],
            bom_rows,
            pg,
            y,
        )

        # Audit Trail Table
        ev_rows = [
            [
                str(ev.get("ts", ""))[:19].replace("T", " "),
                str(ev.get("actor", "")),
                str(ev.get("actor_role") or "—").upper(),
                str(ev.get("type", "")).replace("_", " "),
                ev.get("detail") or ev.get("reason") or ev.get("note") or ev.get("chosen") or ev.get("item_id") or "",
            ]
            for ev in events
        ]
        draw_table(
            "4. Human Decision Log",
            [("Timestamp (UTC)", 125), ("Person", 100), ("Role", 75), ("Action", 130), ("Details / Reason", 348)],
            ev_rows,
            pg,
            y,
        )

        doc.save(out_pdf_path)
    return out_pdf_path
