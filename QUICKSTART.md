# Run AXIOM

[README](README.md) · [Installation details](docs/INSTALLATION.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)

## Windows PowerShell

From the root of the authorized checkout, install Python 3.12 or later and a supported Node.js LTS with npm. The repository's backend container uses Python 3.13. The observed native verification used Python 3.14.2. If both services are already running, open the [dashboard](http://127.0.0.1:3000/dashboard).

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python -m venv apps/api/.venv
& apps/api/.venv/Scripts/python.exe -m pip install -e "apps/api[dev,intelligence]"
npm.cmd --prefix apps/web ci
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1
```

The last command is the repeat launch after setup. It applies migrations, starts FastAPI on port 8000 and Next.js on port 3000, and runs in the foreground. Keep that terminal open. Before starting another copy, check whether the ports are already serving AXIOM.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/ready
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3000/dashboard).StatusCode
```

The ready response should report database and storage readiness. For OCR package availability, use the detailed readiness information and inspect an actual OCR run. Basic readiness can coexist with degraded OCR.

### Start each service separately

From the repository root, run the following in the API terminal.

```powershell
& apps/api/.venv/Scripts/python.exe scripts/axiom.py migrate
Set-Location apps/api
& .venv/Scripts/python.exe -m uvicorn axiom.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal at the root:

```powershell
npm.cmd --prefix apps/web run dev
```

## Run your first analysis

1. Open the dashboard and choose **Upload First Tender Pack** or create a tender from the workspace.
2. Upload a document you are authorized to process. For a standalone synthetic example, use the fixture described in [synthetic-fixtures](synthetic-fixtures/README.md).
3. Review the parsed upload list, select **Balanced**, and start analysis with the default local rules configuration.
4. Inspect the pump list, compliance results and source evidence. Check any warnings on the processing page. The Export Center offers PDF, Excel and JSON.

## Docker Compose

From the repository root with Docker and Compose v2 installed:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build
```

The default image installs the `vision` extra. Use the native `intelligence` extra when you need tested RapidOCR behavior. Docker commands here follow the repository configuration. Docker execution was unavailable on the documentation workstation. See [Deployment](docs/DEPLOYMENT.md) for logs, persistent storage, and hosted configuration.
