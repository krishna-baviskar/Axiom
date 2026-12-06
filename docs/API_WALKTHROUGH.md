# Analyze a synthetic tender through the API

[Run AXIOM first](../QUICKSTART.md) · [Operation and schema reference](API_REFERENCE.md) · [User guide](USER_GUIDE.md)

This walkthrough uses an AXIOM instance you control on loopback in the default local rules mode. It creates a tender and a processing job. Use a disposable workspace if you want to keep the trial out of your normal project list. On an authenticated deployment, use the authorized session, scoped permissions and CSRF handling described in the API reference.

## Create, upload and run

Run from the repository root in PowerShell:

```powershell
$api = 'http://127.0.0.1:8000'
Invoke-RestMethod "$api/ready"

$pack = Invoke-RestMethod -Method Post -Uri "$api/api/v1/tenders" `
  -ContentType 'application/json' `
  -Body '{"title":"Synthetic North Basin review","processing_profile":"balanced"}'
$tender = "$api/api/v1/tenders/$($pack.id)"

curl.exe --fail-with-body -sS -X POST "$tender/documents/batch" `
  -F 'files=@synthetic-fixtures/pump-supply.txt'
if ($LASTEXITCODE -ne 0) { throw 'Synthetic upload failed' }

$job = Invoke-RestMethod -Method Post -Uri "$tender/jobs" `
  -ContentType 'application/json' `
  -Body '{"profile":"balanced","execution_mode":"run_async","external_data_authorized":false}'
$jobUrl = "$tender/jobs/$($job.id)"
```

## Observe the result and decide what to export

```powershell
Invoke-RestMethod $jobUrl |
  Select-Object id,status,current_stage,progress_pct,error_code,error_message
```

Repeat the status request until the job reaches a terminal state. `completed_with_warnings` warrants reviewing the warnings and unresolved findings before using outputs. If the job fails or is cancelled, inspect its events at `$jobUrl/events` and review the recorded error before retrying.

After completion, retrieve the pump list and compliance summary. Check scope and quantities against the synthetic source. Download into a new temporary directory so reports stay outside the repository.

```powershell
(Invoke-RestMethod "$tender/pumps?lifecycle_class=new_equipment").items
Invoke-RestMethod "$tender/compliance/report"

$reports = Join-Path ([IO.Path]::GetTempPath()) ("axiom-synthetic-" + $pack.id)
New-Item -ItemType Directory -Path $reports | Out-Null
Invoke-WebRequest "$tender/exports/pdf?executive_summary=true&persist=false" `
  -OutFile (Join-Path $reports 'executive.pdf')
Invoke-WebRequest "$tender/exports/excel?persist=false" `
  -OutFile (Join-Path $reports 'tender.xlsx')
Invoke-WebRequest "$tender/exports/json/download?persist=false" `
  -OutFile (Join-Path $reports 'tender.json')
$reports
```

The executive query option requires the updated API. A successful download validates that the route returned an artifact. Review the source links and any provisional disclosures before using its contents. To review an amendment, upload the [synthetic amendment](../synthetic-fixtures/amendment.txt) through the tender’s Revisions workflow and compare the original and effective values in the workspace.
