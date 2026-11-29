"""Read the text out of a document, split into sections with a location.

Supported without extra installs: plain text and code, Markdown, CSV/JSON/YAML,
HTML, PDF (PyMuPDF ships with Ultron), Word .docx, PowerPoint .pptx, Excel
.xlsx. Images and scanned PDFs are read with Windows OCR when ``ocr`` is on.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

TEXT_SUFFIXES = {
  ".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
  ".toml", ".ini", ".cfg", ".conf", ".xml", ".tex", ".srt", ".vtt",
  # code
  ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".go",
  ".rs", ".rb", ".php", ".swift", ".dart", ".scala", ".sql", ".sh", ".ps1", ".bat", ".r", ".m",
  ".lua", ".vue", ".svelte", ".css", ".scss",
}
HTML_SUFFIXES = {".html", ".htm"}
PDF_SUFFIXES = {".pdf"}
OFFICE_SUFFIXES = {".docx", ".pptx", ".xlsx"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}

MAX_PDF_OCR_PAGES = 40
MAX_SHEET_ROWS = 2000


class ExtractError(Exception):
  pass


@dataclass(frozen=True)
class Section:
  text: str
  location: str = ""  # "page 3", "slide 2", "sheet Budget"


def supported_suffixes(*, ocr: bool = False) -> set[str]:
  found = TEXT_SUFFIXES | HTML_SUFFIXES | PDF_SUFFIXES | OFFICE_SUFFIXES
  return found | IMAGE_SUFFIXES if ocr else found


def is_supported(path: Path, *, ocr: bool = False) -> bool:
  return path.suffix.lower() in supported_suffixes(ocr=ocr)


def extract_sections(path: Path, *, ocr: bool = False) -> list[Section]:
  suffix = path.suffix.lower()
  if suffix in PDF_SUFFIXES:
    sections = _pdf(path, ocr=ocr)
  elif suffix == ".docx":
    sections = _docx(path)
  elif suffix == ".pptx":
    sections = _pptx(path)
  elif suffix == ".xlsx":
    sections = _xlsx(path)
  elif suffix in HTML_SUFFIXES:
    sections = [Section(_html_text(_read_text(path)))]
  elif suffix in IMAGE_SUFFIXES:
    sections = [Section(_ocr_file(path))]
  else:
    sections = [Section(_read_text(path))]
  return [s for s in sections if s.text.strip()]


# --- plain text -------------------------------------------------------------------

def _read_text(path: Path) -> str:
  raw = path.read_bytes()
  if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):  # UTF-16 (Notepad "Unicode")
    return raw.decode("utf-16", errors="replace")
  if b"\x00" in raw[:4096]:
    raise ExtractError("binary file")
  try:
    return raw.decode("utf-8-sig")
  except UnicodeDecodeError:
    return raw.decode("cp1252", errors="replace")


class _TextOnly(HTMLParser):
  _SKIP = {"script", "style", "noscript", "head"}
  _BREAK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}

  def __init__(self) -> None:
    super().__init__(convert_charrefs=True)
    self.parts: list[str] = []
    self._skipping = 0

  def handle_starttag(self, tag, _attrs) -> None:
    if tag in self._SKIP:
      self._skipping += 1
    elif tag in self._BREAK:
      self.parts.append("\n")

  def handle_endtag(self, tag) -> None:
    if tag in self._SKIP and self._skipping:
      self._skipping -= 1
    elif tag in self._BREAK:
      self.parts.append("\n")

  def handle_data(self, data) -> None:
    if not self._skipping:
      self.parts.append(data)


def _html_text(html: str) -> str:
  parser = _TextOnly()
  parser.feed(html)
  text = "".join(parser.parts)
  text = re.sub(r"[ \t]+", " ", text)
  return re.sub(r"\n\s*\n+", "\n\n", text).strip()


# --- PDF ----------------------------------------------------------------------------

def _pdf(path: Path, *, ocr: bool) -> list[Section]:
  try:
    import fitz  # PyMuPDF
  except ImportError as exc:
    raise ExtractError("PDF needs pymupdf (pip install pymupdf)") from exc
  try:
    doc = fitz.open(path)
  except Exception as exc:  # noqa: BLE001
    raise ExtractError(f"cannot open PDF: {exc}") from exc
  try:
    if doc.needs_pass:
      raise ExtractError("PDF is password protected")
    sections = [
      Section(doc[i].get_text() or "", f"page {i + 1}") for i in range(doc.page_count)
    ]
    if sum(len(s.text.strip()) for s in sections) >= 40 or not ocr:
      return sections
    # A scan: no text layer. Read the pages with OCR.
    from PIL import Image  # noqa: PLC0415

    from maira.shared.utils.attachments import _ocr_image  # noqa: PLC0415

    scanned: list[Section] = []
    for i in range(min(doc.page_count, MAX_PDF_OCR_PAGES)):
      pix = doc[i].get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
      image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
      scanned.append(Section(_ocr_image(image), f"page {i + 1}"))
    return scanned
  finally:
    doc.close()


def _ocr_file(path: Path) -> str:
  from maira.shared.utils.attachments import AttachmentError, _read_image  # noqa: PLC0415

  try:
    return _read_image(path)
  except AttachmentError as exc:
    raise ExtractError(str(exc)) from exc


# --- Office (Open XML is a zip of XML files) -----------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _open_zip(path: Path) -> zipfile.ZipFile:
  try:
    return zipfile.ZipFile(path)
  except (zipfile.BadZipFile, OSError) as exc:
    raise ExtractError(f"cannot open {path.suffix} file: {exc}") from exc


def _xml(archive: zipfile.ZipFile, name: str) -> ElementTree.Element | None:
  try:
    return ElementTree.fromstring(archive.read(name))
  except (KeyError, ElementTree.ParseError):
    return None


def _docx(path: Path) -> list[Section]:
  with _open_zip(path) as archive:
    root = _xml(archive, "word/document.xml")
    if root is None:
      raise ExtractError("not a Word document")
    paragraphs: list[str] = []
    for para in root.iter(f"{_W}p"):
      text = "".join(
        node.text or ("\t" if node.tag == f"{_W}tab" else "")
        for node in para.iter()
        if node.tag in (f"{_W}t", f"{_W}tab")
      )
      paragraphs.append(text)
  return [Section("\n".join(paragraphs).strip())]


def _slide_number(name: str) -> int:
  match = re.search(r"(\d+)\.xml$", name)
  return int(match.group(1)) if match else 0


def _pptx(path: Path) -> list[Section]:
  sections: list[Section] = []
  with _open_zip(path) as archive:
    slides = sorted(
      (n for n in archive.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=_slide_number
    )
    for name in slides:
      root = _xml(archive, name)
      if root is None:
        continue
      lines = []
      for para in root.iter(f"{_A}p"):
        line = "".join(node.text or "" for node in para.iter(f"{_A}t")).strip()
        if line:
          lines.append(line)
      sections.append(Section("\n".join(lines), f"slide {_slide_number(name)}"))
  return sections


def _xlsx(path: Path) -> list[Section]:
  with _open_zip(path) as archive:
    shared: list[str] = []
    strings = _xml(archive, "xl/sharedStrings.xml")
    if strings is not None:
      for item in strings.iter(f"{_S}si"):
        shared.append("".join(node.text or "" for node in item.iter(f"{_S}t")))
    workbook = _xml(archive, "xl/workbook.xml")
    rels = _xml(archive, "xl/_rels/workbook.xml.rels")
    targets: dict[str, str] = {}
    if rels is not None:
      for rel in rels:
        target = rel.get("Target", "")
        targets[rel.get("Id", "")] = target if target.startswith("xl/") else f"xl/{target.lstrip('/')}"
    sheets: list[tuple[str, str]] = []
    if workbook is not None:
      for sheet in workbook.iter(f"{_S}sheet"):
        target = targets.get(sheet.get(f"{_R}id", ""), "")
        if target:
          sheets.append((sheet.get("name", "Sheet"), target))
    sections: list[Section] = []
    for name, target in sheets:
      root = _xml(archive, target)
      if root is None:
        continue
      rows: list[str] = []
      for row in root.iter(f"{_S}row"):
        cells: list[str] = []
        for cell in row.iter(f"{_S}c"):
          value = cell.find(f"{_S}v")
          inline = cell.find(f"{_S}is")
          if cell.get("t") == "s" and value is not None and (value.text or "").isdigit():
            index = int(value.text)
            cells.append(shared[index] if index < len(shared) else "")
          elif inline is not None:
            cells.append("".join(node.text or "" for node in inline.iter(f"{_S}t")))
          elif value is not None:
            cells.append(value.text or "")
        if any(c.strip() for c in cells):
          rows.append(" | ".join(cells))
        if len(rows) >= MAX_SHEET_ROWS:
          break
      sections.append(Section("\n".join(rows), f"sheet {name}"))
  return sections
