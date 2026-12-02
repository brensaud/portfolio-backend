"""Safe response headers shared by public and private PDF downloads."""

import uuid

from fastapi import Response


def pdf_response(version_id: uuid.UUID, content: bytes) -> Response:
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="resume-{version_id}.pdf"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )
