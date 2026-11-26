import asyncio
import sys
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DB

from .db import KnowledgeDocument, get_db
from .security import current_user, throttle, workspace_for

router = APIRouter(prefix="/api/v1")


def document_list(db, workspace_id):
    return list(db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.workspace_id == workspace_id).order_by(KnowledgeDocument.created, KnowledgeDocument.id)))


@router.get("/documents")
def documents(user=Depends(current_user), db: DB = Depends(get_db)):
    w = workspace_for(db, user)
    return {"documents": [{"id": d.id, "name": d.name, "characters": len(d.markdown), "created": d.created, "status": "ready"} for d in document_list(db, w.id)]}


@router.post("/documents")
async def upload_document(file: Annotated[UploadFile, File()], user=Depends(current_user), db: DB = Depends(get_db)):
    return await save_document(file, user, db)


@router.put("/documents/{doc_id}")
async def replace_document(doc_id: str, file: Annotated[UploadFile, File()], user=Depends(current_user), db: DB = Depends(get_db)):
    own_document(doc_id, db, user)
    return await save_document(file, user, db, doc_id)


async def save_document(file, user, db, doc_id=None):
    w = workspace_for(db, user)
    throttle(db, "documents:" + w.id, limit=10, seconds=300)
    name = Path((file.filename or "documento.txt").replace("\\", "/")).name[:150]
    if Path(name).suffix.lower() not in (".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx"):
        raise HTTPException(400, "Usa PDF con texto, DOCX, TXT, Markdown, CSV o XLSX.")
    raw = await file.read(5_000_001)
    await file.close()
    if not raw or len(raw) > 5_000_000:
        raise HTTPException(413, "El archivo debe tener entre 1 byte y 5 MB.")
    process = await asyncio.create_subprocess_exec(sys.executable, "-m", "voz.document_convert", name, cwd=str(Path(__file__).resolve().parent.parent), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        output, _ = await asyncio.wait_for(process.communicate(raw), timeout=15)
    except (TimeoutError, asyncio.CancelledError) as exc:
        if process.returncode is None:
            process.kill()
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise HTTPException(422, "No se pudo procesar el archivo a tiempo. Divide el documento.")
    if process.returncode or len(output) > 260_000:
        raise HTTPException(422, "No se pudo extraer el texto. Usa un PDF sin contraseña y con texto seleccionable, DOCX o texto UTF-8; máximo 100 páginas y 60.000 caracteres.")
    text = output.decode("utf-8")
    # Serialize quota enforcement with other uploads for this tenant.
    from .db import Workspace
    db.scalar(select(Workspace).where(Workspace.id == w.id).with_for_update())
    existing = document_list(db, w.id)
    prior = next((d for d in existing if d.id == doc_id), None)
    if doc_id and not prior:
        raise HTTPException(404, "Documento no encontrado.")
    others = [d for d in existing if d.id != doc_id]
    if len(others) >= 10 or sum(len(d.markdown) for d in others) + len(text) > 180000:
        raise HTTPException(409, "Límite de 10 documentos o 180.000 caracteres. Elimina un documento antes de continuar.")
    d = prior or KnowledgeDocument(workspace_id=w.id)
    d.name, d.markdown = Path(name).stem + ".md", text
    db.add(d)
    db.commit()
    return {"id": d.id, "name": d.name, "characters": len(text), "markdown": text}


def own_document(doc_id, db, user):
    w = workspace_for(db, user)
    d = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id, KnowledgeDocument.workspace_id == w.id))
    if not d:
        raise HTTPException(404, "Documento no encontrado.")
    return d


@router.get("/documents/{doc_id}/markdown")
def download_document(doc_id: str, user=Depends(current_user), db: DB = Depends(get_db)):
    from urllib.parse import quote
    d = own_document(doc_id, db, user)
    return Response(d.markdown, media_type="text/markdown", headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(d.name, safe="")})


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str, user=Depends(current_user), db: DB = Depends(get_db)):
    d = own_document(doc_id, db, user)
    db.delete(d)
    db.commit()
    return {"ok": True, "message": "Documento eliminado del espacio. Publica los conocimientos para actualizar el agente."}
