"""Unified CLI for ClippingFactory v5 core runtime."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .db import DEFAULT_DB_PATH, Database, is_kill_switch_active, set_kill_switch
from .finance import get_financial_summary
from .hardware import run_health_check
from .marketplace import list_registered_platforms, seed_platform_registry

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="clipping_factory", description="ClippingFactory v5 core CLI")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize database, run migrations, and seed marketplace registry")
    sub.add_parser("health", help="Run hardware, FFmpeg, Ollama, disk, and DB health checks")
    sub.add_parser("registry", help="Show India-first clipping marketplace registry")
    sub.add_parser("status", help="Show queue, campaigns, kill-switch, and financial summary")

    kill_p = sub.add_parser("kill", help="Engage emergency hard kill switch")
    kill_p.add_argument("--reason", default="owner_requested", help="Reason for engaging kill switch")
    sub.add_parser("reset-kill", help="Reset emergency hard kill switch")

    bak_p = sub.add_parser("backup", help="Create verified atomic SQLite backup")
    bak_p.add_argument("--dest", default=str(PROJECT_ROOT / "work" / "backups" / "clipping_factory_backup.db"))

    sub.add_parser("pair", help="Generate a single-use 5-minute pairing code for the monitoring API")
    srv_p = sub.add_parser("serve", help="Run loopback-only monitoring API server")
    srv_p.add_argument("--host", default="127.0.0.1")
    srv_p.add_argument("--port", type=int, default=8788)

    args = parser.parse_args(argv)
    db = Database(args.db)

    if args.command == "init":
        schema_v = db.initialize()
        seeded = seed_platform_registry(db)
        print(
            json.dumps(
                {
                    "version": __version__,
                    "db_path": str(db.db_path),
                    "schema_version": schema_v,
                    "table_count": len(db.list_tables()),
                    "seeded_platforms": seeded,
                    "integrity_ok": db.integrity_check(),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "health":
        report = run_health_check(PROJECT_ROOT)
        report["db_exists"] = db.db_path.exists()
        if db.db_path.exists():
            report["db_integrity_ok"] = db.integrity_check()
            report["kill_switch_active"] = is_kill_switch_active(db)
        print(json.dumps(report, indent=2))
        return 0

    if args.command == "registry":
        db.initialize()
        platforms = list_registered_platforms(db)
        print(json.dumps({"count": len(platforms), "platforms": platforms}, indent=2))
        return 0

    if args.command == "status":
        db.initialize()
        with db.connect() as conn:
            job_counts = {
                r["state"]: r["cnt"]
                for r in conn.execute("SELECT state, COUNT(*) AS cnt FROM jobs GROUP BY state").fetchall()
            }
            camp_count = conn.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
            reg_count = conn.execute("SELECT COUNT(*) FROM platform_registry").fetchone()[0]
        print(
            json.dumps(
                {
                    "version": __version__,
                    "kill_switch_active": is_kill_switch_active(db),
                    "campaigns": camp_count,
                    "registered_platforms": reg_count,
                    "jobs_by_state": job_counts,
                    "financial_summary_inr": get_financial_summary(db),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "kill":
        db.initialize()
        set_kill_switch(db, True, reason=args.reason)
        print(json.dumps({"kill_switch_active": True, "reason": args.reason}))
        return 0

    if args.command == "reset-kill":
        db.initialize()
        set_kill_switch(db, False, reason="owner_reset")
        print(json.dumps({"kill_switch_active": False}))
        return 0

    if args.command == "backup":
        db.initialize()
        dest = db.backup_to(args.dest)
        backup_ok = Database(dest).integrity_check()
        print(json.dumps({"backup_path": str(dest), "integrity_ok": backup_ok}, indent=2))
        return 0

    if args.command == "pair":
        from .server import create_pairing_code

        db.initialize()
        print(json.dumps(create_pairing_code(db), indent=2))
        return 0

    if args.command == "serve":
        from .server import serve_forever

        db.initialize()
        seed_platform_registry(db)
        serve_forever(db, host=args.host, port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
