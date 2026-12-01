"""Operator CLI: ``boardguard migrate | load-sample | render | serve``."""

import argparse
import sys
from datetime import date
from pathlib import Path

from alembic.config import Config
from sqlalchemy import select

from alembic import command
from app.config import get_settings
from app.db import get_sessionmaker
from app.models import Tenant

API_ROOT = Path(__file__).resolve().parent.parent


def migrate() -> None:
    cfg = Config(str(API_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_ROOT / "alembic"))
    command.upgrade(cfg, "head")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="boardguard")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate", help="Apply database migrations")
    sample = sub.add_parser("load-sample", help="Load the fictional Brightpath Cloud (sample) tenant")
    sample.add_argument(
        "--replace", action="store_true", help="Delete and reload the sample tenant if present"
    )
    sample.add_argument("--as-of", type=date.fromisoformat, help="Anchor date for relative sample dates")
    render = sub.add_parser("render", help="Generate a report and write PPTX and PDF files")
    render.add_argument("--tenant", required=True)
    render.add_argument("--type", required=True, dest="report_type")
    render.add_argument("--out", type=Path, default=Path("."))
    render.add_argument("--name", help="File name stem (default: report type)")
    render.add_argument("--as-of", type=date.fromisoformat)
    serve = sub.add_parser("serve", help="Run the API with uvicorn")
    serve.add_argument("--host", default="0.0.0.0")  # noqa: S104 - container entrypoint
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.cmd == "migrate":
        migrate()
        print("Database is at the latest revision.")
        return 0
    if args.cmd == "load-sample":
        if get_settings().environment == "production":
            print("Refusing to load sample data when BG_ENVIRONMENT=production.", file=sys.stderr)
            return 2
        from app.services.seed import load_sample, sample_document

        with get_sessionmaker()() as db:
            try:
                tenant = load_sample(db, replace=args.replace, as_of=args.as_of)
            except ValueError as exc:
                print(f"{exc} (use --replace).", file=sys.stderr)
                return 1
        doc = sample_document()
        print(f"Loaded sample tenant '{tenant.slug}' ({tenant.name}). Sign in with any of:")
        for u in doc["users"]:
            print(f"  {u['email']:<30} {u['role']}")
        print(f"Sample password: {doc['sample_password']}")
        return 0
    if args.cmd == "render":
        from app.ai.engine import get_engine
        from app.services.analytics import load_tenant_data
        from app.services.render_pdf import render_pdf
        from app.services.render_pptx import render_pptx
        from app.services.reports import SPECS, build_report

        if args.report_type not in SPECS:
            print(f"Unknown report type. Choose one of: {', '.join(SPECS)}", file=sys.stderr)
            return 1
        with get_sessionmaker()() as db:
            found = db.scalar(select(Tenant).where(Tenant.slug == args.tenant))
            if found is None:
                print("Unknown tenant.", file=sys.stderr)
                return 1
            report = build_report(load_tenant_data(db, found, args.as_of), args.report_type, get_engine())
        args.out.mkdir(parents=True, exist_ok=True)
        stem = args.name or args.report_type.replace("_", "-")
        for ext, payload in (("pptx", render_pptx(report)), ("pdf", render_pdf(report))):
            path = args.out / f"{stem}.{ext}"
            path.write_bytes(payload)
            print(f"Wrote {path} ({len(payload):,} bytes)")
        return 0
    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("app.main:app", host=args.host, port=args.port, proxy_headers=True)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
