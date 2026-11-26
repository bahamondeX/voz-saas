"""Editable presentation drafts created from local PowerPoint templates."""

from io import BytesIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.exc import PackageNotFoundError
from pptx.util import Inches, Pt

from .document_templates import TemplateError, replace_markers, required_markers, validate_template

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
PRESENTATION_MARKERS = ("negocio", "cliente", "servicios", "propuesta", "proximos_pasos")


def add_text(slide, x, y, width, height, text, size, *, bold=False):
    box = slide.shapes.add_textbox(x, y, width, height)
    box.text_frame.word_wrap = True
    paragraph = box.text_frame.paragraphs[0]
    run = paragraph.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.name = "Aptos"
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string("24463C")
    return box


def presentation_template():
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    for title, marker in (
        ("Propuesta comercial", "{{negocio}} · {{cliente}}"),
        ("Servicios", "{{servicios}}"),
        ("Propuesta", "{{propuesta}}"),
        ("Próximos pasos", "{{proximos_pasos}}"),
    ):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string("F5F2E8")
        add_text(slide, Inches(0.8), Inches(0.75), Inches(11.6), Inches(0.9), title, 33, bold=True)
        add_text(slide, Inches(0.8), Inches(2), Inches(11.6), Inches(4.8), marker, 23)
    return save(presentation)


def text_frames(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from text_frames(shape.shapes)
        if shape.has_text_frame:
            yield shape.text_frame
        if shape.has_table:
            yield from (cell.text_frame for cell in shape.table.iter_cells())


def save(presentation):
    result = BytesIO()
    presentation.save(result)
    return result.getvalue()


def render_presentation(template, fields):
    template = validate_template(template, "pptx")
    try:
        presentation = Presentation(BytesIO(template))
        if not 1 <= len(presentation.slides) <= 20:
            raise TemplateError("La plantilla PPTX debe tener entre 1 y 20 diapositivas.")
        if not (Inches(4) <= presentation.slide_width <= Inches(56)
                and Inches(3) <= presentation.slide_height <= Inches(56)):
            raise TemplateError("La plantilla PPTX tiene dimensiones no admitidas.")
        found = set()
        for slide in presentation.slides:
            for frame in text_frames(slide.shapes):
                for paragraph in frame.paragraphs:
                    replace_markers(paragraph.runs, fields, found)
            width = min(Inches(3.5), presentation.slide_width - Inches(0.2))
            stamp = add_text(slide, Inches(0.1), presentation.slide_height - Inches(0.42),
                             width, Inches(0.39), "BORRADOR DE PRUEBA", 12, bold=True)
            stamp.fill.solid()
            stamp.fill.fore_color.rgb = RGBColor.from_string("F5F2E8")
        required_markers(found, PRESENTATION_MARKERS)
        return save(presentation)
    except (PackageNotFoundError, KeyError, AttributeError, TypeError, ValueError) as exc:
        if isinstance(exc, TemplateError):
            raise
        raise TemplateError("PowerPoint no pudo abrir esa plantilla. Prueba con el modelo inicial.") from exc
