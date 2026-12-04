"""Compile the two TikZ illustrations with Tectonic."""
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copyfile
from analysis.paper_figures.paths import FIGURES

source = Path(__file__).parent
destination = FIGURES / "conditions"
with TemporaryDirectory() as directory:
    work = Path(directory)
    for name in ("route-schedule.tex", "route-schedule-figure.tex"):
        copyfile(source / name, work / name)
    diagram = (source / "figure-2.tex").read_text().split(r"\centering", 1)[1].split(r"\caption", 1)[0]
    (work / "network.tex").write_text(
        r"\documentclass[border=2pt]{standalone}\usepackage{amsmath,tikz}\begin{document}"
        + diagram + r"\end{document}", encoding="utf-8")
    for name in ("network", "route-schedule-figure"):
        subprocess.run(["tectonic", name + ".tex"], cwd=work, check=True)
        copyfile(work / (name + ".pdf"), destination / (name + ".pdf"))
