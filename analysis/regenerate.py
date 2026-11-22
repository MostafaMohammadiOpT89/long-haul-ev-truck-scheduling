"""Regenerate all paper comparisons supported by the current summary and details."""
import json
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile, ZIP_DEFLATED

from analysis.common.paper_results import ROOT, OUTPUT, input_audit, load_summary, sha


def sync_manuscript():
    """Install current assets at the paths used by the manuscript and snippets."""
    if OUTPUT.resolve() != (ROOT / "analysis").resolve():
        return  # An explicit output override is an isolated review build.
    manuscript = ROOT / "manuscript/synch_paper_latex"
    installed = {}

    def install(source, relative):
        destination = manuscript / relative
        if not destination.resolve().is_relative_to(manuscript.resolve()):
            raise ValueError(f"Asset destination outside manuscript: {relative}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists() or sha(source) != sha(destination):
            copyfile(source, destination)
        installed[relative] = dict(source=str(source.relative_to(ROOT)), sha256=sha(source))

    condition_snippets = {"base_comparison.tex", "sensitivities.tex", "penalty_parts.tex", "charge_split.tex", "operations.tex", "overnight_charging.tex"}
    snippets = condition_snippets | {"charging_comparison.tex", "simple_rules.tex"}
    with ZipFile(OUTPUT / "paper_results.zip") as bundle:
        for name in bundle.namelist():
            path = Path(name)
            if name.startswith("figures/") and path.suffix == ".pdf":
                section = path.parts[1]
                source = OUTPUT / section / "figures" / path.name
                install(source, name)
                install(source.with_suffix(".png"), str(path.with_suffix(".png")).replace("\\", "/"))
            elif name.startswith("tables/") and path.suffix == ".tex":
                install(OUTPUT / path.parts[1] / "tables" / path.name, name)
            elif name in snippets:
                section = "conditions" if name in condition_snippets else (
                    "charging_policy" if name == "charging_comparison.tex" else "simple_rules")
                source = OUTPUT / section / ("latex" if section == "conditions" else "") / name
                install(source, "results/" + name)
    # The main manuscript uses combined condition figures.
    for source_stem, destination_stem in [("base_comparison", "base_case"), ("sensitivities", "sensitivities")]:
        for extension in ["pdf", "png"]:
            install(OUTPUT / f"conditions/previews/{source_stem}.{extension}",
                    f"figures/conditions/{destination_stem}.{extension}")
    # Remove the obsolete compatibility copy; base_case is the only table name.
    (manuscript / "tables/conditions/base_summary.tex").unlink(missing_ok=True)
    (OUTPUT / "manuscript_assets.json").write_text(json.dumps(installed, indent=2) + "\n", encoding="utf-8")
    print(f"Installed {len(installed)} current manuscript assets.")


def main():
    from analysis.conditions.audit import main as audit
    from analysis.conditions.run import main as conditions
    from analysis.charging_policy.run import main as charging
    from analysis.simple_rules.run import main as heuristics

    audit()
    conditions()
    charging()
    heuristics()
    metadata = input_audit(load_summary())
    (OUTPUT / "input_audit.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    # Include only this run's explicitly packaged assets, never historical globs.
    bundles = [OUTPUT / "conditions/conditions.zip", OUTPUT / "charging_policy/charging_comparison.zip",
               OUTPUT / "simple_rules/simple_rules.zip"]
    with ZipFile(OUTPUT / "paper_results.zip", "w", ZIP_DEFLATED) as target:
        for path in bundles:
            with ZipFile(path) as source:
                for entry in source.infolist():
                    if entry.filename != "preview.tex":
                        target.writestr(entry.filename, source.read(entry))
        preview = "\n".join([
            r"\documentclass{article}", r"\usepackage[a4paper,margin=20mm]{geometry}",
            r"\input{packages}", r"\begin{document}",
            r"\input{base_comparison}", r"\clearpage\input{sensitivities}",
            *([r"\clearpage\input{overnight_charging}"] if metadata["overnight_disabled_records"] else []),
            *([r"\clearpage\input{tables/conditions/penalty_summary}",
               r"\clearpage\input{charge_split}", r"\clearpage\input{operations}"] if metadata["detail_records"] else []),
            r"\clearpage\input{charging_comparison}", r"\input{tables/charging_policy/summary}",
            r"\clearpage\input{simple_rules}", r"\input{tables/simple_rules/summary}", r"\end{document}", ""])
        target.writestr("preview.tex", preview)
        target.write(OUTPUT / "input_audit.json", "input_audit.json")
    sync_manuscript()
    print("Paper bundle:", OUTPUT / "paper_results.zip")


if __name__ == "__main__":
    main()
