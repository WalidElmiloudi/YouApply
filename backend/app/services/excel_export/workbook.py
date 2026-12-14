"""AI_Job_Applications.xlsx: generation, two-way sync of manual edits, and CSV export.

The hidden `_sync` sheet stores, for every row, the values last written for user-editable
columns. On the next sync, a cell whose value differs from that snapshot was edited by the
user, so the edit is imported into the database before the workbook is rewritten. Manual edits
therefore always win.
"""

import csv
import io
import json
import logging
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import utcnow
from app.models import APPLICATION_STATUSES, Application, ExcelSyncState, JobMatch, User
from app.services.contact_discovery.service import best_contact

logger = logging.getLogger(__name__)
FILENAME = "AI_Job_Applications.xlsx"
JOBS_SHEET, APPS_SHEET, SYNC_SHEET = "Job Opportunities", "Application History", "_sync"

JOB_COLUMNS = [
    "Company Name",
    "Position",
    "Location",
    "Work Arrangement",
    "Employment Type",
    "Job Source",
    "Job URL",
    "Application Method",
    "HR Email",
    "HR Contact Source",
    "Contact Verification Status",
    "Matching Score",
    "Matching Skills",
    "Missing Skills",
    "Job Description Summary",
    "Company Description",
    "Salary (if available)",
    "Job Publication Date",
    "Date Discovered",
    "Application Status",
    "Notes",
    "Company Website",
    "Record ID",
]
APP_COLUMNS = [
    "Company Name",
    "Position",
    "Recipient Email",
    "Application Language",
    "Email Subject",
    "Application Date",
    "Sending Method",
    "CV Attachment",
    "Cover Letter Attachment",
    "Sending Status",
    "Follow-up Date",
    "Response Received",
    "Interview Status",
    "Final Result",
    "Notes",
    "Record ID",
]
JOB_EDITABLE = ("Application Status", "Notes")
APP_EDITABLE = ("Follow-up Date", "Response Received", "Interview Status", "Final Result", "Notes")
MATCH_STATUSES = ("new", "saved", "dismissed", "applied")
WIDTHS = {
    "Company Name": 26,
    "Position": 38,
    "Location": 24,
    "Job URL": 40,
    "Job Description Summary": 60,
    "Company Description": 50,
    "Matching Skills": 34,
    "Missing Skills": 30,
    "Notes": 30,
    "Email Subject": 44,
    "Recipient Email": 30,
    "HR Email": 30,
    "HR Contact Source": 34,
    "Company Website": 30,
}
HEADER_FILL = PatternFill("solid", fgColor="1E3A5F")
LANG = {"fr": "French", "en": "English", "ar": "Arabic"}


def workbook_path(user_id: int) -> Path:
    return settings.exports_dir / f"user_{user_id}" / FILENAME


def _norm(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime | date):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def _naive(value):
    return value.replace(tzinfo=None) if isinstance(value, datetime) and value.tzinfo else value


def _matches(db: Session, user: User) -> list[JobMatch]:
    return list(db.scalars(select(JobMatch).where(JobMatch.user_id == user.id).order_by(JobMatch.score.desc())))


def _applications(db: Session, user: User) -> list[Application]:
    return list(
        db.scalars(select(Application).where(Application.user_id == user.id).order_by(Application.created_at.desc()))
    )


def _job_row(m: JobMatch, app_status: str | None) -> dict:
    job, company = m.job, m.job.company
    contact = best_contact(company, job)
    return {
        "Company Name": job.company_name,
        "Position": job.title,
        "Location": job.location_raw or ", ".join(x for x in (job.city, job.country) if x),
        "Work Arrangement": job.work_arrangement,
        "Employment Type": job.employment_type,
        "Job Source": job.source.name if job.source else "",
        "Job URL": job.apply_url or job.url,
        "Application Method": job.application_method.replace("_", " "),
        "HR Email": contact.email if contact else "Not found",
        "HR Contact Source": contact.source_url if contact else "",
        "Contact Verification Status": contact.verification_status if contact else "",
        "Matching Score": m.score,
        "Matching Skills": ", ".join(m.matching_skills or []),
        "Missing Skills": ", ".join(m.missing_skills or []),
        "Job Description Summary": job.description_summary,
        "Company Description": (company.summary if company else "") or "",
        "Salary (if available)": job.salary or "",
        "Job Publication Date": _naive(job.published_at),
        "Date Discovered": _naive(job.discovered_at),
        "Application Status": app_status or m.status,
        "Notes": m.notes or "",
        "Company Website": company.website if company else "",
        "Record ID": f"M{m.id}",
    }


def _app_row(a: Application) -> dict:
    draft = a.drafts[-1] if a.drafts else None
    return {
        "Company Name": a.job.company_name,
        "Position": a.job.title,
        "Recipient Email": a.recipient_email or "",
        "Application Language": LANG.get(a.language, a.language),
        "Email Subject": draft.subject if draft else "",
        "Application Date": _naive(a.sent_at or a.created_at),
        "Sending Method": a.sending_method or a.method,
        "CV Attachment": a.cv_document.original_filename if a.cv_document else "",
        "Cover Letter Attachment": Path(a.cover_letter_path).name if a.cover_letter_path else "",
        "Sending Status": a.status,
        "Follow-up Date": a.follow_up_date,
        "Response Received": a.response_received,
        "Interview Status": a.interview_status,
        "Final Result": a.final_result,
        "Notes": a.notes or "",
        "Record ID": f"A{a.id}",
    }


def import_manual_edits(db: Session, user: User, path: Path) -> int:
    """Apply edits made in Excel since the last sync. Returns the number of changed cells."""
    if not path.exists():
        return 0
    try:
        wb = load_workbook(path)
    except Exception:  # noqa: BLE001 - a corrupted / open file must not break sync
        logger.warning("Could not read existing workbook for user %s", user.id)
        return 0
    if SYNC_SHEET not in wb.sheetnames:
        return 0
    snapshot = {
        row[0].value: json.loads(row[1].value)
        for row in wb[SYNC_SHEET].iter_rows(min_row=1)
        if row[0].value and row[1].value
    }
    changes = 0
    for sheet_name, editable in ((JOBS_SHEET, JOB_EDITABLE), (APPS_SHEET, APP_EDITABLE)):
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        headers = [c.value for c in ws[1]]
        if "Record ID" not in headers:
            continue
        id_idx = headers.index("Record ID")
        for row in ws.iter_rows(min_row=2):
            record_id = row[id_idx].value
            if not record_id or record_id not in snapshot:
                continue
            for column in editable:
                if column not in headers:
                    continue
                current = _norm(row[headers.index(column)].value)
                if current == snapshot[record_id].get(column, ""):
                    continue
                changes += _apply_edit(db, user, record_id, column, current)
    db.flush()
    return changes


def _apply_edit(db: Session, user: User, record_id: str, column: str, value: str) -> int:
    kind, pk = record_id[0], int(record_id[1:])
    if kind == "M":
        match = db.get(JobMatch, pk)
        if not match or match.user_id != user.id:
            return 0
        if column == "Notes":
            match.notes = value
        elif column == "Application Status":
            app = db.scalar(
                select(Application).where(Application.user_id == user.id, Application.job_id == match.job_id)
            )
            if value in MATCH_STATUSES:
                match.status = value
            elif app and value in APPLICATION_STATUSES and value not in ("sending", "sent", "approved"):
                app.status = value  # sending/sent/approved can only be reached through the workflow
            else:
                match.notes = (match.notes + f"\n[status from Excel] {value}").strip()
        return 1
    app = db.get(Application, pk)
    if not app or app.user_id != user.id:
        return 0
    if column == "Notes":
        app.notes = value
    elif column == "Follow-up Date":
        try:
            app.follow_up_date = date.fromisoformat(value[:10]) if value else None
        except ValueError:
            return 0
    elif column == "Response Received":
        app.response_received = value or "no"
    elif column == "Interview Status":
        app.interview_status = value or "none"
    elif column == "Final Result":
        app.final_result = value or "pending"
    return 1


def _write_sheet(ws, columns: list[str], rows: list[dict], score_col: str | None = None) -> None:
    ws.append(columns)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in rows:
        ws.append([row.get(c) for c in columns])
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, len(rows) + 1)}"
    ws.row_dimensions[1].height = 30
    for idx, column in enumerate(columns, start=1):
        letter = get_column_letter(idx)
        ws.column_dimensions[letter].width = WIDTHS.get(column, 18)
        for cell in ws[letter][1:]:
            if isinstance(cell.value, datetime | date):
                cell.number_format = "yyyy-mm-dd"
            if (
                column in ("Job URL", "Company Website", "HR Contact Source")
                and isinstance(cell.value, str)
                and cell.value.startswith("http")
            ):
                cell.hyperlink = cell.value
                cell.style = "Hyperlink"
            if column in ("Job Description Summary", "Company Description", "Matching Skills", "Missing Skills"):
                cell.alignment = Alignment(wrap_text=False, vertical="top")
    if score_col and rows:
        letter = get_column_letter(columns.index(score_col) + 1)
        rng = f"{letter}2:{letter}{len(rows) + 1}"
        for op, args, color in (
            ("greaterThanOrEqual", ["85"], "C6EFCE"),
            ("between", ["70", "84.99"], "DDEBF7"),
            ("between", ["55", "69.99"], "FFEB9C"),
            ("lessThan", ["55"], "F8CBAD"),
        ):
            ws.conditional_formatting.add(
                rng, CellIsRule(operator=op, formula=args, fill=PatternFill("solid", bgColor=color))
            )
    ws.column_dimensions[get_column_letter(len(columns))].hidden = True  # Record ID


def sync_workbook(db: Session, user: User) -> Path:
    path = workbook_path(user.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    imported = import_manual_edits(db, user, path)
    apps = _applications(db, user)
    app_status = {a.job_id: a.status for a in apps}
    job_rows = [_job_row(m, app_status.get(m.job_id)) for m in _matches(db, user)]
    app_rows = [_app_row(a) for a in apps]

    wb = Workbook()
    ws_jobs = wb.active
    ws_jobs.title = JOBS_SHEET
    _write_sheet(ws_jobs, JOB_COLUMNS, job_rows, "Matching Score")
    status_dv = DataValidation(
        type="list",
        formula1='"' + ",".join(MATCH_STATUSES + ("cancelled", "applied_externally")) + '"',
        allow_blank=True,
        showErrorMessage=False,
    )
    ws_jobs.add_data_validation(status_dv)
    if job_rows:
        col = get_column_letter(JOB_COLUMNS.index("Application Status") + 1)
        status_dv.add(f"{col}2:{col}{len(job_rows) + 1}")
    ws_apps = wb.create_sheet(APPS_SHEET)
    _write_sheet(ws_apps, APP_COLUMNS, app_rows)
    ws_sync = wb.create_sheet(SYNC_SHEET)
    for row in job_rows:
        ws_sync.append([row["Record ID"], json.dumps({c: _norm(row[c]) for c in JOB_EDITABLE})])
    for row in app_rows:
        ws_sync.append([row["Record ID"], json.dumps({c: _norm(row[c]) for c in APP_EDITABLE})])
    ws_sync.sheet_state = "veryHidden"
    tmp = path.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    tmp.replace(path)

    state = db.scalar(select(ExcelSyncState).where(ExcelSyncState.user_id == user.id))
    if state is None:
        state = ExcelSyncState(user_id=user.id)
        db.add(state)
    state.last_synced_at, state.last_imported_edits = utcnow(), imported
    db.flush()
    return path


def export_csv(db: Session, user: User, sheet: str = "jobs") -> str:
    rows = (
        [_job_row(m, None) for m in _matches(db, user)]
        if sheet == "jobs"
        else [_app_row(a) for a in _applications(db, user)]
    )
    columns = JOB_COLUMNS if sheet == "jobs" else APP_COLUMNS
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _norm(v) for k, v in row.items()})
    return buffer.getvalue()
