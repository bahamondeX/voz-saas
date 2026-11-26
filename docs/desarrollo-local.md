# Desarrollo local y verificaciones de VOZ

Requisitos: Node >=22.13 y Python >=3.12 con `uv`. Los conectores externos necesitan configuración propia; las pruebas simuladas no acreditan una integración real.

## API

Desde la raíz del proyecto:

```sh
npm ci
npm run install:ci
cd backend
uv sync --frozen
cp .env.example .env
uv run python -m voz.admin init-db
uv run python -m voz.admin create-user --email tu@negocio.com --name 'Tu negocio'
uv run uvicorn voz.main:app --host 127.0.0.1 --port 8000
```

SQLite sirve para desarrollo. PostgreSQL es la base del despliegue y de las pruebas específicas de bloqueo y persistencia del motor comercial. Conserva los secretos en archivos privados del entorno; nunca los añadas al repositorio.

## Interfaz

En otra terminal, desde la raíz:

```sh
npm run dev
```

Abre `http://localhost:3000`. El flujo de identidad local depende de las variables habilitadas. Para OB Auth y la aplicación Nitro, consulta [la guía de identidad](ob-auth.md), incluidos los orígenes de desarrollo y los puertos de la vista estática.

Si macOS alcanza el límite de archivos observados, usa la interfaz compilada:

```sh
npm run build
npm run preview
```

Esta vista necesita la misma API local. Con OB Auth, sigue también las instrucciones de Nitro de la guía de identidad.

## Verificaciones

Desde la raíz:

```sh
npm run typecheck
npm run build
npm run test:worker
```

Desde `backend/`:

```sh
uv run pytest -q
uv run ruff check voz
```

Para las pruebas de comercio con PostgreSQL, configura `TEST_COMMERCE_DATABASE_URL` con una base de laboratorio que permita crear y retirar esquemas aislados. Nunca apuntes las pruebas a la base productiva.

Las pruebas cubren sesiones, CSRF, separación de espacios, cotizaciones, saldo, deduplicación, OAuth de un solo uso, webhooks, herramientas, documentos y aprobaciones. Las respuestas simuladas de proveedores se limitan al entorno de pruebas. La aceptación real requiere cuentas, recursos y destinatarios autorizados.

## Operación

- [Despliegue](despliegue.md).
- [Arquitectura](arquitectura.md).
- [Expansión Microsoft](microsoft-expansion-plan.md).
- [Pagos y números](pagos.md).
