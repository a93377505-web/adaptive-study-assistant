"""Source locators are calculated from extracted source spans, never by the model."""
import io
import re
import unicodedata


def normalize(text):
    return " ".join(text.split())


def split_text(text, limit=2200):
    text = normalize(text)
    while text:
        end = len(text) if len(text) <= limit else text.rfind(" ", limit // 2, limit)
        if end < 1:
            end = limit
        yield text[:end]
        text = text[end:].strip()


def timestamp(seconds):
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


def locator(spans):
    first, last = spans[0], spans[-1]
    if first["kind"] == "media":
        start, end = timestamp(first["start_time"]), timestamp(last["end_time"])
        return f"التوقيت {start} – {end}"
    page = first["page"]
    a, b = first.get("paragraph"), last.get("paragraph")
    label = f"صفحة {page}"
    if a is not None and b is not None:
        label += f"، الفقرة {a}" if a == b else f"، الفقرات {a}–{b}"
    return label


def pack(units, limit=2100):
    """Pack adjacent source units with character offsets for accurate citation lookup."""
    text = ""
    spans = []
    for raw, meta in units:
        value = normalize(raw)
        if not value:
            continue
        if text and len(text) + len(value) + 1 > limit:
            yield {"label": locator(spans), "text": text, "spans": spans}
            text, spans = "", []
        if text:
            text += " "
        spans.append({**meta, "start": len(text), "end": len(text) + len(value)})
        text += value
    if spans:
        yield {"label": locator(spans), "text": text, "spans": spans}


def pdf_sources(raw, progress=None):
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise ValueError("الملف محمي بكلمة مرور.")
    sources = []
    for page_number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        # Blank lines are explicit paragraph separators. Without reliable
        # boundaries, give the real page number rather than guessing paragraphs.
        paragraphs = [part for part in re.split(r"\n\s*\n+", text) if normalize(part)]
        units = []
        for number, paragraph in enumerate(paragraphs, 1):
            meta = {"kind": "pdf", "page": page_number}
            if len(paragraphs) > 1:
                meta["paragraph"] = number
            units.extend((chunk, meta) for chunk in split_text(paragraph, 2000))
        sources.extend(pack(units))
        if progress:
            progress(page_number, len(reader.pages))
    return sources


def media_sources(segments):
    units = [(segment.text, {"kind": "media", "start_time": segment.start,
                             "end_time": segment.end}) for segment in segments]
    return list(pack(units))


def source_units(source):
    spans = source.get("spans") or [{"start": 0, "end": len(source["text"])}]
    return [f"S{index}: {source['text'][span['start']:span['end']]}"
            for index, span in enumerate(spans, 1)]


def _search_form(text):
    """Normalize formatting while retaining the original character offsets."""
    chars, offsets = [], []
    def separator(index):
        if chars and chars[-1] != " ":
            chars.append(" ")
            offsets.append(index)
    for index, original in enumerate(text):
        for ch in unicodedata.normalize("NFKC", original).casefold():
            category = unicodedata.category(ch)
            if category.startswith("M") or ch == "ـ":
                continue
            if category.startswith(("L", "N")) or ch in "+−%":
                chars.append(ch)
                offsets.append(index)
            elif ch in ".,٫-" and ((index > 0 and text[index - 1].isdigit()) or
                                     (index + 1 < len(text) and text[index + 1].isdigit())):
                chars.append(ch)
                offsets.append(index)
            else:
                separator(index)
    if chars and chars[-1] == " ":
        chars.pop()
        offsets.pop()
    return "".join(chars), offsets


def _ranges(text, quoted):
    quote = normalize(quoted or "")
    if not quote:
        return []
    # First prefer an exact literal quotation.
    exact = []
    offset = text.find(quote)
    while offset != -1:
        exact.append((offset, offset + len(quote)))
        offset = text.find(quote, offset + 1)
    if exact:
        return exact
    # PDF line-breaks, punctuation, ligatures and Arabic diacritics often vary.
    # Match only the same normalized words, not a semantic or fuzzy guess.
    haystack, offsets = _search_form(text)
    needle, _ = _search_form(quote)
    if len(needle) < 3:
        return []
    matches = []
    offset = haystack.find(needle)
    while offset != -1:
        end = offset + len(needle)
        if (offset == 0 or haystack[offset - 1] == " ") and (end == len(haystack) or haystack[end] == " "):
            matches.append((offsets[offset], offsets[end - 1] + 1))
        offset = haystack.find(needle, offset + 1)
    return matches


def _range_locator(source, ranges):
    spans = source.get("spans", [])
    matches = [span for span in spans if any(
        span["start"] < end and span["end"] > start for start, end in ranges)]
    return locator(matches) if matches else source["label"]


def resolve_evidence(source, evidence="", unit_ids=""):
    """Always display verbatim source data; derive the locator from real spans."""
    text = source["text"]
    ranges = _ranges(text, evidence)
    if ranges:
        start, end = ranges[0]
        return text[start:end], _range_locator(source, ranges), "quote"

    spans = source.get("spans", [])
    selected = sorted({int(n) - 1 for n in re.findall(r"\bS(\d+)\b", unit_ids or "", re.I)})
    if selected and spans and all(0 <= index < len(spans) for index in selected):
        start, end = spans[selected[0]]["start"], spans[selected[-1]]["end"]
        return text[start:end], _range_locator(source, [(start, end)]), "reference"

    # The entire section is the actual material supplied to the model.
    # Its page/time range is truthful when the more precise quote is unavailable.
    return text, source["label"], "section"


def evidence_locator(source, evidence):
    ranges = _ranges(source["text"], evidence)
    if not ranges:
        raise ValueError("تعذر مطابقة الاقتباس مع النص الأصلي.")
    return _range_locator(source, ranges)


def has_study_text(source):
    words = re.findall(r"[^\W\d_]+", source["text"], flags=re.UNICODE)
    return len(words) >= 4 and len("".join(words)) >= 18


def extractive_point(source):
    text = source["text"]
    first = re.split(r"(?<=[.!؟؛])\s+", text, maxsplit=1)[0]
    if len(first) > 450:
        first = first[:450].rsplit(" ", 1)[0] or first[:450]
    return first

def source_language(source):
    """Prefer the language identified by Whisper; otherwise use source script."""
    language = source.get("language")
    if language in {"ar", "en"}:
        return language
    text = source.get("text", "")
    arabic = len(re.findall(r"[\u0600-\u06ff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "ar" if arabic >= latin else "en"


