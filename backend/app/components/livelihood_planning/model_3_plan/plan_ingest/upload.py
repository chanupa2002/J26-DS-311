"""Preflight and upsert clean local plans without logging document contents."""
import csv
import json
import re

from . import config
from .mask import clean_plan, scan
from ..privacy import load_profiles, scan_document


def plan_files(directory):
    return [p for p in sorted(directory.glob("plan_*.json")) if re.fullmatch(r"plan_\d+", p.stem)]


def safety(document, fields):
    _, counts = clean_plan(document, fields)
    flags = scan(document)
    if sum(counts.values()):
        flags.add("private_key")
    return flags


def read_rows(client):
    rows = []
    offset = 0
    while True:
        page = client.table("plan_documents").select("plan_id,data").order("plan_id").range(offset, offset + 499).execute().data or []
        rows.extend(page)
        if len(page) < 500:
            return rows
        offset += 500


def upload_all(directory=None, client=None, schema_path=None, accepted_path=None):
    directory = directory or config.JSON_DIR
    schema_path = schema_path or config.TEMPLATE_SCHEMA_PATH
    accepted_path = accepted_path or directory.parent / "accepted_source_errors.csv"
    fields = json.loads(schema_path.read_text(encoding="utf-8"))["private_fields"]
    failures, documents = [], []
    paths = plan_files(directory)
    plans = [(p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in paths]
    profiles = load_profiles(directory.parent / "json_raw", fields, plans)
    # Scan reports as well, but upload only plan_NNN files.
    for path in sorted(directory.glob("*.json")):
        pid = path.stem if re.fullmatch(r"plan_\d+", path.stem) else "report"
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            flags = safety(document, fields)
            if path in paths:
                flags.update(rule for _, rule in scan_document(document, profiles[pid]))
                if document.get("plan_id") != pid:
                    flags.add("plan_id_mismatch")
                if document.get("validation_status") not in {"pass", "pass_with_notes", "review"}:
                    flags.add("validation_status_missing")
                documents.append(document)
            if flags:
                failures.append({"plan_id": pid, "patterns": sorted(flags)})
        except (ValueError, TypeError, KeyError):
            failures.append({"plan_id": pid, "patterns": ["invalid_document"]})
    result = {"files_checked": len(list(directory.glob("*.json"))), "plans_checked": len(paths),
              "rows_uploaded": 0, "failures": failures}
    if failures or not paths:
        return result
    accepted = {}
    if accepted_path.exists():
        with accepted_path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                accepted.setdefault(row["plan_id"], set()).add(row["check"])
    rows = []
    for plan in documents:
        sections = plan.get("sections", {})
        district = sections.get("1.2", {}).get("data", {}).get("district")
        if isinstance(district, dict):
            district = district.get("en")
        sector = sections.get("2.1", {}).get("data", {}).get("selected")
        rows.append({"plan_id": plan["plan_id"], "district": district, "sector": sector,
                     "status": plan["validation_status"], "accepted_source_errors": sorted(accepted.get(plan["plan_id"], set())),
                     "data_layer": "observed", "data": plan})
    if client is None:
        from app.core.database import get_supabase
        client = get_supabase()
    client.table("plan_documents").upsert(rows, on_conflict="plan_id").execute()
    result["rows_uploaded"] = len(rows)
    saved = read_rows(client)
    ids = [row["plan_id"] for row in saved]
    result.update(rows_in_table=len(saved), duplicates=len(ids) - len(set(ids)),
                  private_key_check=all(not safety(row["data"], fields) for row in saved),
                  uploaded_ids_present=set(p["plan_id"] for p in documents).issubset(ids))
    result["leak_hits"] = sum(len(scan_document(row["data"], profiles[row["plan_id"]])) for row in saved)
    return result


def database_checks(client=None):
    if client is None:
        from app.core.database import get_supabase
        client = get_supabase()
    rows = read_rows(client)
    result = {"row_count": len(rows), "row_count_matches": len(rows) == len(plan_files(config.JSON_DIR)),
              "rls": "not_confirmed", "anon_read": "not_configured"}
    try:
        response = client.schema("pg_catalog").table("pg_class").select("relrowsecurity").eq("relname", "plan_documents").execute()
        if len(response.data or []) == 1:
            result["rls"] = "enabled" if response.data[0]["relrowsecurity"] else "disabled"
    except Exception:
        pass
    anon_key = config._project_env_value("SUPABASE_ANON_KEY")
    if anon_key:
        from supabase import create_client
        try:
            response = create_client(str(config.settings.supabase_url), anon_key).table("plan_documents").select("plan_id").limit(1).execute()
            result["anon_read"] = "allowed" if response.data else "denied"
        except Exception as exc:
            code = str(getattr(exc, "code", ""))
            result["anon_read"] = "denied" if code in {"42501", "401", "403"} else "not_confirmed"
    return result
