"""Allure attachment helpers, script Allure JSON emitter, and automatic HTML report builder."""

import base64
import html
import json
import os
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import allure

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORTS_ROOT = PROJECT_ROOT / "reports"
ALLURE_RESULTS_DIR = REPORTS_ROOT / "allure-results"
ALLURE_REPORT_DIR = REPORTS_ROOT / "allure-report"


def ensure_report_dirs() -> None:
    """Create reports/allure-results and reports/allure-report directories if missing."""
    ALLURE_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ALLURE_REPORT_DIR.mkdir(parents=True, exist_ok=True)


def clean_allure_results(results_dir: Optional[Path] = None) -> None:
    """Clear previous allure-results cleanly before starting a fresh suite run."""
    target = results_dir or ALLURE_RESULTS_DIR
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)


def attach_file_to_allure(file_path: Path, name: str, attachment_type: Any) -> None:
    """Attach a local file (PNG screenshot, trace zip, log) to the active Allure pytest item."""
    if not file_path or not file_path.exists():
        return
    try:
        allure.attach.file(str(file_path), name=name, attachment_type=attachment_type)
    except Exception:
        pass


def attach_text_to_allure(content: str, name: str) -> None:
    """Attach plain text metadata to the active Allure pytest item."""
    if not content:
        return
    try:
        allure.attach(content, name=name, attachment_type=allure.attachment_type.TEXT)
    except Exception:
        pass


def _outcome_to_allure_status(outcome: str) -> str:
    norm = (outcome or "").strip().upper()
    if norm == "PASS":
        return "passed"
    if norm == "FAIL":
        return "failed"
    return "broken"  # ERROR or TIMEOUT


def write_script_allure_result(
    script_name: str,
    outcome: str,
    start_epoch_ms: int,
    stop_epoch_ms: int,
    steps: List[Dict[str, Any]],
    parameters: Dict[str, str],
    screenshots: List[Path],
    trace_path: Optional[Path] = None,
    execution_log: Optional[Path] = None,
    api_log: Optional[Path] = None,
    error_message: str = "",
    error_trace: str = "",
    results_dir: Optional[Path] = None,
) -> Path:
    """Write an Allure 2 JSON result and attachments for standalone scripts/ runs."""
    target_dir = results_dir or ALLURE_RESULTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    result_uuid = str(uuid.uuid4())
    attachments: List[Dict[str, str]] = []

    def _copy_attachment(src: Optional[Path], title: str, mime: str) -> None:
        if not src or not src.exists():
            return
        att_name = f"{uuid.uuid4()}-attachment{src.suffix}"
        dest = target_dir / att_name
        try:
            shutil.copy2(src, dest)
            attachments.append({"name": title, "source": att_name, "type": mime})
        except OSError:
            pass

    for shot in screenshots:
        _copy_attachment(shot, f"{shot.parent.name}/{shot.name}", "image/png")
    if trace_path:
        _copy_attachment(trace_path, f"Trace ({trace_path.name})", "application/zip")
    if execution_log:
        _copy_attachment(execution_log, f"Execution Log ({execution_log.name})", "text/plain")
    if api_log:
        _copy_attachment(api_log, f"API Log ({api_log.name})", "text/plain")

    allure_steps = [
        {
            "name": s.get("name", "Step"),
            "status": _outcome_to_allure_status(s.get("status", "PASS")),
            "stage": "finished",
            "start": s.get("start", start_epoch_ms),
            "stop": s.get("stop", stop_epoch_ms),
        }
        for s in steps
    ]

    result_payload: Dict[str, Any] = {
        "uuid": result_uuid,
        "historyId": script_name,
        "fullName": f"scripts.{script_name}",
        "name": f"[Visual Script] {script_name}",
        "status": _outcome_to_allure_status(outcome),
        "stage": "finished",
        "start": start_epoch_ms,
        "stop": stop_epoch_ms,
        "steps": allure_steps,
        "attachments": attachments,
        "parameters": [{"name": str(k), "value": str(v)} for k, v in parameters.items()],
        "labels": [
            {"name": "suite", "value": "Visual Debug Scripts"},
            {"name": "tag", "value": outcome.upper()},
            {"name": "framework", "value": "playwright-python"},
        ],
    }

    if error_message or error_trace:
        result_payload["statusDetails"] = {
            "message": error_message or outcome.upper(),
            "trace": error_trace or error_message,
        }

    out_file = target_dir / f"{result_uuid}-result.json"
    with out_file.open("w", encoding="utf-8") as fh:
        json.dump(result_payload, fh, indent=2)
    return out_file


def _find_allure_cli() -> Optional[str]:
    """Locate Allure CLI binary on PATH or standard Windows install locations."""
    cli = shutil.which("allure")
    if cli:
        return cli
    candidates = [
        Path.home() / "scoop" / "shims" / "allure.cmd",
        Path.home() / "scoop" / "shims" / "allure.bat",
        Path(r"C:\ProgramData\chocolatey\bin\allure.bat"),
        Path.home() / "AppData" / "Roaming" / "npm" / "allure.cmd",
        Path(r"C:\allure\bin\allure.bat"),
        Path(r"C:\Program Files\allure\bin\allure.bat"),
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return None


def _compile_static_allure_html(results_dir: Path, report_dir: Path) -> Path:
    """Compile a self-contained Allure-style HTML report directly from *-result.json files.

    Used automatically when the Allure CLI binary is not installed in the environment.
    """
    if report_dir.exists():
        shutil.rmtree(report_dir, ignore_errors=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    attachments_out = report_dir / "attachments"
    attachments_out.mkdir(parents=True, exist_ok=True)

    raw_results: List[Dict[str, Any]] = []
    for json_file in sorted(results_dir.glob("*-result.json")):
        try:
            with json_file.open("r", encoding="utf-8") as fh:
                raw_results.append(json.load(fh))
        except Exception:
            continue

    container_attachments: Dict[str, List[Dict[str, Any]]] = {}
    for c_file in sorted(results_dir.glob("*-container.json")):
        try:
            with c_file.open("r", encoding="utf-8") as fh:
                c_data = json.load(fh)
            extra: List[Dict[str, Any]] = []
            for phase in ("befores", "afters"):
                for hook in c_data.get(phase) or []:
                    extra.extend(hook.get("attachments") or [])
            if extra:
                for child_uuid in c_data.get("children") or []:
                    container_attachments.setdefault(str(child_uuid), []).extend(extra)
        except Exception:
            continue

    raw_results.sort(key=lambda r: (r.get("start") or 0, r.get("name") or ""))

    counts = {"PASS": 0, "FAIL": 0, "ERROR": 0, "TIMEOUT": 0, "SKIPPED": 0}
    rows_html: List[str] = []

    for idx, res in enumerate(raw_results, start=1):
        status_raw = str(res.get("status", "broken")).lower()
        details = res.get("statusDetails") or {}
        err_msg = str(details.get("message") or "")
        err_trace = str(details.get("trace") or "")
        combined_err = f"{err_msg}\n{err_trace}".lower()

        if status_raw == "passed":
            outcome_label = "PASS"
            badge_cls = "badge-pass"
        elif status_raw == "failed":
            outcome_label = "FAIL"
            badge_cls = "badge-fail"
        elif status_raw == "skipped":
            outcome_label = "SKIPPED"
            badge_cls = "badge-skip"
        elif "timeout" in combined_err:
            outcome_label = "TIMEOUT"
            badge_cls = "badge-timeout"
        else:
            outcome_label = "ERROR"
            badge_cls = "badge-error"

        counts[outcome_label] = counts.get(outcome_label, 0) + 1

        start_ms = res.get("start") or 0
        stop_ms = res.get("stop") or start_ms
        duration_s = max(0.0, (stop_ms - start_ms) / 1000.0)
        name = html.escape(str(res.get("name") or res.get("fullName") or f"Case {idx}"))
        full_name = html.escape(str(res.get("fullName") or ""))

        params_html = "".join(
            f"<span class='chip'>{html.escape(str(p.get('name')))}: {html.escape(str(p.get('value')))}</span>"
            for p in (res.get("parameters") or [])
        )

        steps_items = []
        for step in res.get("steps") or []:
            st_lbl = html.escape(str(step.get("status", "passed")).upper())
            st_name = html.escape(str(step.get("name", "Step")))
            steps_items.append(f"<li><span class='step-st'>[{st_lbl}]</span> {st_name}</li>")
        steps_block = f"<ul class='steps'>{''.join(steps_items)}</ul>" if steps_items else ""

        att_blocks: List[str] = []
        merged_atts = list(res.get("attachments") or [])
        res_uuid = str(res.get("uuid") or "")
        if res_uuid in container_attachments:
            merged_atts.extend(container_attachments[res_uuid])
        for att in merged_atts:
            src_name = att.get("source")
            att_title = html.escape(str(att.get("name") or src_name or "Attachment"))
            att_type = str(att.get("type") or "")
            if not src_name:
                continue
            src_file = results_dir / src_name
            if not src_file.exists():
                continue

            if "image/png" in att_type or src_file.suffix.lower() == ".png":
                try:
                    b64 = base64.b64encode(src_file.read_bytes()).decode("ascii")
                    att_blocks.append(
                        f"<div class='shot'><div class='shot-cap'>{att_title}</div>"
                        f"<img src='data:image/png;base64,{b64}' alt='{att_title}' loading='lazy'/></div>"
                    )
                except Exception:
                    pass
            else:
                dest_att = attachments_out / src_file.name
                try:
                    shutil.copy2(src_file, dest_att)
                    rel_href = f"attachments/{html.escape(src_file.name)}"
                    att_blocks.append(
                        f"<a class='att-link' href='{rel_href}' target='_blank'>{att_title}</a>"
                    )
                except Exception:
                    pass

        err_html = ""
        if err_msg or err_trace:
            err_html = (
                "<details class='err-box'><summary>Failure / Error Trace</summary>"
                f"<pre>{html.escape(err_msg)}\n{html.escape(err_trace)}</pre></details>"
            )

        att_section = f"<div class='att-grid'>{''.join(att_blocks)}</div>" if att_blocks else ""

        rows_html.append(
            f"""
            <details class="case-card" data-status="{outcome_label}">
              <summary class="case-header">
                <span class="badge {badge_cls}">{outcome_label}</span>
                <span class="case-title">{name}</span>
                <span class="case-meta">{duration_s:.2f}s</span>
              </summary>
              <div class="case-body">
                <div class="full-name">{full_name}</div>
                <div class="chips">{params_html}</div>
                {steps_block}
                {err_html}
                {att_section}
              </div>
            </details>
            """
        )

    total = len(raw_results)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Automation Allure Report</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; background: #0f172a; color: #e2e8f0; }}
    .wrap {{ max-width: 1220px; margin: 0 auto; padding: 24px; }}
    .header {{ display: flex; justify-content: space-between; align-items: baseline; border-bottom: 1px solid #334155; padding-bottom: 14px; margin-bottom: 20px; }}
    h1 {{ margin: 0; font-size: 22px; color: #f8fafc; }}
    .sub {{ color: #94a3b8; font-size: 13px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 20px; }}
    .kpi {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 14px; }}
    .kpi .num {{ font-size: 26px; font-weight: 700; }}
    .kpi .lbl {{ font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: .05em; }}
    .filters {{ display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }}
    .btn {{ background: #1e293b; color: #e2e8f0; border: 1px solid #475569; padding: 6px 12px; border-radius: 6px; cursor: pointer; font-size: 13px; }}
    .btn.active {{ background: #2563eb; border-color: #3b82f6; color: #fff; }}
    .case-card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; margin-bottom: 10px; overflow: hidden; }}
    .case-header {{ display: flex; align-items: center; gap: 12px; padding: 12px 16px; cursor: pointer; list-style: none; }}
    .case-title {{ flex: 1; font-weight: 600; font-size: 14px; }}
    .case-meta {{ color: #94a3b8; font-size: 12px; }}
    .case-body {{ padding: 0 16px 16px 16px; border-top: 1px solid #334155; }}
    .full-name {{ font-size: 12px; color: #94a3b8; margin: 10px 0; }}
    .badge {{ padding: 3px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .badge-pass {{ background: #14532d; color: #86efac; }}
    .badge-fail {{ background: #7f1d1d; color: #fca5a5; }}
    .badge-error {{ background: #78350f; color: #fcd34d; }}
    .badge-timeout {{ background: #581c87; color: #e9d5ff; }}
    .badge-skip {{ background: #334155; color: #cbd5e1; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }}
    .chip {{ background: #0f172a; border: 1px solid #334155; padding: 3px 8px; border-radius: 6px; font-size: 12px; }}
    .steps {{ margin: 8px 0; padding-left: 18px; font-size: 13px; color: #cbd5e1; }}
    .step-st {{ color: #93c5fd; font-weight: 600; }}
    .err-box {{ background: #0f172a; border: 1px solid #7f1d1d; border-radius: 8px; padding: 8px 12px; margin: 10px 0; }}
    .err-box pre {{ white-space: pre-wrap; word-break: break-word; font-size: 12px; color: #fecaca; margin: 8px 0 0; }}
    .att-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; margin-top: 12px; }}
    .shot {{ background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 8px; }}
    .shot-cap {{ font-size: 12px; color: #cbd5e1; margin-bottom: 6px; word-break: break-all; }}
    .shot img {{ width: 100%; border-radius: 4px; border: 1px solid #1e293b; }}
    .att-link {{ display: inline-block; background: #0f172a; border: 1px solid #3b82f6; color: #93c5fd; padding: 8px 12px; border-radius: 6px; text-decoration: none; font-size: 13px; height: fit-content; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <h1>Playwright Automation — Allure Execution Report</h1>
      <div class="sub">Generated: {html.escape(generated_at)}</div>
    </div>
    <div class="kpis">
      <div class="kpi"><div class="num">{total}</div><div class="lbl">Total</div></div>
      <div class="kpi"><div class="num" style="color:#86efac">{counts['PASS']}</div><div class="lbl">Pass</div></div>
      <div class="kpi"><div class="num" style="color:#fca5a5">{counts['FAIL']}</div><div class="lbl">Fail</div></div>
      <div class="kpi"><div class="num" style="color:#fcd34d">{counts['ERROR']}</div><div class="lbl">Error</div></div>
      <div class="kpi"><div class="num" style="color:#e9d5ff">{counts['TIMEOUT']}</div><div class="lbl">Timeout</div></div>
    </div>
    <div class="filters">
      <button class="btn active" onclick="filterCards('ALL', this)">All ({total})</button>
      <button class="btn" onclick="filterCards('PASS', this)">Pass ({counts['PASS']})</button>
      <button class="btn" onclick="filterCards('FAIL', this)">Fail ({counts['FAIL']})</button>
      <button class="btn" onclick="filterCards('ERROR', this)">Error ({counts['ERROR']})</button>
      <button class="btn" onclick="filterCards('TIMEOUT', this)">Timeout ({counts['TIMEOUT']})</button>
    </div>
    <div id="cases">{''.join(rows_html) if rows_html else '<p>No Allure test results found.</p>'}</div>
  </div>
  <script>
    function filterCards(status, btn) {{
      document.querySelectorAll('.btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.querySelectorAll('.case-card').forEach(card => {{
        card.style.display = (status === 'ALL' || card.dataset.status === status) ? 'block' : 'none';
      }});
    }}
  </script>
</body>
</html>"""

    index_file = report_dir / "index.html"
    index_file.write_text(html_doc, encoding="utf-8")
    return index_file


def generate_allure_report(
    results_dir: Optional[Path] = None,
    report_dir: Optional[Path] = None,
) -> Path:
    """Automatically generate Allure HTML report via Allure CLI or built-in HTML compiler fallback."""
    res_dir = results_dir or ALLURE_RESULTS_DIR
    rep_dir = report_dir or ALLURE_REPORT_DIR
    res_dir.mkdir(parents=True, exist_ok=True)

    cli = _find_allure_cli()
    if cli:
        try:
            proc = subprocess.run(
                [cli, "generate", str(res_dir), "-o", str(rep_dir), "--clean"],
                capture_output=True,
                text=True,
                timeout=120,
            )
            index_path = rep_dir / "index.html"
            if proc.returncode == 0 and index_path.exists():
                return index_path
        except Exception:
            pass

    return _compile_static_allure_html(res_dir, rep_dir)
