import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader


def extract_pages(path: Path) -> list[tuple[int, str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with path.open("rb") as source:
            pages = PdfReader(source).pages
            return [
                (page_number, text)
                for page_number, page in enumerate(pages, start=1)
                if (text := page.extract_text())
            ]

    if suffix == ".pptx":
        with ZipFile(path) as presentation:
            slide_names = sorted(
                (
                    name
                    for name in presentation.namelist()
                    if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
                ),
                key=lambda name: int(re.search(r"\d+", name).group()),
            )
            return [
                (
                    int(re.search(r"\d+", name).group()),
                    " ".join(
                        element.text or ""
                        for element in ElementTree.fromstring(
                            presentation.read(name)
                        ).iter()
                        if element.tag.endswith("}t")
                    ),
                )
                for name in slide_names
            ]

    if suffix in {".txt", ".md"}:
        return [(1, path.read_text(encoding="utf-8", errors="replace"))]

    raise ValueError(f"Unsupported knowledge-base file type: {suffix}")


def chunk_text(
    text: str, chunk_size: int = 1800, overlap: int = 250
) -> list[str]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and overlap smaller than it")

    normalized = re.sub(r"\s+", " ", text).strip()
    chunks: list[str] = []
    start = 0

    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start, end)
            if boundary > start + chunk_size // 2:
                end = boundary

        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end == len(normalized):
            break
        start = max(end - overlap, start + 1)
        while start < len(normalized) and normalized[start].isspace():
            start += 1

    return chunks