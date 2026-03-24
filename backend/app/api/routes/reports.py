"""Report generation routes — prompt-based, multi-format export."""
from __future__ import annotations
import io, uuid
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_active_user
from app.schemas.document import ReportRequest
from app.models.document import Document, ExtractedField, AnomalyRecord, TableRecord
from app.core.config import get_settings
import structlog

settings = get_settings()
router = APIRouter(prefix="/reports", tags=["Reports"])
log = structlog.get_logger()


@router.post("/generate")
async def generate_report(
    request: ReportRequest,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Generate a customizable report from documents using LLM."""
    # Gather data
    query = select(Document).where(Document.user_id == user["sub"], Document.is_archived == False)
    if request.document_ids:
        query = query.where(Document.id.in_(request.document_ids))
    result = await db.execute(query)
    docs = result.scalars().all()
    
    if not docs:
        raise HTTPException(status_code=404, detail="No documents found")

    # Build context for LLM
    context_parts = []
    for doc in docs[:20]:  # limit for context
        fields_r = await db.execute(select(ExtractedField).where(ExtractedField.document_id == doc.id))
        fields = {f.field_name: f.normalized_value or f.raw_value for f in fields_r.scalars()}
        
        entry = f"Document: {doc.original_name} (Type: {doc.doc_type or 'unknown'})\n"
        entry += "Fields: " + ", ".join(f"{k}={v}" for k,v in fields.items() if v) + "\n"
        
        if request.include_anomalies:
            anoms_r = await db.execute(select(AnomalyRecord).where(AnomalyRecord.document_id == doc.id))
            anomalies = anoms_r.scalars().all()
            if anomalies:
                entry += f"Anomalies: {len(anomalies)} detected\n"
        context_parts.append(entry)

    context = "\n---\n".join(context_parts)
    report_text = await _generate_with_llm(request.prompt, context)

    if request.output_format == "json":
        return {"report": report_text, "document_count": len(docs)}
    elif request.output_format == "csv":
        return _export_csv(docs, report_text)
    elif request.output_format == "xlsx":
        return await _export_xlsx(docs, report_text, db)
    else:
        return {"report": report_text, "document_count": len(docs), "format": "text"}


async def _generate_with_llm(prompt: str, context: str) -> str:
    system = "You are DocMind-X Report Generator. Create a professional, structured business report based on the document data provided. Be precise with numbers and dates."
    user_msg = f"Document Data:\n{context}\n\nReport Request: {prompt}"
    
    if settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
            resp = await client.chat.completions.create(
                model=settings.OPENAI_MODEL,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
                temperature=0.2, max_tokens=2000,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            log.warning("openai_report_failed", error=str(e))
    
    if settings.LLM_PROVIDER == "anthropic" and settings.ANTHROPIC_API_KEY:
        try:
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
            msg = await client.messages.create(
                model=settings.ANTHROPIC_MODEL, max_tokens=2000,
                system=system, messages=[{"role": "user", "content": user_msg}],
            )
            return msg.content[0].text if msg.content else ""
        except Exception as e:
            log.warning("anthropic_report_failed", error=str(e))

    # Fallback: structured summary
    return f"Report: {prompt}\n\n{context[:3000]}"


def _export_csv(docs, report_text: str):
    import csv, io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Document ID", "Name", "Type", "Status", "Created"])
    for doc in docs:
        writer.writerow([str(doc.id), doc.original_name, doc.doc_type, doc.status, doc.created_at.isoformat()])
    csv_content = output.getvalue()
    return StreamingResponse(
        io.BytesIO(csv_content.encode()),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=docmindx_report.csv"},
    )


async def _export_xlsx(docs, report_text: str, db):
    import xlsxwriter, io
    output = io.BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    ws = workbook.add_worksheet("Documents")
    headers = ["ID", "Name", "Type", "Status", "Created At"]
    for col, h in enumerate(headers):
        ws.write(0, col, h)
    for row, doc in enumerate(docs, 1):
        ws.write(row, 0, str(doc.id))
        ws.write(row, 1, doc.original_name)
        ws.write(row, 2, doc.doc_type or "")
        ws.write(row, 3, doc.status)
        ws.write(row, 4, doc.created_at.isoformat())
    report_ws = workbook.add_worksheet("Report")
    report_ws.write(0, 0, report_text)
    workbook.close()
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=docmindx_report.xlsx"},
    )
