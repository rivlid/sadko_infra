# Sadko Infrastructure

Internal infrastructure inventory and operations service. The current scaffold contains a FastAPI API, PostgreSQL service, health endpoints, and placeholder settings for Proxmox and Matrix integrations. It does not connect to either integration yet.

## Local startup

1. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell).
2. Replace `replace-me` with the same strong alphanumeric database password in `POSTGRES_PASSWORD` and the password part of `DATABASE_URL`.
3. Generate a random secret (`openssl rand -hex 32`) and replace the `SESSION_SECRET` placeholder.
4. Configure Proxmox and Matrix settings from the local integration details. Do not copy secrets into source files or commit `.env`.
5. Run `docker compose up --build -d`. Compose waits for PostgreSQL, applies Alembic migrations, then starts the API.
6. Create the first administrator interactively: `docker compose exec api python -m backend.app.cli create-admin`.
7. Open `http://localhost:8000/` for the catalog. API docs are at `/docs`; liveness is at `/health/live`.

The API is bound to localhost by default. PostgreSQL is not published to the host network.

## Deploying on a VM for the pilot network

1. Install Docker Engine and the Compose plugin on the VM.
2. Copy the project files to the VM and create `.env` as described above.
3. Generate a session secret with `openssl rand -hex 32` and put it in `SESSION_SECRET`.
4. Set `API_BIND_ADDRESS` to the VM's address on the pilot network, for example `192.168.9.X` (replace `X` with the VM's actual address). Binding to `0.0.0.0` also works, but listens on every VM interface.
5. Keep `COOKIE_SECURE=false` only while using HTTP on the isolated pilot network. Set it to `true` when the service is behind HTTPS.
6. Allow inbound TCP/8000 in the VM/network firewall only from the required client subnet(s). For the pilot, use `192.168.9.0/24` if those are the intended clients.
7. Run `docker compose up --build -d`.
8. Create the first administrator interactively: `docker compose exec api python -m backend.app.cli create-admin`.
9. Open `http://<IP-ВМ>:8000/` for the overview. Separate sections are `/catalog.html`, `/networks.html`, `/sites.html`, and `/users.html`. API docs are at `/docs`; readiness is at `/health/ready`.

The catalog and admin actions require a local account. Only the pilot subnet should be allowed while using HTTP; use HTTPS before broadening access.

After signing in as an administrator, create the pilot network segment first, then add infrastructure objects and user accounts. Non-admin accounts must be assigned either a site or a network-segment scope; administrators have global scope. The first UI version provides account creation and scope assignment, but does not yet support editing or disabling an existing account.

## Proxmox read-only inventory

Set `PVE_URL`, `PVE_TOKEN_ID`, and `PVE_TOKEN_SECRET` in `.env`. Use a dedicated API identity/token with only read permissions (for example the built-in `PVEAuditor` role), and replace any token that was previously shared in chat. The Proxmox admin guide describes API token privilege separation and read-only `PVEAuditor` assignment for monitoring tokens.

Sign in as an administrator, open `/integrations.html`, and click **Синхронизировать инвентарь**. The integration reads cluster resources for nodes and guests and upserts them into the catalog using stable Proxmox identifiers. It does not start, stop, reboot, or otherwise change Proxmox resources. Guest network membership is not inferred by this inventory call; assign the appropriate segment to imported guests on `/catalog.html` so segment-scoped users can see them.

## Project notes

- `spec.md` — requirements and initial network inventory notes.
- `architecture.md` — proposed MVP design and data model.
- `.element` — local integration details; ignored by Git and must stay out of commits.
- `.env.example` — names and shape of runtime settings; contains placeholders only.
- `backend/app/db/models.py` and `backend/migrations/` — database schema and Alembic migrations.
