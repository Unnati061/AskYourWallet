"""Real HTTP verification against freshly migrated disposable synthetic data only.

Run from backend. Uses configured Groq only with --live-groq. Never uses the
configured DATABASE_URL, JWT secret, existing accounts or financial records.
"""
import argparse
import asyncio
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import settings


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def exercise(base, report, live):
    async with httpx.AsyncClient(base_url=base, timeout=50) as client:
        async def call(method, path, expected=200, owner=None, **kwargs):
            headers = {"Authorization": f"Bearer {owner}"} if owner else {}
            r = await client.request(method, path, headers=headers, **kwargs)
            assert r.status_code == expected, f"{method} {path}: {r.status_code}"
            return r.json() if r.content else None

        def passed(name, **details):
            report["checks"].append(dict(name=name, status="passed", **details))
            print(f"PASS {name}", flush=True)

        async def signup(email):
            data = dict(email=email, password="DisposableDemo123!", full_name="Synthetic Verification")
            token = (await call("POST", "/api/auth/signup", 201, json=data))["access_token"]
            logged = await call("POST", "/api/auth/login", json={k: data[k] for k in ["email", "password"]})
            assert logged["access_token"]
            return token

        async def csv(owner, text):
            return await call("POST", "/api/transactions/import", 201, owner,
                              files={"file": ("synthetic.csv", text.encode(), "text/csv")})

        a, b = await signup("verify-a@example.com"), await signup("verify-b@example.com")
        await call("GET", "/api/transactions", 401)
        await call("POST", "/api/auth/login", 401,
                   json={"email": "verify-a@example.com", "password": "wrong-password"})
        assert (await call("GET", "/api/auth/me", owner=a))["email"] == "verify-a@example.com"
        passed("signup_login_invalid_password_and_missing_auth")

        statement = """Date,Description,Amount
2026-11-02,Costco Pharmacy,-125.50
2026-11-03,Costco Gas,-200
2026-11-04,UPI/123456/AMAZON GROCERIES,-80
2026-11-05,zzqx fixture one,-40
2026-11-06,zzqx fixture two,-60
2026-11-07,Payroll Direct Deposit,5000
2026-11-08,SWIGGY INSTAMART,-150
2026-11-09,refund original purchase,-20
"""
        imported = await csv(a, statement)
        assert imported["imported_count"] == 8
        rows = (await call("GET", "/api/transactions", owner=a))["items"]
        by_name = {r["description"]: r for r in rows}
        for name, category in [("Costco Pharmacy", "Healthcare"), ("Costco Gas", "Transport"),
                               ("SWIGGY INSTAMART", "Groceries"), ("Payroll Direct Deposit", "Income")]:
            assert by_name[name]["category"] == category
        pending = await call("GET", "/api/transactions?needs_review=true", owner=a)
        assert pending["total"] == imported["needs_review_count"] == 4
        passed("csv_contextual_rules_and_needs_review", imported=8, review=4)

        before = await call("GET", "/api/transactions/category-feedback", owner=a)
        suggestions = await call("POST", "/api/transactions/category-suggestions", owner=a,
                                 json={"description": "grocery supermarket", "type": "expense"})
        assert 1 <= len(suggestions["categories"]) <= 3
        assert suggestions["categories"][0] == "Groceries"
        assert suggestions["requires_confirmation"] is True
        assert (await call("GET", "/api/transactions/category-feedback", owner=a)) == before
        assert (await call("GET", "/api/transactions?needs_review=true", owner=a))["total"] == 4
        passed("top_three_advisory_no_writes", suggestions=suggestions["categories"])

        bob = await call("POST", "/api/transactions", 201, b,
                         json=dict(date="2026-11-01", description="Synthetic isolated purchase",
                                   amount="9999", category="Shopping"))
        for method in ["GET", "PUT", "DELETE"]:
            kwargs = {"json": {"category": "Dining"}} if method == "PUT" else {}
            await call(method, f"/api/transactions/{bob['id']}", 404, a, **kwargs)
        assert (await call("GET", "/api/transactions", owner=b))["total"] == 1
        items = [{"id": by_name[name]["id"], "category": category} for name, category in [
            ("UPI/123456/AMAZON GROCERIES", "Groceries"), ("zzqx fixture one", "Dining"),
            ("zzqx fixture two", "Dining")]]
        await call("POST", "/api/transactions/bulk-review", 404, a,
                   json={"items": [items[0], {"id": bob["id"], "category": "Dining"}]})
        assert (await call("GET", "/api/transactions?needs_review=true", owner=a))["total"] == 4
        result = await call("POST", "/api/transactions/bulk-review", owner=a, json={"items": items})
        assert result["updated_count"] == 3
        refund = by_name["refund original purchase"]
        await call("POST", "/api/transactions/bulk-review", 409, a,
                   json={"items": [{"id": refund["id"], "category": "Other"}, items[0]]})
        assert (await call("GET", f"/api/transactions/{refund['id']}", owner=a))["category"] is None
        await call("PUT", f"/api/transactions/{refund['id']}", owner=a, json={"category": "Other"})
        assert (await call("GET", "/api/transactions?needs_review=true", owner=a))["total"] == 0
        assert (await call("GET", "/api/transactions?category=Other", owner=a))["total"] == 1
        passed("bulk_correction_atomic_stale_foreign_and_explicit_other")

        feedback = await call("GET", "/api/transactions/category-feedback", owner=a)
        assert feedback and all(not r["training_consent"] for r in feedback)
        fid = feedback[0]["id"]
        await call("PUT", f"/api/transactions/category-feedback/{fid}/consent", 404, b,
                   json={"training_consent": True})
        for consent in [True, False]:
            result = await call("PUT", f"/api/transactions/category-feedback/{fid}/consent", owner=a,
                                json={"training_consent": consent})
            assert result["training_consent"] is consent
        passed("feedback_private_consent_default_opt_in_and_revoke")

        memory_csv = "Date,Description,Amount\n2026-11-10,UPI/987654/AMAZON GROCERIES,-25\n"
        assert (await csv(a, memory_csv))["needs_review_count"] == 0
        assert (await csv(b, memory_csv))["needs_review_count"] == 1
        passed("normalized_context_memory_reuse_and_owner_isolation")

        budget = await call("POST", "/api/budgets", 201, a,
                            json=dict(category="Groceries", monthly_limit="300", month=11, year=2026))
        await call("PUT", f"/api/budgets/{budget['id']}", 404, b, json={"monthly_limit": "1"})
        budgets = await call("GET", "/api/budgets/status?month=11&year=2026", owner=a)
        grocery = next(r for r in budgets if r["category"] == "Groceries")
        assert Decimal(grocery["actual_spent"]) == Decimal("255")
        assert Decimal(grocery["remaining"]) == Decimal("45") and grocery["percentage_used"] == 85
        dash = await call("GET", "/api/dashboard?month=11&year=2026", owner=a)
        assert Decimal(dash["summary"]["total_spent"]) == Decimal("700.50")
        assert Decimal(dash["summary"]["total_income"]) == Decimal("5000")
        assert Decimal(dash["summary"]["net_savings"]) == Decimal("4299.50")
        assert sum(Decimal(r["amount"]) for r in dash["category_breakdown"]) == Decimal("700.50")
        assert len(dash["monthly_trend"]) == 6
        assert Decimal(dash["monthly_trend"][-1]["expenses"]) == Decimal("700.50")
        passed("dashboard_budget_and_trend_exact_reconciliation", expense="700.50", income="5000.00",
               grocery_spent="255.00", grocery_remaining="45.00")

        if live:
            from app.services.answer_verification import numeric_tokens
            questions = [
                ("What was my total spending in November 2026? Give the total and category breakdown.",
                 "get_spending_by_category", {Decimal("700.50")}),
                ("What is my Groceries budget status in November 2026, including spent, limit and remaining?",
                 "get_budget_status", {Decimal("255"), Decimal("300"), Decimal("45")}),
                ("Show my monthly income and expense trend for the last 2 months.",
                 "get_monthly_trend", {Decimal("5000"), Decimal("700.50")}),
                ("List up to 3 of my Healthcare transactions in November 2026, including their total amount.",
                 "get_transactions", {Decimal("125.50")}),
            ]
            for question, tool, numbers in questions:
                start = time.perf_counter()
                r = await client.post("/api/chat", headers={"Authorization": f"Bearer {a}"},
                                      json={"message": question})
                data = r.json()
                ok = r.status_code == 200 and data.get("grounded") and tool in {
                    c["name"] for c in data.get("tool_calls", [])
                } and numbers <= numeric_tokens(data.get("response", ""))
                report["live_groq"].append(dict(
                    question=question, expected_tool=tool, status="passed" if ok else "failed",
                    http_status=r.status_code, elapsed_seconds=round(time.perf_counter()-start, 3),
                    response=data, expected_numerals=sorted(map(str, numbers))))
                print(f"LIVE {tool}: {'PASS' if ok else 'FAIL'} HTTP {r.status_code}", flush=True)
                if r.status_code != 200:
                    break  # do not repeatedly hit an unavailable provider
        else:
            report["live_groq_status"] = "not_requested_or_unconfigured"

        before_forget = (await call("GET", "/api/transactions", owner=a))["total"]
        bob_feedback = await call("GET", "/api/transactions/category-feedback", owner=b)
        await call("DELETE", "/api/transactions/category-memory", 204, a)
        assert await call("GET", "/api/transactions/category-feedback", owner=a) == []
        assert await call("GET", "/api/transactions/category-feedback", owner=b) == bob_feedback
        assert (await call("GET", "/api/transactions", owner=a))["total"] == before_forget
        assert (await csv(a, memory_csv))["needs_review_count"] == 1
        passed("forgetting_removes_only_owner_memory_feedback_preserves_ledger")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-groq", action="store_true", help="Use configured key with fictitious rows only")
    parser.add_argument("--migration-only", action="store_true", help="Run isolated migration preservation checks only")
    args = parser.parse_args()
    temp = Path(tempfile.mkdtemp(prefix="wallet-final-verification-"))
    env = os.environ.copy()
    env.update(DATABASE_URL="sqlite+aiosqlite:///" + (temp/"verification.db").as_posix(),
               JWT_SECRET_KEY=secrets.token_urlsafe(48),
               GROQ_API_KEY=settings.GROQ_API_KEY if args.live_groq else "")
    report = dict(utc=datetime.now(timezone.utc).isoformat(), database="fresh_disposable_sqlite",
                  groq_configured=settings.groq_enabled, checks=[], live_groq=[])
    def migration(*arguments):
        result = subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=ROOT,
                                env=env, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, "Disposable migration command failed; inspect local test logs"
        return result.stdout

    process = None
    try:
        migration("upgrade", "b1f2a7d94c10")
        # Exercise latest upgrade with existing rows, not just an empty schema.
        with sqlite3.connect(temp/"verification.db") as conn:
            conn.execute("INSERT INTO users (id,email,hashed_password,full_name) VALUES (?,?,?,?)",
                         ("a"*32, "legacy-synthetic@example.com", "unused", "Legacy fixture"))
            conn.execute("INSERT INTO transactions (id,user_id,date,description,amount,type,category) VALUES (?,?,?,?,?,?,?)",
                         ("b"*32, "a"*32, "2026-11-01", "Legacy synthetic fixture", "12.34", "expense", "Other"))
        migration("upgrade", "head")
        with sqlite3.connect(temp/"verification.db") as conn:
            row = conn.execute("SELECT amount,category FROM transactions WHERE id=?", ("b"*32,)).fetchone()
            assert row == (12.34, "Other")
            conn.execute("DELETE FROM transactions WHERE id=?", ("b"*32,))
            conn.execute("DELETE FROM users WHERE id=?", ("a"*32,))
        report["checks"].append(dict(name="latest_migration_preserves_existing_synthetic_transaction", status="passed"))
        migration("upgrade", "head")
        assert "d4e5f6a7b890" in migration("current")
        migration("downgrade", "b1f2a7d94c10")
        migration("upgrade", "head")
        report["checks"].append(dict(name="migrations_base_previous_head_repeat_downgrade_reupgrade", status="passed"))
        pg_env = {**env, "DATABASE_URL": "postgresql+asyncpg://unused:unused@127.0.0.1:1/wallet_verify_offline"}
        offline = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
                                 cwd=ROOT, env=pg_env, capture_output=True, text=True, timeout=60)
        assert offline.returncode == 0 and "CREATE TABLE merchant_preferences" in offline.stdout
        report["checks"].append(dict(name="postgresql_full_migration_sql_generation_no_live_server", status="passed"))
        if args.migration_only:
            return
        port = free_port()
        with (temp/"server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                        "--port", str(port)], cwd=ROOT, env=env, stdout=log, stderr=log,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            base = f"http://127.0.0.1:{port}"
            for _ in range(60):
                try:
                    if httpx.get(base+"/health", timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Disposable API did not become healthy")
            asyncio.run(exercise(base, report, args.live_groq and settings.groq_enabled))
            assert all(turn["status"] == "passed" for turn in report["live_groq"]), (
                "Live chat expectations failed; see the synthetic verification report"
            )
    except Exception as exc:
        report["checks"].append(dict(name="verification_harness", status="failed", error=str(exc)))
        raise
    finally:
        if process:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        filename = "migration_preservation.json" if args.migration_only else "final_http.json"
        out = ROOT.parent / "docs" / "verification" / filename
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Safe synthetic results: {out}", flush=True)


if __name__ == "__main__":
    main()
