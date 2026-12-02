"""Bounded structural PDF validation; never render or execute uploaded files."""

from __future__ import annotations

import re
from io import BytesIO
from urllib.parse import urlsplit

from fastapi import HTTPException
from pypdf import PdfReader, apply_configuration
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, PdfObject

from app.schemas.admin.resume_versions import MAX_PDF_BYTES

# A portfolio resume does not need interactive actions, forms or embedded files.
_FORBIDDEN_KEYS = {
    "/JS",
    "/JavaScript",
    "/AA",
    "/OpenAction",
    "/EmbeddedFiles",
    "/EF",
    "/XFA",
    "/AcroForm",
    "/RichMediaContent",
}
_FORBIDDEN_TYPES = {"/EmbeddedFile", "/RichMedia", "/Movie", "/Sound", "/FileAttachment", "/3D"}
_ALLOWED_ACTIONS = {"/URI", "/GoTo"}


def _inspect_objects(root: PdfObject) -> None:
    pending: list[tuple[PdfObject, int]] = [(root, 0)]
    seen: set[tuple[int, int]] = set()
    visited = 0
    while pending:
        obj, depth = pending.pop()
        visited += 1
        if visited > 25000 or depth > 64:
            raise ValueError("PDF complexity limit")
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in seen:
                continue
            seen.add(key)
            resolved = obj.get_object()
            if resolved is None:
                raise ValueError("Missing PDF object")
            pending.append((resolved, depth + 1))
        elif isinstance(obj, DictionaryObject):
            if _FORBIDDEN_KEYS.intersection(obj):
                raise ValueError("Interactive or embedded content")
            if obj.get("/Type") in _FORBIDDEN_TYPES or obj.get("/Subtype") in _FORBIDDEN_TYPES:
                raise ValueError("Interactive or embedded content")
            if "/A" in obj:
                action = obj["/A"]
                if (
                    not isinstance(action, DictionaryObject)
                    or action.get("/S") not in _ALLOWED_ACTIONS
                    or "/Next" in action
                ):
                    raise ValueError("Unsafe action")
            if obj.get("/Type") == "/Action" and (
                obj.get("/S") not in _ALLOWED_ACTIONS or "/Next" in obj
            ):
                raise ValueError("Unsafe action")
            if "/URI" in obj:
                uri = str(obj["/URI"])
                if urlsplit(uri).scheme.lower() not in {"https", "http", "mailto"}:
                    raise ValueError("Unsafe link")
            pending.extend((value, depth + 1) for value in obj.values())
        elif isinstance(obj, ArrayObject):
            pending.extend((value, depth + 1) for value in obj)


def validate_resume_pdf(content: bytes) -> None:
    if not content or len(content) > MAX_PDF_BYTES:
        raise HTTPException(413 if content else 422, "PDF must contain 1 byte to 5 MiB")
    if not re.match(rb"%PDF-(?:1\.[0-7]|2\.0)[\r\n]", content) or not content.rstrip().endswith(
        b"%%EOF"
    ):
        raise HTTPException(422, "Upload a complete, valid PDF")
    try:
        # Context-local limits also bound compressed object streams while parsing.
        with apply_configuration(
            maximum_declared_stream_length=MAX_PDF_BYTES,
            zlib_maximum_output_length=20 * 1024 * 1024,
            lzw_maximum_output_length=20 * 1024 * 1024,
            run_length_maximum_output_length=20 * 1024 * 1024,
            array_based_stream_maximum_output_length=20 * 1024 * 1024,
            page_tree_maximum_entries=100,
            page_tree_maximum_depth=20,
            jbig2dec_binary=None,
        ):
            with PdfReader(BytesIO(content), strict=True, root_object_recovery_limit=0) as reader:
                if reader.is_encrypted:
                    raise ValueError("Encrypted PDF")
                if not 1 <= len(reader.pages) <= 20:
                    raise ValueError("Page count")
                _inspect_objects(reader.trailer)
    except Exception:
        # Parser errors can include file content; never return or log the exception.
        raise HTTPException(
            422,
            "PDF must be readable, unencrypted, 1–20 pages, without active or embedded content",
        ) from None
