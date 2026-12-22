# Sadko Infrastructure

Internal infrastructure inventory and operations service. The current scaffold contains a FastAPI API, PostgreSQL service, health endpoints, and placeholder settings for Proxmox and Matrix integrations. It does not connect to either integration yet.

## Local startup

1. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell).
2. Replace `replace-me` with the same strong alphanumeric password in both `POSTGRES_PASSWORD` and the password part of `DATABASE_URL`.
3. Configure Proxmox and Matrix settings from the local integration details. Do not copy secrets into source files or commit `.env`.
4. Run `docker compose up --build`. Compose waits for PostgreSQL, applies Alembic migrations, then starts the API.
5. Open `http://localhost:8000/docs` for the API schema. The liveness endpoint is `http://localhost:8000/health/live`.

The API is bound to localhost by default. PostgreSQL is not published to the host network.

## Deploying on a VM for the pilot network

1. Install Docker Engine and the Compose plugin on the VM.
2. Copy the project files to the VM and create `.env` as described above.
3. Set `API_BIND_ADDRESS` to the VM's address on the pilot network, for example `192.168.9.X` (replace `X` with the VM's actual address). Binding to `0.0.0.0` also works, but listens on every VM interface.
4. Allow inbound TCP/8000 in the VM/network firewall only from the required client subnet(s). For the pilot, use `192.168.9.0/24` if those are the intended clients.
5. Run `docker compose up --build -d`.
6. Open `http://<IP-ВМ>:8000/docs` from an allowed client. Check `http://<IP-ВМ>:8000/health/ready` for API/database readiness.

This scaffold currently exposes only the API documentation and health endpoints. Authentication, segment-based authorization, and HTTPS are not implemented yet. Keep access limited to the pilot subnet until those controls are added; do not publish port 8000 to the Internet or unrestricted company networks.

## Project notes

- `ТЗ.md` — requirements and initial network inventory notes.
- `Архитектура.md` — proposed MVP design and data model.
- `.element` — local integration details; ignored by Git and must stay out of commits.
- `.env.example` — names and shape of runtime settings; contains placeholders only.
- `backend/app/db/models.py` and `backend/migrations/` — database schema and Alembic migrations.
