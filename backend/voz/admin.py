"""Server-only operations. No customer API can invoke these commands."""

import argparse
import asyncio
import getpass

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .db import (
    Base,
    CommerceJob,
    CommercePolicy,
    CommerceUsage,
    ObAuthIdentity,
    SessionLocal,
    User,
    Workspace,
    engine,
)
from .security import passwords, workspace_for


def main():
    parser = argparse.ArgumentParser(description="Administración de VOZ (ejecutar en el servidor)")
    parser.add_argument("action", choices=["init-db", "migrate-ob-auth", "create-user", "activate", "link-mcp",
        "migrate-commerce", "commerce-policy", "commerce-metrics", "commerce-resolve", "rollback-commerce",
        "preview-resolve"])
    parser.add_argument("--email")
    parser.add_argument("--name", default="Mi negocio")
    parser.add_argument("--credit-cents", type=int, default=0)
    parser.add_argument("--subject")
    parser.add_argument("--daily-limit", type=int)
    parser.add_argument("--premium-units", type=int)
    parser.add_argument("--enabled", choices=["yes", "no"])
    parser.add_argument("--confirm-delete", action="store_true")
    parser.add_argument("--job")
    parser.add_argument("--preview-session")
    parser.add_argument("--conversation")
    parser.add_argument("--resolution", choices=["charged", "released"])
    args = parser.parse_args()
    if args.action == "init-db":
        Base.metadata.create_all(engine)
        print("Base de datos inicializada.")
        return
    if args.action == "migrate-ob-auth":
        ObAuthIdentity.__table__.create(engine, checkfirst=True)
        print("Tabla de identidades OB Auth lista.")
        return
    if args.action in {"migrate-commerce", "rollback-commerce"}:
        from .commerce_migration import migrate, rollback
        if args.action == "migrate-commerce":
            migrate()
        elif args.confirm_delete:
            rollback()
        else:
            parser.error("El rollback elimina datos de la expansión. Usa --confirm-delete tras respaldarlos.")
        return
    if not args.email:
        parser.error("--email requerido")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()))
        if args.action == "create-user":
            if user:
                parser.error("Ya existe el usuario")
            password = getpass.getpass("Contraseña (no se muestra): ")
            confirmation = getpass.getpass("Confirmar contraseña: ")
            if len(password) < 12 or password != confirmation:
                parser.error("Contraseñas distintas o menores a 12 caracteres")
            user = User(email=args.email.lower(), name=args.name, password_hash=passwords.hash(password))
            db.add(user)
            db.flush()
            db.add(Workspace(owner_id=user.id))
        elif args.action == "activate":
            if not user or args.credit_cents < 0:
                parser.error("Usuario o saldo no válido")
            w = workspace_for(db, user)
            w.purchase_enabled = True
            w.balance_cents += args.credit_cents
        elif args.action == "link-mcp":
            if not user or not args.subject:
                parser.error("Usuario y subject requeridos")
            user.mcp_subject = args.subject
        elif args.action == "preview-resolve":
            if not user or not args.preview_session or not args.conversation:
                parser.error("Indica un usuario, --preview-session y --conversation.")
            from .preview import resolve_unknown_preview
            try:
                asyncio.run(resolve_unknown_preview(db, workspace_for(db, user).id,
                                                    args.preview_session, args.conversation))
            except (HTTPException, IntegrityError, ValueError):
                parser.error("No se pudo verificar una conversación terminal de ese agente y sesión.")
            print("Prueba web conciliada con ElevenLabs.")
            return
        elif args.action in {"commerce-policy", "commerce-metrics", "commerce-resolve"}:
            if not user:
                parser.error("Usuario requerido")
            from .commerce_queue import ACTIVE, locked_workspace, status
            w = locked_workspace(db, workspace_for(db, user).id)
            if args.action == "commerce-metrics":
                rows = db.execute(select(
                    CommerceJob.kind, CommerceJob.status, func.count(),
                    func.avg(CommerceJob.finished - CommerceJob.created),
                ).where(CommerceJob.workspace_id == w.id).group_by(CommerceJob.kind, CommerceJob.status))
                for kind, state, count, seconds in rows:
                    print(kind, state, count, round(seconds) if seconds is not None else "-")
                return
            if args.action == "commerce-resolve":
                if not args.job or not args.resolution:
                    parser.error("Indica --job y --resolution tras revisar el efecto con el proveedor.")
                job = db.scalar(select(CommerceJob).where(
                    CommerceJob.workspace_id == w.id, CommerceJob.id == args.job,
                ).with_for_update())
                if not job or job.status != "uncertain":
                    parser.error("La ejecución del espacio debe estar en estado incierto.")
                usage = db.get(CommerceUsage, job.id)
                if usage and usage.status == "reserved" and args.resolution == "charged":
                    usage.status = "charged"
                job.effect = None
                status(db, job, "reviewed", "revision_operador_" + args.resolution)
                db.commit()
                print("Ejecución conciliada por el operador.")
                return
            policy = db.get(CommercePolicy, w.id)
            if not policy:
                policy = CommercePolicy(workspace_id=w.id)
                db.add(policy)
            if args.daily_limit is not None:
                if not 0 <= args.daily_limit <= 1000:
                    parser.error("Límite diario fuera de rango")
                policy.daily_limit = args.daily_limit
            if args.premium_units is not None:
                if args.premium_units < 0:
                    parser.error("Tarifa inválida")
                policy.premium_units = args.premium_units
            if args.enabled:
                policy.enabled = args.enabled == "yes"
                if not policy.enabled:
                    for job in db.scalars(select(CommerceJob).where(
                        CommerceJob.workspace_id == w.id, CommerceJob.status.in_(ACTIVE),
                        CommerceJob.status != "running",
                    ).with_for_update()):
                        status(db, job, "uncertain" if job.effect else "cancelled", "conector_desactivado")
        db.commit()
    print("Operación de administración completada.")


if __name__ == "__main__":
    main()
