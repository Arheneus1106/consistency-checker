#!/usr/bin/env python3
"""
Cross-document consistency checker.

Scans every .docx file in a folder, works out each document's own identity
(number + version) from its filename, then scans the *text* of every
document for references to other documents (e.g. "Document 1"). If a
reference points to a version that no longer matches the current file
(or points to a document number that doesn't exist at all), it's reported
as an inconsistency.

Exit code is 1 if any inconsistency is found (so CI fails), 0 otherwise.
"""

import re
import sys
import yaml
import argparse
from pathlib import Path
from dataclasses import dataclass, field

try:
    import docx  # python-docx
except ImportError:
    print("ERROR: python-docx is not installed. Run: pip install -r requirements.txt")
    sys.exit(2)


@dataclass
class DocIdentity:
    number: str
    version: str | None
    matched_text: str
    filename: str


@dataclass
class Reference:
    number: str
    version: str | None
    matched_text: str
    source_file: str
    context: str


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    file: str
    message: str


def load_config(config_path: Path) -> dict:
    default = {
        "documents_folder": "documents",
        "extensions": [".docx"],
        "identity_pattern": r"(?i)\b(?:document|doc)\s*#?\s*(\d+)(?:[\s._-]+v?(\d+(?:\.\d+)?))?",
        "reference_pattern": r"(?i)\b(?:document|doc)\s*#?\s*(\d+)(?:[\s._-]+v?(\d+(?:\.\d+)?))?",
        "strict_bare_references": True,
    }
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f) or {}
        default.update(loaded)
    return default


def extract_full_text(path: Path) -> str:
    """Pull all readable text out of a .docx: paragraphs + table cells."""
    d = docx.Document(str(path))
    chunks = []
    for p in d.paragraphs:
        if p.text.strip():
            chunks.append(p.text)
    for table in d.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    chunks.append(cell.text)
    return "\n".join(chunks)


def identify(filename_stem: str, pattern: str) -> DocIdentity | None:
    m = re.search(pattern, filename_stem)
    if not m:
        return None
    number, version = m.group(1), m.group(2)
    return DocIdentity(number=number, version=version, matched_text=m.group(0).strip(), filename=filename_stem)


def find_references(text: str, pattern: str, source_file: str) -> list[Reference]:
    refs = []
    for m in re.finditer(pattern, text):
        number, version = m.group(1), m.group(2)
        start = max(0, m.start() - 30)
        end = min(len(text), m.end() + 30)
        context = text[start:end].replace("\n", " ").strip()
        refs.append(
            Reference(
                number=number,
                version=version,
                matched_text=m.group(0).strip(),
                source_file=source_file,
                context=f"...{context}...",
            )
        )
    return refs


def run(documents_folder: Path, config: dict) -> list[Issue]:
    issues: list[Issue] = []
    extensions = set(config["extensions"])
    identity_pattern = config["identity_pattern"]
    reference_pattern = config["reference_pattern"]
    strict_bare = config["strict_bare_references"]

    files = sorted(
        p for p in documents_folder.rglob("*")
        if p.is_file() and p.suffix.lower() in extensions and not p.name.startswith("~$")
    )

    if not files:
        issues.append(Issue("warning", str(documents_folder), "No documents found to check."))
        return issues

    registry: dict[str, DocIdentity] = {}
    all_texts: dict[str, str] = {}

    # Pass 1: work out each file's own identity from its filename.
    for f in files:
        ident = identify(f.stem, identity_pattern)
        if ident is None:
            issues.append(
                Issue(
                    "warning",
                    f.name,
                    f"Could not determine document identity from filename '{f.name}'. "
                    f"It will still be scanned for references, but can't be referenced by others.",
                )
            )
            continue
        if ident.number in registry:
            other = registry[ident.number]
            issues.append(
                Issue(
                    "error",
                    f.name,
                    f"Duplicate document number {ident.number}: both '{other.filename}' and "
                    f"'{f.name}' claim to be Document {ident.number}. Remove or rename one.",
                )
            )
            # Keep the first one found as the "current" version for further checks.
            continue
        registry[ident.number] = ident

    # Pass 2: read text and check references against the registry.
    for f in files:
        try:
            text = extract_full_text(f)
        except Exception as e:  # noqa: BLE001
            issues.append(Issue("error", f.name, f"Could not read file: {e}"))
            continue
        all_texts[f.name] = text

        for ref in find_references(text, reference_pattern, f.name):
            current = registry.get(ref.number)
            if current is None:
                issues.append(
                    Issue(
                        "error",
                        f.name,
                        f"References 'Document {ref.number}' ({ref.matched_text!r}) but no such "
                        f"document exists in {documents_folder.name}/. Context: {ref.context}",
                    )
                )
                continue

            if ref.version == current.version:
                continue  # matches exactly, all good

            if ref.version is None:
                if strict_bare and current.version is not None:
                    issues.append(
                        Issue(
                            "error",
                            f.name,
                            f"References bare 'Document {ref.number}' but the current version is "
                            f"'{current.matched_text}' (in {current.filename}). "
                            f"Update the reference to match. Context: {ref.context}",
                        )
                    )
                continue

            # Referenced a specific version that doesn't match current.
            issues.append(
                Issue(
                    "error",
                    f.name,
                    f"References '{ref.matched_text}' but the current version of Document "
                    f"{ref.number} is '{current.matched_text}' (in {current.filename}). "
                    f"Context: {ref.context}",
                )
            )

    return issues


def print_report(issues: list[Issue], as_gha_annotations: bool) -> None:
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]

    for i in issues:
        if as_gha_annotations:
            print(f"::{i.severity} file={i.file}::{i.message}")
        else:
            tag = "ERROR" if i.severity == "error" else "WARNING"
            print(f"[{tag}] {i.file}: {i.message}")

    print()
    print(f"Summary: {len(errors)} error(s), {len(warnings)} warning(s) across the checked documents.")


def write_markdown_report(issues: list[Issue], out_path: Path) -> None:
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    lines = ["# Document Consistency Report", ""]
    if not issues:
        lines.append("No issues found. All cross-document references are consistent.")
    else:
        lines.append(f"**{len(errors)} error(s), {len(warnings)} warning(s)**")
        lines.append("")
        if errors:
            lines.append("## Errors")
            for i in errors:
                lines.append(f"- **{i.file}**: {i.message}")
            lines.append("")
        if warnings:
            lines.append("## Warnings")
            for i in warnings:
                lines.append(f"- **{i.file}**: {i.message}")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Check cross-document consistency across .docx files.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--report", default="consistency_report.md", help="Path to write the markdown report")
    parser.add_argument("--gha", action="store_true", help="Emit GitHub Actions ::error::/::warning:: annotations")
    args = parser.parse_args()

    config = load_config(Path(args.config))
    documents_folder = Path(config["documents_folder"])

    if not documents_folder.exists():
        print(f"ERROR: documents folder '{documents_folder}' does not exist.")
        sys.exit(2)

    issues = run(documents_folder, config)
    print_report(issues, as_gha_annotations=args.gha)
    write_markdown_report(issues, Path(args.report))

    has_errors = any(i.severity == "error" for i in issues)
    sys.exit(1 if has_errors else 0)


if __name__ == "__main__":
    main()
