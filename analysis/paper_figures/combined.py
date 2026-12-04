"""Arrange the four sensitivity panels in the paper's two-column layout."""
from io import BytesIO
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.pdfgen.canvas import Canvas
from analysis.paper_figures.paths import FIGURES

folder = FIGURES / "conditions"
labels = ["Battery capacity", "Charging power", "Station spacing", "Energy consumption"]
buffer = BytesIO()
canvas = Canvas(buffer, pagesize=(550, 328))
canvas.setFont("Times-Roman", 10)
panels = []
for i, name in enumerate(["battery", "power", "spacing", "consumption"]):
    panel = PdfReader(folder / (name + ".pdf")).pages[0]
    scale = min(270 / float(panel.mediabox.width), 146 / float(panel.mediabox.height))
    center = (i % 2 + .5) * 275
    bottom = 164 * (1 - i // 2)
    canvas.drawCentredString(center, bottom + 3, f"({chr(97 + i)}) {labels[i]}")
    transform = Transformation().scale(scale).translate(center - float(panel.mediabox.width)*scale/2, bottom+17)
    panels.append((panel, transform))
canvas.showPage()
canvas.save()
page = PdfReader(buffer).pages[0]
for panel, transform in panels:
    page.merge_transformed_page(panel, transform)
writer = PdfWriter()
writer.add_page(page)
writer.write(folder / "sensitivities.pdf")
