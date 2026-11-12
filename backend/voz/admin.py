"""Server-only operations. No customer API can invoke these commands."""

import argparse
import getpass

from sqlalchemy import select

from .db import Base, SessionLocal, User, Workspace, engine
from .security import passwords, workspace_for


def main():
    parser = argparse.ArgumentParser(description="Administración de VOZ (ejecutar en el servidor)")
    parser.add_argument("action", choices=["init-db", "create-user", "activate", "link-mcp"])
    parser.add_argument("--email")
    parser.add_argument("--name", default="Mi negocio")
    parser.add_argument("--credit-cents", type=int, default=0)
    parser.add_argument("--subject")
    args = parser.parse_args()
    if args.action == "init-db":
        Base.metadata.create_all(engine)
        print("Base de datos inicializada.")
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
        db.commit()
    print("Operación de administración completada.")


if __name__ == "__main__":
    main()
