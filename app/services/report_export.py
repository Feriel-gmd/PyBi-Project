"""Create slide-based PDF and PowerPoint exports from authorized dashboard data."""

from __future__ import annotations

from io import BytesIO
from math import ceil
from typing import Any
from xml.sax.saxutils import escape


def _safe_paragraph(value: Any) -> str:
    return escape("" if value is None else str(value)).replace("\n", "<br/>")


def _panel_pdf(panel: dict[str, Any], width: float, compact: bool):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Image, Paragraph, Table, TableStyle

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportPanelTitle",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=12 if compact else 16,
        leading=15 if compact else 19,
        textColor=colors.HexColor("#17345c"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "ReportPanelMeta",
        parent=styles["BodyText"],
        fontSize=8 if compact else 10,
        leading=11 if compact else 14,
        textColor=colors.HexColor("#52627a"),
        spaceAfter=6,
    )

    content = [Paragraph(_safe_paragraph(panel["title"]), title_style)]
    if panel["include_details"]:
        content.append(Paragraph(
            f"{_safe_paragraph(panel['dataset'])} · {_safe_paragraph(panel['version'])} · "
            f"{panel['rows']:,} of {panel['total_rows']:,} rows · {panel['columns']} columns",
            meta_style,
        ))

    if panel["include_chart"] and panel["chart_png"]:
        image = Image(BytesIO(panel["chart_png"]))
        image_width = width - 20
        image_height = 145 if compact else 355
        scale = min(image_width / image.imageWidth, image_height / image.imageHeight)
        image.drawWidth = image.imageWidth * scale
        image.drawHeight = image.imageHeight * scale
        content.append(image)

    if panel["kpis"]:
        cells = [
            Paragraph(
                f"<b>{_safe_paragraph(item['label'])}</b><br/>{_safe_paragraph(item['value'] if item['value'] is not None else '—')}",
                meta_style,
            )
            for item in panel["kpis"]
        ]
        content.append(Table(
            [cells],
            colWidths=[(width - 20) / max(len(cells), 1)] * len(cells),
            style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#edf3fb")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd8e8")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd8e8")),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]),
        ))

    return Table(
        [[content]],
        colWidths=[width],
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#d5deea")),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ]),
    )


def build_pdf_report(report_name: str, slides: list[dict[str, Any]]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

    output = BytesIO()
    page_width, _ = landscape(A4)
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=13 * mm,
        rightMargin=13 * mm,
        topMargin=12 * mm,
        bottomMargin=14 * mm,
        title=report_name,
        author="PyBI Studio",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportSlideTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=23,
        leading=27,
        alignment=0,
        textColor=colors.HexColor("#142c4c"),
        spaceAfter=6,
    )
    notes_style = ParagraphStyle(
        "ReportSlideNotes",
        parent=styles["BodyText"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#4e5e74"),
        spaceAfter=9,
    )

    story = []
    available_width = page_width - document.leftMargin - document.rightMargin
    for slide_index, slide in enumerate(slides):
        story.append(Paragraph(_safe_paragraph(slide["title"]), title_style))
        if slide["notes"]:
            story.append(Paragraph(_safe_paragraph(slide["notes"]), notes_style))
        if slide["panels"]:
            multiple = len(slide["panels"]) > 1
            columns = 2 if multiple else 1
            gap = 8
            cell_width = (available_width - gap * (columns - 1)) / columns
            panel_blocks = [
                _panel_pdf(panel, cell_width, compact=multiple)
                for panel in slide["panels"]
            ]
            rows = [panel_blocks[index:index + columns] for index in range(0, len(panel_blocks), columns)]
            if columns == 2 and rows and len(rows[-1]) == 1:
                rows[-1].append("")
            story.append(Table(
                rows,
                colWidths=[cell_width] * columns,
                hAlign="LEFT",
                style=TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), gap / 2),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]),
            ))
        if slide_index < len(slides) - 1:
            story.append(PageBreak())

    def draw_footer(canvas, _doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#d5deea"))
        canvas.line(document.leftMargin, 9 * mm, page_width - document.rightMargin, 9 * mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#69788d"))
        canvas.drawString(document.leftMargin, 5 * mm, f"{report_name} · PyBI Studio")
        canvas.drawRightString(page_width - document.rightMargin, 5 * mm, f"Slide {canvas.getPageNumber()}")
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return output.getvalue()


def _add_text(slide, text: str, left, top, width, height, *, size=12, color=(38, 51, 70), bold=False):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.LEFT
    run = paragraph.add_run()
    run.text = str(text or "")
    run.font.name = "Aptos"
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(*color)
    return box


def build_pptx_report(report_name: str, slides: list[dict[str, Any]]) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    blank = presentation.slide_layouts[6]
    blue = RGBColor(59, 130, 246)
    ink = (24, 39, 61)
    muted = (91, 106, 126)

    for slide_number, slide_data in enumerate(slides, start=1):
        slide = presentation.slides.add_slide(blank)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor(255, 255, 255)
        _add_text(slide, slide_data["title"], 0.55, 0.28, 12.2, 0.55, size=25, color=ink, bold=True)
        accent = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0.55), Inches(0.91), Inches(0.72), Inches(0.055)
        )
        accent.fill.solid()
        accent.fill.fore_color.rgb = blue
        accent.line.fill.background()
        if slide_data["notes"]:
            _add_text(slide, slide_data["notes"], 0.55, 1.02, 12.15, 0.45, size=11, color=muted)

        selected_panels = slide_data["panels"]
        if selected_panels:
            columns = 1 if len(selected_panels) == 1 else 2
            rows = ceil(len(selected_panels) / columns)
            gap = 0.16
            area_left, area_top = 0.55, 1.62 if slide_data["notes"] else 1.38
            area_width, area_height = 12.23, 5.45 if slide_data["notes"] else 5.69
            cell_width = (area_width - gap * (columns - 1)) / columns
            cell_height = (area_height - gap * (rows - 1)) / rows

            for index, panel in enumerate(selected_panels):
                row, column = divmod(index, columns)
                left = area_left + column * (cell_width + gap)
                top = area_top + row * (cell_height + gap)
                card = slide.shapes.add_shape(
                    MSO_SHAPE.ROUNDED_RECTANGLE,
                    Inches(left), Inches(top), Inches(cell_width), Inches(cell_height),
                )
                card.fill.solid()
                card.fill.fore_color.rgb = RGBColor(247, 249, 252)
                card.line.color.rgb = RGBColor(216, 225, 237)
                _add_text(slide, panel["title"], left + 0.16, top + 0.07, cell_width - 0.32, 0.3,
                          size=13, color=ink, bold=True)
                content_top = top + 0.43

                if panel["include_details"]:
                    detail = (
                        f"{panel['dataset']} · {panel['version']} · "
                        f"{panel['rows']:,}/{panel['total_rows']:,} rows · {panel['columns']} columns"
                    )
                    _add_text(slide, detail, left + 0.16, content_top, cell_width - 0.32, 0.25,
                              size=8, color=muted)
                    content_top += 0.27

                footer_height = 0.45 if panel["kpis"] else 0.08
                if panel["include_chart"] and panel["chart_png"]:
                    chart_height = max(0.6, top + cell_height - content_top - footer_height - 0.08)
                    chart_width = min(cell_width - 0.32, chart_height * (1200 / 650))
                    slide.shapes.add_picture(
                        BytesIO(panel["chart_png"]),
                        Inches(left + 0.16), Inches(content_top),
                        width=Inches(chart_width), height=Inches(chart_width / (1200 / 650)),
                    )
                if panel["kpis"]:
                    kpi_text = "    ·    ".join(
                        f"{item['label']}: {item['value'] if item['value'] is not None else '—'}"
                        for item in panel["kpis"]
                    )
                    _add_text(slide, kpi_text, left + 0.16, top + cell_height - 0.39,
                              cell_width - 0.32, 0.28, size=8, color=muted)

        _add_text(slide, f"{report_name}  ·  {slide_number}", 0.55, 7.16, 12.2, 0.18,
                  size=8, color=muted)

    output = BytesIO()
    presentation.save(output)
    return output.getvalue()
