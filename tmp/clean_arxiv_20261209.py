"""Prepare a minimal submission copy without changing the original archive."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys
from zipfile import ZipFile, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = Path(r"C:/Users/steffejb/Downloads/jtgvyjgtpthchvxpcycbvvstvwtwwtvx.zip")
OUTPUT = ROOT / "output/arxiv"
PROJECT = OUTPUT / "arxiv-clean-20261209"
ARCHIVE = OUTPUT / "long-haul-ev-truck-scheduling-arxiv-clean.zip"
REPORT = OUTPUT / "cleanup-report-20261209.json"

TEX_FILES = ("main.tex", "setup.tex", "SPPRC_steffen.tex", "Proofs_steffen.tex")
STRUCTURAL_COMMENTS = {
    "Motivation: electrification of long-haul freight and the importance of route duration",
    "Regulatory context: HoS constraints and their interaction with charging requirements",
    "Multi-day setting: recurring daily rests create charging opportunities and scheduling dependencies",
    "Problem and objective: joint scheduling of charging, breaks, and daily rests on prescribed routes",
    "Research gap",
    "Paper structure",
    "Route: node spacing is proportional to driving time.",
    "Schedule: block widths are proportional to activity duration.",
    "Drive to s_1",
    "Break and charge",
    "Drive to c_1",
    "Serve c_1",
    "Drive 30 min towards c_2",
    "Overnight rest",
    "Drive remaining 2.5 h to c_2",
    "Serve c_2",
    "Drive to destination",
    "Fixed HoS parameters used throughout the experiments",
    "Scenario design: tested values and base settings",
    "--- Bibliography ---",
    "Define the custom command",
}


def comment_index(line):
    """Find a TeX comment, respecting escaped percent signs and verb literals."""
    pos = 0
    while pos < len(line):
        if line[pos] == "\\":
            if line.startswith(r"\verb", pos) and not (
                pos + 5 < len(line) and line[pos + 5].isalpha()
            ):
                delimiter_pos = pos + 5
                if line[delimiter_pos:delimiter_pos + 1] == "*":
                    delimiter_pos += 1
                delimiter = line[delimiter_pos]
                end = line.find(delimiter, delimiter_pos + 1)
                if end == -1:
                    raise ValueError("Unclosed verb literal")
                pos = end + 1
                continue
            # An escaped character (including a backslash) is not a comment.
            pos += 2
        elif line[pos] == "%":
            return pos
        else:
            pos += 1
    return None


def remove_disabled_blocks(source):
    output = []
    inside = False
    blocks = 0
    discarded_lines = 0
    for line in source.splitlines(keepends=True):
        if line.strip() == r"\begin{comment}":
            assert not inside, "Nested comment block"
            inside = True
            blocks += 1
        if inside:
            discarded_lines += 1
            if line.strip() == r"\end{comment}":
                inside = False
            continue
        output.append(line)
    assert not inside, "Unclosed comment block"
    return "".join(output), blocks, discarded_lines


def active_text(source):
    source, _, _ = remove_disabled_blocks(source)
    active = []
    for line in source.splitlines(keepends=True):
        index = comment_index(line)
        if index is None:
            active.append(line)
        elif line[:index].strip():
            # TeX ignores the commented remainder, including the end of line.
            active.append(line[:index])
    return "".join(active)


def clean_tex(source):
    source, blocks, discarded_lines = remove_disabled_blocks(source)
    result = []
    removed = 0
    kept = 0
    for line in source.splitlines(keepends=True):
        index = comment_index(line)
        if index is None:
            result.append(line)
            continue
        body = line[index + 1:].strip()
        prefix = line[:index]
        structural = (
            body in STRUCTURAL_COMMENTS
            or not body.strip("%- ")
            or (body == "for adjustwidth" and r"\usepackage{changepage}" in prefix)
        )
        if structural:
            result.append(line)
            kept += 1
        else:
            removed += 1
            if prefix.strip():
                # Preserve TeX's whitespace suppression, but remove the note.
                result.append(prefix + "%\n")
    cleaned = "".join(result)
    assert active_text(source) == active_text(cleaned), "Active TeX changed"
    return cleaned, {
        "private_or_obsolete_comments_removed": removed,
        "structural_or_formatting_comments_retained": kept,
        "disabled_comment_blocks_removed": blocks,
        "disabled_block_lines_removed": discarded_lines,
    }


def resolve_file(name, extensions, available):
    candidates = [name] + [name + ext for ext in extensions]
    found = [candidate for candidate in candidates if candidate in available]
    assert found, f"Missing dependency: {name}"
    return found[0]


def main():
    if "--package" in sys.argv:
        report = json.loads(REPORT.read_text(encoding="utf-8"))
        assert sha256(ORIGINAL.read_bytes()).hexdigest() == report["original_sha256"]
        # Only explicit source dependencies are packaged, never compilation files.
        with ZipFile(ARCHIVE, "w", ZIP_DEFLATED, compresslevel=9) as archive:
            for name in report["retained_files"]:
                path = PROJECT / name
                assert sha256(path.read_bytes()).hexdigest() == report["clean_sha256"][name]
                archive.write(path, name)
        with ZipFile(ARCHIVE) as archive:
            assert archive.testzip() is None
            assert set(archive.namelist()) == set(report["retained_files"])
            for name in archive.namelist():
                assert sha256(archive.read(name)).hexdigest() == report["clean_sha256"][name]
        report["clean_archive"] = str(ARCHIVE)
        report["clean_archive_bytes"] = ARCHIVE.stat().st_size
        report["clean_archive_sha256"] = sha256(ARCHIVE.read_bytes()).hexdigest()
        REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"archive": str(ARCHIVE), "files": len(report["retained_files"]), "bytes": ARCHIVE.stat().st_size}))
        return

    with ZipFile(ORIGINAL) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)), "Duplicate archive names"
        for name in names:
            path = PurePosixPath(name)
            assert not path.is_absolute() and ".." not in path.parts and "\\" not in name
            assert ":" not in name and not name.endswith("/"), name
        assert archive.testzip() is None
        original = {name: archive.read(name) for name in names}

    cleaned = {}
    statistics = {}
    for name in TEX_FILES:
        source = original[name].decode("utf-8-sig")
        new_source, statistics[name] = clean_tex(source)
        assert active_text(source) == active_text(new_source), name
        cleaned[name] = new_source.encode("utf-8")

    needed = {"main.tex", "main.bbl"}
    pending = ["main.tex"]
    visited = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        source = active_text(cleaned[name].decode("utf-8"))
        for match in re.finditer(r"\\(?:input|include)\s*\{([^}]+)\}", source):
            dep = resolve_file(match.group(1), [".tex"], original)
            needed.add(dep)
            pending.append(dep)
        for match in re.finditer(r"\\includegraphics\*?(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}", source):
            needed.add(resolve_file(match.group(1), [".pdf", ".png", ".jpg", ".eps"], original))
        for match in re.finditer(r"\\bibliography\s*\{([^}]+)\}", source):
            for bib in match.group(1).split(","):
                needed.add(resolve_file(bib.strip(), [".bib"], original))
        for match in re.finditer(r"\\bibliographystyle\s*\{([^}]+)\}", source):
            needed.add(resolve_file(match.group(1), [".bst"], original))
    assert visited == set(TEX_FILES)
    assert len(needed) == 22, sorted(needed)

    combined = "\n".join(active_text(cleaned[n].decode("utf-8")) for n in TEX_FILES)
    label_counts = Counter(re.findall(r"\\label\s*\{([^}]+)\}", combined))
    duplicate_labels = [name for name, count in label_counts.items() if count > 1]
    refs = set(re.findall(r"\\(?:ref|eqref|autoref|pageref|cref|Cref)\*?\s*\{([^}]+)\}", combined))
    missing_refs = sorted(refs - set(label_counts))
    citation_keys = set()
    for match in re.finditer(r"\\(?:cite\w*|nocite)\*?(?:\s*\[[^\]]*\])*\s*\{([^}]+)\}", combined):
        citation_keys.update(key.strip() for key in match.group(1).split(","))
    bib_keys = set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", original["references.bib"].decode("utf-8-sig")))
    missing_citations = sorted(citation_keys - bib_keys - {"*"})
    assert not duplicate_labels, duplicate_labels
    assert not missing_refs, missing_refs
    assert not missing_citations, missing_citations

    PROJECT.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for name in sorted(needed):
        destination = PROJECT / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = cleaned.get(name, original[name])
        destination.write_bytes(data)
        hashes[name] = sha256(data).hexdigest()

    report = {
        "original_archive": str(ORIGINAL),
        "original_sha256": sha256(ORIGINAL.read_bytes()).hexdigest(),
        "source_directory": str(PROJECT),
        "retained_files": sorted(needed),
        "removed_files": sorted(set(names) - needed),
        "tex_cleanup": statistics,
        "active_tex_content_unchanged": True,
        "non_tex_files_byte_identical": True,
        "unresolved_references": missing_refs,
        "duplicate_labels": duplicate_labels,
        "unresolved_citations": missing_citations,
        "label_count": len(label_counts),
        "cited_reference_count": len(citation_keys),
        "clean_sha256": hashes,
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in {"clean_sha256", "original_sha256"}}, indent=2))


if __name__ == "__main__":
    main()
