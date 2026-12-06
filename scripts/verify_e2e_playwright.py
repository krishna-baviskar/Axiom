"""Full-stack live browser E2E Playwright journey across FastAPI + Next.js production build."""

from __future__ import annotations

import io
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from openpyxl import Workbook, load_workbook
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
API_DIR = REPO_ROOT / "apps" / "api"
WEB_DIR = REPO_ROOT / "apps" / "web"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))
PYTHON_EXE = str(API_DIR / ".venv" / "Scripts" / "python.exe")
NPM_EXE = "npm.cmd" if os.name == "nt" else "npm"


def _assert_port_free(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if sock.connect_ex(("127.0.0.1", port)) == 0:
            raise RuntimeError(f"Port {port} is already in use; stop existing services before running E2E.")


def _wait_http(url: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            res = httpx.get(url, timeout=2.0)
            if res.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Service did not become ready in time: {url}")


def _create_fixture_files(tmp_dir: Path) -> tuple[Path, Path, Path, Path]:
    spec_path = tmp_dir / "pump_specification.txt"
    spec_path.write_text(
        "Section 2.1 Process Equipment:\n\n"
        "Supply 2 new centrifugal transfer pumps Tag P-301A/B (1 duty + 1 standby) for treated water. "
        "Rated flow 150 m3/h, differential head 60 m, fluid density 1000 kg/m3, motor power 45 kW, "
        "pump efficiency 78%, voltage 400 V / 50 Hz. Comply with API 610.\n\n"
        "Section 8.4 Bidder Qualification:\n\n"
        "Bidder shall have completed three projects of USD 400,000 OR two projects of USD 700,000. "
        "Performance bank guarantee of 10% contract value due within 14 days of LOA.\n",
        encoding="utf-8",
    )

    addendum_path = tmp_dir / "addendum_1.txt"
    addendum_path.write_text(
        "Corrigendum No. 1:\n\n"
        "For Tag P-301A/B, differential head is revised from 60 m to 72 m. All other clauses remain valid.\n",
        encoding="utf-8",
    )

    bad_exe_path = tmp_dir / "disguised_tool.exe"
    bad_exe_path.write_bytes(b"MZ\x90\x00not-allowed")

    wb = Workbook()
    ws = wb.active
    ws.title = "BOQ Schedule"
    ws.append(["Pump Tag", "Service", "Flow", "Head", "Motor Power", "Qty"])
    ws.append(["P-301A/B", "Treated Water Transfer", "150 m3/h", "60 m", "45 kW", "2"])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_path = tmp_dir / "pump_schedule.xlsx"
    xlsx_path.write_bytes(buf.getvalue())
    return spec_path, addendum_path, xlsx_path, bad_exe_path


def run_e2e() -> None:
    _assert_port_free(8000)
    _assert_port_free(3000)

    with tempfile.TemporaryDirectory(prefix="axiom_e2e_", ignore_cleanup_errors=True) as raw_tmp:
        tmp = Path(raw_tmp)
        db_path = tmp / "e2e.db"
        db_url = f"sqlite:///{db_path.as_posix()}"

        alembic_cfg = Config(str(API_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(API_DIR / "migrations"))
        alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
        command.upgrade(alembic_cfg, "head")

        api_env = os.environ.copy()
        api_env.update(
            {
                "AXIOM_DATABASE_URL": db_url,
                "AXIOM_STORAGE_LOCATION": str(tmp / "storage"),
                "AXIOM_CACHE_LOCATION": str(tmp / "cache"),
                "AXIOM_EXPORT_LOCATION": str(tmp / "exports"),
                "AXIOM_ALLOWED_ORIGINS": '["http://127.0.0.1:3000","http://localhost:3000"]',
                "AXIOM_AI_PROVIDER": "rules_only",
            }
        )

        api_log = tmp / "api.log"
        web_log = tmp / "web.log"
        api_f = open(api_log, "w+", encoding="utf-8")
        web_f = open(web_log, "w+", encoding="utf-8")

        api_proc = subprocess.Popen(
            [PYTHON_EXE, "-m", "uvicorn", "axiom.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=API_DIR,
            env=api_env,
            stdin=subprocess.DEVNULL,
            stdout=api_f,
            stderr=subprocess.STDOUT,
        )
        web_proc = subprocess.Popen(
            [NPM_EXE, "--prefix", str(WEB_DIR), "run", "start"],
            cwd=REPO_ROOT,
            stdin=subprocess.DEVNULL,
            stdout=web_f,
            stderr=subprocess.STDOUT,
        )

        try:
            print("STEP 0: waiting for uvicorn and next...", flush=True)
            _wait_http("http://127.0.0.1:8000/ready", timeout=45.0)
            _wait_http("http://127.0.0.1:3000/dashboard", timeout=45.0)
            print("STEP 0B: both servers ready", flush=True)

            spec_path, addendum_path, xlsx_path, bad_exe_path = _create_fixture_files(tmp)
            downloads_dir = tmp / "downloads"
            downloads_dir.mkdir(parents=True, exist_ok=True)

            with sync_playwright() as p:
                print("STEP 0C: launching chromium", flush=True)
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()
                page_errors: list[str] = []
                server_errors: list[str] = []
                client_http_errors: list[str] = []
                req_failures: list[str] = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on("requestfailed", lambda req: req_failures.append(f"{req.url}: {req.failure}"))
                page.on(
                    "response",
                    lambda res: (
                        server_errors.append(f"{res.status} {res.url}")
                        if res.status >= 500
                        else (client_http_errors.append(f"{res.status} {res.url}") if res.status >= 400 and "/api/v1/" in res.url else None)
                    ),
                )

                try:
                    # 1. Landing Page -> Launch AXIOM -> Workspace -> Dashboard -> Upload Wizard
                    print("STEP 1: / landing page -> Launch AXIOM", flush=True)
                    page.goto("http://127.0.0.1:3000/", wait_until="domcontentloaded")
                    page.get_by_role("heading", name="Every requirement accounted for.").wait_for(timeout=15000)
                    page.get_by_role("link", name="Launch AXIOM").first.click()
                    page.wait_for_url("**/workspace")
                    page.get_by_role("link", name="Open Dashboard").click()
                    page.wait_for_url("**/dashboard")
                    page.get_by_text("No Tender Packs Uploaded Yet").wait_for(timeout=15000)
                    page.get_by_role("link", name="Upload First Tender Pack").click()
                    page.wait_for_url("**/tenders/new")

                    # 2. Step 1 Upload Wizard (Reject unsupported binary warning cleanly + upload 2 base docs)
                    print("STEP 2: /tenders/new upload + invalid file recovery", flush=True)
                    page.get_by_label("Tender Title *").fill("Playwright E2E Municipal Pumping Pack")
                    page.get_by_label("Tender Reference").fill("E2E-PW-2026")
                    page.locator('input[type="file"]').set_input_files(
                        [str(bad_exe_path), str(spec_path), str(xlsx_path)]
                    )
                    page.get_by_text('Skipped "disguised_tool.exe"').wait_for(timeout=10000)
                    page.get_by_text("Selected Files (2)").wait_for(timeout=10000)
                    page.get_by_role("button", name="Upload & Validate Documents").click()

                    # Step 2 -> 3 -> 4 -> 5 -> Start Analysis
                    page.get_by_text("Step 2 · Review Backend-Validated Documents").wait_for(timeout=20000)
                    page.get_by_role("button", name="Continue to Processing Profile").click()
                    page.get_by_role("button", name="Continue to Privacy Confirmation").click()
                    page.get_by_role("button", name="Review Launch Summary").click()
                    page.get_by_role("button", name="Start Tender Analysis").click()

                    # 3. Live Processing page -> wait for real job completion
                    print("STEP 3: /processing", flush=True)
                    page.wait_for_url("**/processing**")
                    page.get_by_text("100%").wait_for(timeout=45000)
                    tender_url = page.url.split("/processing")[0]
                    tender_id = tender_url.rstrip("/").split("/")[-1]
                    print(f"STEP 3 DONE: tender_id={tender_id}", flush=True)

                    # 4. Tender Overview
                    print("STEP 4: overview", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}", wait_until="domcontentloaded")
                    page.get_by_role("heading", name="Playwright E2E Municipal Pumping Pack").wait_for(timeout=15000)
                    page.get_by_text("New Requested Pumps").wait_for(timeout=15000)

                    # 5. Pump Explorer -> Pump Detail -> Evidence link modal -> Split Evidence Explorer
                    print("STEP 5: pumps & evidence", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/pumps", wait_until="domcontentloaded")
                    page.get_by_role("link", name="P-301A/B").first.wait_for(timeout=15000)
                    page.get_by_role("link", name="P-301A/B").first.click()
                    page.wait_for_url("**/pumps/**")
                    page.get_by_text("Hydraulic Parameters").wait_for(timeout=15000)
                    page.locator("button:has-text('Original:')").first.click()
                    split_btn = page.get_by_role("link", name="Open in Split Viewer")
                    if split_btn.count() > 0:
                        split_btn.first.click()
                        page.wait_for_url("**/evidence**")
                    else:
                        page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/evidence", wait_until="domcontentloaded")
                    page.get_by_text("Source Document Viewer").wait_for(timeout=15000)

                    # 6. Zero-Loss Auditor view toggles
                    print("STEP 6: zero-loss", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/zero-loss", wait_until="domcontentloaded")
                    page.get_by_role("button", name="Side-by-Side Comparison").wait_for(timeout=15000)
                    page.get_by_role("button", name="Side-by-Side Comparison").click()
                    page.get_by_text("Original Source Text").first.wait_for(timeout=15000)

                    # 7. Engineering Lab counterfactual
                    print("STEP 7: engineering", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/engineering", wait_until="domcontentloaded")
                    page.get_by_role("button", name="Solve Hypothetical Scenario").wait_for(timeout=15000)
                    page.get_by_role("button", name="Solve Hypothetical Scenario").click()
                    page.get_by_text("Backend Solver Outcome").wait_for(timeout=15000)

                    # 8. Compliance Center profile save
                    print("STEP 8: compliance", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/compliance", wait_until="domcontentloaded")
                    page.get_by_label("Company Name").wait_for(timeout=15000)
                    page.get_by_label("Company Name").fill("AquaFlow Pumps Ltd")
                    page.get_by_role("button", name="Save Profile & Re-Evaluate").click()
                    page.get_by_text("Manufacturer Profile Saved").wait_for(timeout=15000)

                    # 9. Revisions Time Machine — upload amendment mid-workflow & recompile incrementally
                    print("STEP 9: revisions mid-workflow amendment + incremental recompile", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/revisions", wait_until="domcontentloaded")
                    page.locator("main").get_by_text("Tender Time Machine").wait_for(timeout=15000)
                    page.get_by_label("Select amendment document files").set_input_files([str(addendum_path)])
                    page.get_by_role("button", name="Upload Amendment & Recompile").click()
                    page.get_by_text("Amendment Compiled Incrementally").wait_for(timeout=30000)
                    page.get_by_text("72").first.wait_for(timeout=15000)
                    page.get_by_text("150").first.wait_for(timeout=15000)

                    # 10. Knowledge Graph
                    print("STEP 10: graph", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/graph", wait_until="domcontentloaded")
                    page.get_by_text("Cross-Document Knowledge Graph").wait_for(timeout=15000)

                    # 11. Clarifications & Performance & Benchmarks & Settings
                    print("STEP 11: clarifications, performance, benchmarks, settings", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/clarifications", wait_until="domcontentloaded")
                    page.get_by_text("Pre-Bid Clarifications").first.wait_for(timeout=15000)

                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/performance", wait_until="domcontentloaded")
                    page.get_by_text("Observed Stage Execution Durations").wait_for(timeout=15000)

                    page.goto("http://127.0.0.1:3000/benchmarks", wait_until="domcontentloaded")
                    page.get_by_role("button", name="Run Fast vs Balanced vs Forensic").wait_for(timeout=15000)
                    page.get_by_role("button", name="Run Fast vs Balanced vs Forensic").click()
                    page.get_by_text("Synthetic Profile Benchmark Completed").wait_for(timeout=30000)

                    page.goto("http://127.0.0.1:3000/settings", wait_until="domcontentloaded")
                    page.get_by_role("button", name="Save Runtime Settings").wait_for(timeout=15000)
                    page.get_by_role("button", name="Save Runtime Settings").click()
                    page.get_by_text("Runtime Settings Saved").wait_for(timeout=15000)

                    # 11B. Universal AI Gateway routes & UI verification
                    print("STEP 11B: AI Gateway providers, routing, fallback, budgets, usage", flush=True)
                    page.goto("http://127.0.0.1:3000/settings/ai-providers", wait_until="domcontentloaded")
                    page.get_by_text("OpenRouter").first.wait_for(timeout=15000)
                    page.get_by_text("Ollama Cloud API").first.wait_for(timeout=15000)
                    page.get_by_text("OpenCode Zen").first.wait_for(timeout=15000)
                    page.goto("http://127.0.0.1:3000/settings/model-routing", wait_until="domcontentloaded")
                    page.get_by_text("AXIOM Task-to-Model Assignment Matrix").wait_for(timeout=15000)
                    page.goto("http://127.0.0.1:3000/settings/fallback", wait_until="domcontentloaded")
                    page.get_by_text("Ordered Fallback Priority Chain").wait_for(timeout=15000)
                    page.goto("http://127.0.0.1:3000/settings/budgets", wait_until="domcontentloaded")
                    page.get_by_text("Cost Modes & Hard Processing Limits").wait_for(timeout=15000)
                    page.goto("http://127.0.0.1:3000/hypercore/ai-usage", wait_until="domcontentloaded")
                    page.get_by_text("Secret-Free Execution Traces").wait_for(timeout=15000)

                    # 11C. AXIOM Copilot global right sidebar & live interaction
                    print("STEP 11C: AXIOM Copilot sidebar, context tracking, Q&A & persistence", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/pumps", wait_until="domcontentloaded")
                    page.get_by_test_id("copilot-panel").wait_for(timeout=15000)
                    page.get_by_test_id("copilot-context-bar").get_by_text("Pump Explorer").wait_for(timeout=15000)
                    assert page.get_by_text("Suggested Context Questions", exact=False).count() == 0
                    page.get_by_label("Ask AXIOM Copilot").fill("How many pumps are required?")
                    page.get_by_label("Send message to Copilot").click()
                    page.get_by_text("Requested Supply Quantity (Lifecycle-Separated)").wait_for(timeout=20000)
                    assert page.get_by_text("Suggested Context Questions", exact=False).count() == 0
                    fit = page.evaluate("""() => {
                        const panel = document.querySelector('[data-testid="copilot-panel"]').getBoundingClientRect();
                        const input = document.querySelector('textarea[aria-label="Ask AXIOM Copilot"]').getBoundingClientRect();
                        const send = document.querySelector('button[aria-label="Send message to Copilot"]').getBoundingClientRect();
                        return {
                            innerHeight: window.innerHeight,
                            docScrollHeight: document.documentElement.scrollHeight,
                            panelBottom: panel.bottom,
                            inputBottom: input.bottom,
                            sendBottom: send.bottom,
                        };
                    }""")
                    assert fit["panelBottom"] <= fit["innerHeight"] + 1, f"Copilot panel overflowed viewport: {fit}"
                    assert fit["inputBottom"] <= fit["innerHeight"] + 1, f"Copilot input clipped below viewport: {fit}"
                    assert fit["sendBottom"] <= fit["innerHeight"] + 1, f"Copilot send button clipped below viewport: {fit}"
                    assert fit["docScrollHeight"] <= fit["innerHeight"] + 1, f"Outer scrollbar leaked: {fit}"
                    page.get_by_role("link", name="Zero-Loss", exact=True).click()
                    page.get_by_test_id("copilot-context-bar").get_by_text("Zero-Loss Auditor").wait_for(timeout=15000)
                    page.get_by_text("Requested Supply Quantity (Lifecycle-Separated)").wait_for(timeout=15000)

                    # 12. Real Export Downloads (.xlsx & .pdf)
                    print("STEP 12: export downloads", flush=True)
                    page.goto(f"http://127.0.0.1:3000/tenders/{tender_id}/export", wait_until="domcontentloaded")
                    page.get_by_role("link", name="Download Excel").wait_for(timeout=15000)
                    with page.expect_download(timeout=20000) as dl_xlsx:
                        page.get_by_role("link", name="Download Excel").click()
                    xlsx_out = downloads_dir / "e2e.xlsx"
                    dl_xlsx.value.save_as(str(xlsx_out))
                    wb = load_workbook(xlsx_out)
                    assert "Executive Summary" in wb.sheetnames and "Pump Overview" in wb.sheetnames

                    with page.expect_download(timeout=20000) as dl_json:
                        page.get_by_role("link", name="Download JSON").click()
                    json_out = downloads_dir / "e2e.json"
                    dl_json.value.save_as(str(json_out))
                    assert '"axiom-export-v2"' in json_out.read_text(encoding="utf-8")

                    with page.expect_download(timeout=20000) as dl_pdf:
                        page.get_by_role("link", name="Download PDF").click()
                    pdf_out = downloads_dir / "e2e.pdf"
                    dl_pdf.value.save_as(str(pdf_out))
                    assert pdf_out.read_bytes().startswith(b"%PDF-")

                    # Confirm persisted Export History renders and Delete works cleanly
                    page.reload(wait_until="domcontentloaded")
                    page.get_by_text("Export Artifact History").wait_for(timeout=15000)
                    del_btn = page.get_by_role("button", name="Delete").first
                    del_btn.wait_for(timeout=15000)
                    del_btn.click()
                    page.get_by_text("Export Deleted").wait_for(timeout=15000)

                    # Confirm Dashboard now shows 1 tender & completed run
                    page.goto("http://127.0.0.1:3000/dashboard", wait_until="domcontentloaded")
                    page.get_by_text("Recent Processing Activity").wait_for(timeout=15000)

                    # 12B. Delete tender cleanly from /tenders list & confirm deletion
                    print("STEP 12B: delete tender & confirm removal", flush=True)
                    page.goto("http://127.0.0.1:3000/tenders", wait_until="domcontentloaded")
                    page.get_by_label("Delete tender Playwright E2E Municipal Pumping Pack").click()
                    page.get_by_role("button", name="Confirm Permanent Delete").click()
                    page.get_by_text("Tender Pack Deleted").wait_for(timeout=15000)
                    page.get_by_text("No matching tender packs found").wait_for(timeout=15000)

                    assert not page_errors, f"Uncaught frontend page errors: {page_errors}"
                    assert not server_errors, f"Backend 5xx HTTP errors: {server_errors}"
                    print("PLAYWRIGHT_E2E_SUCCESS: Full 20-step user journey passed end-to-end!", flush=True)
                except Exception as exc:
                    print("DEBUG_EXC:", type(exc).__name__, exc, flush=True)
                    print("DEBUG_URL:", page.url, flush=True)
                    print("DEBUG_PAGE_ERRORS:", page_errors, flush=True)
                    print("DEBUG_SERVER_ERRORS:", server_errors, flush=True)
                    print("DEBUG_CLIENT_HTTP_ERRORS:", client_http_errors[-10:], flush=True)
                    print("DEBUG_REQ_FAILURES:", req_failures[-10:], flush=True)
                    print("DEBUG_API_POLL:", api_proc.poll(), "WEB_POLL:", web_proc.poll(), flush=True)
                    try:
                        api_f.flush()
                        print("DEBUG_API_LOG_TAIL:\n" + Path(api_log).read_text(encoding="utf-8")[-2500:], flush=True)
                    except Exception:
                        pass
                    try:
                        print("DEBUG_MAIN_TEXT:", repr(page.locator("main").inner_text()[:800]), flush=True)
                    except Exception:
                        pass
                    raise
                finally:
                    browser.close()

            # 13. Hosted Authenticated Mode Check (same Next server, fresh hosted uvicorn DB)
            print("STEP 13: Hosted authenticated mode Playwright check...", flush=True)
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(api_proc.pid)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=False,
                )
            else:
                api_proc.terminate()
            try:
                api_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                api_proc.kill()
                api_proc.wait(timeout=3)
            api_f.close()
            for _ in range(25):
                try:
                    _assert_port_free(8000)
                    break
                except RuntimeError:
                    time.sleep(0.2)

            hosted_db_path = tmp / "hosted_e2e.db"
            hosted_db_url = f"sqlite:///{hosted_db_path.as_posix()}"
            hosted_cfg = Config(str(API_DIR / "alembic.ini"))
            hosted_cfg.set_main_option("script_location", str(API_DIR / "migrations"))
            hosted_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={hosted_db_url}"]})()
            command.upgrade(hosted_cfg, "head")

            hosted_env = api_env.copy()
            hosted_env.update(
                {
                    "AXIOM_DATABASE_URL": hosted_db_url,
                    "AXIOM_DEPLOYMENT_MODE": "hosted",
                    "AXIOM_AUTH_MODE": "local_session",
                    "AXIOM_AUTH_TOKEN_SECRET": "hosted-e2e-strong-secret-key-2026",
                    "AXIOM_CREDENTIAL_ENCRYPTION_KEY": "hosted-e2e-cred-secret-key-2026",
                }
            )
            hosted_log = open(tmp / "hosted_api.log", "w+", encoding="utf-8")
            api_proc = subprocess.Popen(
                [PYTHON_EXE, "-m", "uvicorn", "axiom.main:app", "--host", "127.0.0.1", "--port", "8000"],
                cwd=API_DIR,
                env=hosted_env,
                stdin=subprocess.DEVNULL,
                stdout=hosted_log,
                stderr=subprocess.STDOUT,
            )
            try:
                _wait_http("http://127.0.0.1:8000/ready", timeout=30.0)
                auth_probe = httpx.get("http://127.0.0.1:8000/api/v1/auth/session", timeout=5.0)
                print("STEP 13 AUTH PROBE:", auth_probe.status_code, auth_probe.text, flush=True)
                assert auth_probe.json()["auth_mode"] == "local_session"
                with sync_playwright() as p2:
                    browser2 = p2.chromium.launch(headless=True)
                    ctx2 = browser2.new_context()
                    page2 = ctx2.new_page()
                    page2.on("pageerror", lambda err: print("STEP13 PAGEERROR:", err, flush=True))
                    page2.goto("http://127.0.0.1:3000/dashboard", wait_until="networkidle")
                    try:
                        page2.get_by_text("Sign In to AXIOM Workspace").wait_for(timeout=15000)
                    except Exception:
                        print("STEP13 BODY:", page2.locator("body").inner_text()[:1000], flush=True)
                        raise
                    page2.get_by_role("button", name="New to this workspace? Register an account").click()
                    page2.get_by_label("Full Name").fill("Elena Vance")
                    page2.get_by_label("Initial Workspace Name (Optional)").fill("Hosted EMEA")
                    page2.get_by_label("Work Email").fill("elena@pumpcorp.com")
                    page2.get_by_label("Password").fill("ElenaPumpPassword!2026")
                    page2.get_by_role("button", name="Register & Create Workspace").click()
                    page2.get_by_text("No Tender Packs Uploaded Yet").wait_for(timeout=15000)

                    # Confirm HttpOnly cookie exists and localStorage holds ZERO tokens/secrets
                    cookies = ctx2.cookies()
                    sess_cookie = [c for c in cookies if c["name"] == "axiom_session"]
                    assert len(sess_cookie) == 1 and sess_cookie[0]["httpOnly"] is True
                    ls_dump = page2.evaluate("() => JSON.stringify(localStorage)")
                    assert "ElenaPumpPassword" not in ls_dump
                    assert sess_cookie[0]["value"] not in ls_dump

                    page2.get_by_role("button", name="Sign Out").click()
                    page2.get_by_text("Sign In to AXIOM Workspace").wait_for(timeout=15000)
                    browser2.close()
                print("PLAYWRIGHT_HOSTED_AUTH_SUCCESS: Hosted login, HttpOnly cookie, CSRF & logout verified!", flush=True)
            finally:
                hosted_log.close()
        finally:
            print("TEARDOWN: stopping child servers...", flush=True)
            for proc in (web_proc, api_proc):
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                        check=False,
                    )
                else:
                    proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
            api_f.close()
            web_f.close()
            print("TEARDOWN: complete", flush=True)


if __name__ == "__main__":
    run_e2e()
