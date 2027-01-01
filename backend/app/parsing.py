"""Turn an uploaded file into plain text."""

import io
import logging
import math
import re
import zipfile
from collections import Counter
from collections.abc import Iterator

import docx
import pypdf
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.errors import PermanentError

log = logging.getLogger(__name__)

FILE_TYPES = {"pdf", "docx", "txt", "md", "json", "yaml", "yml"}
_MAX_UNPACKED = 200 * 1024 * 1024


def extract_text(data: bytes, file_type: str) -> str:
    text = {"pdf": _pdf, "docx": _docx}.get(file_type, _plain)(data)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        hint = " It may be a scan, and scanned pages are not supported yet." if file_type == "pdf" else ""
        raise PermanentError(f"No text was found in this file.{hint}")
    return text


def _plain(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", errors="replace")


def _pdf(data: bytes) -> str:
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PermanentError("This PDF is password protected. Upload an unlocked copy.")
        return _pdf_text(reader)
    except PermanentError:
        raise
    except Exception as exc:
        raise PermanentError("This PDF could not be read. It may be damaged.") from exc


def _pdf_text(reader: pypdf.PdfReader) -> str:
    """The text of all pages, with headings marked as in Markdown. A PDF knows them only as bookmarks or large print."""
    pages: list[list[str]] = []
    sizes: list[list[float]] = []
    for page in reader.pages:
        found: list[tuple[str, float]] = []

        def note(text, cm, tm, font, size, found=found):
            if text.strip():
                # The size on the page is the size of the font times the scale of both matrices.
                scale = math.hypot(tm[2], tm[3]) * math.hypot(cm[2], cm[3])
                found.extend(
                    (_key(line), round(size * scale, 1)) for line in text.split("\n") if line.strip()
                )

        lines = (page.extract_text(visitor_text=note) or "").split("\n")
        # A line that starts with “#” in a PDF, such as the top of a numbered table, is not a heading.
        pages.append([re.sub(r"^(\s*#+)[ \t]", "\\1\u00a0", line) for line in lines])
        sizes.append(_line_sizes(lines, found))
    levels = _bookmarks(reader, pages) or _large_print(pages, sizes)
    for (page_number, line_number), level in levels.items():
        line = pages[page_number][line_number].strip()
        pages[page_number][line_number] = f"\n{'#' * level} {line}\n"
    return "\n\n".join("\n".join(lines) for lines in pages)


def _key(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).casefold()


def _line_sizes(lines: list[str], found: list[tuple[str, float]]) -> list[float]:
    """The size of the print in each line. 0 if it is mixed or not known."""
    sizes, at = [], 0
    for line in lines:
        rest, seen = _key(line), set()
        while rest and at < len(found) and (not found[at][0] or rest.startswith(found[at][0])):
            if found[at][0]:
                seen.add(found[at][1])
                rest = rest[len(found[at][0]) :]
            at += 1
        sizes.append(seen.pop() if len(seen) == 1 and not rest else 0)
        if rest:  # lost the thread: find the next line that both have
            ahead = next((n for n in range(at, min(at + 200, len(found))) if found[n][0] == rest), None)
            at = at if ahead is None else ahead + 1
    return sizes


def _bookmarks(reader: pypdf.PdfReader, pages: list[list[str]]) -> dict[tuple[int, int], int]:
    levels: dict[tuple[int, int], int] = {}

    def walk(entries, level: int) -> None:
        for entry in entries:
            if isinstance(entry, list):
                walk(entry, level + 1)
                continue
            number, title = reader.get_destination_page_number(entry), _key(entry.title or "")
            if number is None or not 0 <= number < len(pages) or not title:
                continue
            place = _find_title(pages, number, title, levels)
            if place:
                levels[place] = min(level, 6)

    try:
        walk(reader.outline, 1)
    except Exception:  # damaged bookmarks don't make the text less useful
        log.warning("could not read the bookmarks of a PDF", exc_info=True)
        return {}
    return levels if len(levels) >= 3 else {}


def _find_title(pages: list[list[str]], number: int, title: str, taken) -> tuple[int, int] | None:
    """The line with a title. Some bookmarks point at the very end of the page before."""
    near = [
        (p, n, _key(line))
        for p in range(number, min(number + 2, len(pages)))
        for n, line in enumerate(pages[p])
        if line.strip() and len(line) <= 160 and (p, n) not in taken
    ]
    for p, n, key in near:
        if key == title:
            return p, n
    for p, n, key in near:
        # A long title runs over several lines, and a bookmark can leave out the number.
        number_only = key.endswith(title) and re.fullmatch(r"[a-z]?\d{1,6}", key.removesuffix(title))
        if number_only or (len(key) >= 8 and title.startswith(key)):
            return p, n
    return None


def _large_print(pages: list[list[str]], sizes: list[list[float]]) -> dict[tuple[int, int], int]:
    lines = [
        (p, n, line.strip(), size)
        for p, (page, page_sizes) in enumerate(zip(pages, sizes, strict=True))
        for n, (line, size) in enumerate(zip(page, page_sizes, strict=True))
        if line.strip() and size
    ]
    weight: Counter[float] = Counter()
    for _, _, line, size in lines:
        weight[size] += len(line)
    if not weight:
        return {}
    body = weight.most_common(1)[0][0]
    repeated = Counter(_key(line) for _, _, line, _ in lines)  # the top of every page
    large = [
        (p, n, size)
        for p, n, line, size in lines
        if size >= body * 1.12 and len(line) <= 120 and line[-1] not in ".,;" and repeated[_key(line)] < 3
        if re.search(r"[^\W\d_]{2}", line)
    ]
    if not 2 <= len(large) <= len(lines) / 4:
        return {}
    order = sorted({size for _, _, size in large}, reverse=True)
    levels: dict[tuple[int, int], int] = {}
    before: tuple[int, int, float] | None = None
    for p, n, size in large:
        if before != (p, n - 1, size):  # otherwise it is the second line of the same heading
            levels[p, n] = min(order.index(size) + 1, 6)
        before = (p, n, size)
    return levels


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > _MAX_UNPACKED:
                raise PermanentError("This Word file is too large once unpacked.")
        return "\n".join(_docx_lines(docx.Document(io.BytesIO(data))))
    except PermanentError:
        raise
    except Exception as exc:
        raise PermanentError("This Word file could not be read. It may be damaged.") from exc


def _docx_lines(document) -> Iterator[str]:
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            style = (block.style.name if block.style else "") or ""
            if style.startswith("Heading") and block.text.strip():
                level = int(style.split()[-1]) if style.split()[-1].isdigit() else 1
                yield f"\n{'#' * level} {block.text}\n"
            elif style == "Title" and block.text.strip():
                yield f"\n# {block.text}\n"
            elif style.startswith("List"):
                yield f"- {block.text}"
            else:
                yield block.text
        elif isinstance(block, Table):
            for row in block.rows:
                yield " | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells)
