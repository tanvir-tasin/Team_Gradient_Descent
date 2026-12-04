"""Command-line entry points: python -m app.cli <command>."""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.auth.users import seed_users
from app.cases.service import seed_demo_case
from app.config import get_settings
from app.core.logging_config import configure_logging
from app.db import get_engine
from app.ingest import samples, service
from app.ingest.files import read_document, read_rows
from app.ingest.history import GENERATOR_VERSION, generate_baseline
from app.ingest.validation import ROW_ENTITIES, validate_rows


def _print(value: Any) -> None:
    print(json.dumps(value, indent=2, default=str))


def cmd_load_samples(args: argparse.Namespace) -> int:
    with Session(get_engine()) as session:
        if args.if_empty and not samples.is_empty(session):
            print("Baseline already loaded; nothing to do.")
            return 0
        summary = samples.load_samples(session)
        case = seed_demo_case(session)
        summary["seeded_case"] = case.case_ref if case else None
        session.commit()
    _print(summary)
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    path = Path(args.file)
    with Session(get_engine()) as session:
        if args.entity == "dma_boundaries":
            result = service.ingest_boundaries(
                session, read_document(path), source="cli", filename=path.name
            )
        elif args.entity == "pressure_feed_status":
            result = service.ingest_pressure_feed_status(
                session, read_document(path), source="cli", filename=path.name
            )
        elif args.entity == "work_order_update":
            _print(service.apply_work_order_update(session, read_document(path), source=path.name))
            session.commit()
            return 0
        else:
            result = service.ingest_rows(
                session, args.entity, read_rows(path), source="cli", filename=path.name
            )
        session.commit()
    _print(result.as_dict())
    return 0


def cmd_run_invalid(_: argparse.Namespace) -> int:
    """Run samples/invalid_ingest.csv through normal ingest to show rejection and logging."""
    path = get_settings().data_pack_dir / "samples" / "invalid_ingest.csv"
    with Session(get_engine()) as session:
        result = service.ingest_rows(
            session, "dma_metrics", read_rows(path), source="cli", filename=path.name
        )
        session.commit()
    _print(result.as_dict())
    return 0


def cmd_extend_history(_: argparse.Namespace) -> int:
    with Session(get_engine()) as session:
        created = service.extend_history(session)
        session.commit()
    print(f"Generated {created} baseline rows.")
    return 0


def cmd_export_generated(args: argparse.Namespace) -> int:
    """Write the generated baseline to CSV straight from the starter file. Needs no database."""
    path = get_settings().data_pack_dir / "samples" / "dma_metrics.csv"
    accepted, rejected = validate_rows("dma_metrics", read_rows(path), known_dma_ids=set())
    # Without a master list every row fails the referential check; only that reason is expected.
    rows = [r.raw for r in rejected if r.reasons == ["not_in_master:dma_id"]]
    accepted, _ = validate_rows("dma_metrics", rows, {r["dma_id"] for r in rows})
    anchors: dict[str, dict[str, Any]] = {}
    for item in accepted:
        current = anchors.get(item.record["dma_id"])
        if current is None or item.record["ts"] < current["ts"]:
            anchors[item.record["dma_id"]] = item.record
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "dma_id",
        "ts",
        "metered_consumption_kl",
        "night_flow_kl_h",
        "inflow_kl",
        "data_quality_flags",
        "is_generated",
        "generator_version",
    ]
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for dma_id in sorted(anchors):
            for row in generate_baseline(dma_id, anchors[dma_id]):
                writer.writerow(
                    {
                        **row,
                        "ts": row["ts"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "data_quality_flags": "|".join(row["data_quality_flags"]),
                        "is_generated": "true",
                        "generator_version": GENERATOR_VERSION,
                    }
                )
    print(f"Wrote {out}")
    return 0


def cmd_seed_users(_: argparse.Namespace) -> int:
    with Session(get_engine()) as session:
        seeded = seed_users(session)
        session.commit()
    print("Demo users ready: " + (", ".join(seeded) or "none (no passwords set)"))
    return 0


def cmd_prepare_reporting(_: argparse.Namespace) -> int:
    """Load the stored ablation results and create the read-only database user for Grafana."""
    from psycopg import sql
    from sqlalchemy import text

    from app.models import EvaluationResult

    results = Path(__file__).parent / "evaluation" / "results" / "role_ablation.json"
    password = get_settings().grafana_db_password.get_secret_value()
    with Session(get_engine()) as session:
        if results.exists():
            session.merge(
                EvaluationResult(name="role_ablation", payload=json.loads(results.read_text()))
            )
        if password:
            connection = session.connection().connection.driver_connection
            assert connection is not None
            exists = session.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro'")
            ).scalar()
            verb = sql.SQL("ALTER ROLE" if exists else "CREATE ROLE")
            # The password is quoted by the driver; it never reaches the SQL text unescaped.
            connection.execute(
                sql.SQL("{} grafana_ro LOGIN PASSWORD {}").format(verb, sql.Literal(password))
            )
            # Only the reporting views: no report text, no notes, no accounts.
            for statement in (
                "GRANT USAGE ON SCHEMA reporting TO grafana_ro",
                "GRANT SELECT ON ALL TABLES IN SCHEMA reporting TO grafana_ro",
                "REVOKE ALL ON SCHEMA public FROM grafana_ro",
            ):
                session.execute(text(statement))
        session.commit()
    print(
        "Reporting ready"
        + ("." if password else " (no GRAFANA_DB_PASSWORD: read-only user skipped).")
    )
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    from app.scenarios import engine

    with Session(get_engine()) as session:
        try:
            _print(engine.replay(session, args.ids, reset_first=not args.no_reset))
        except engine.UnknownScenario as exc:
            print(f"Unknown scenario: {exc.args[0]}. Use a to e.", file=sys.stderr)
            return 2
    return 0


def cmd_reset(_: argparse.Namespace) -> int:
    from app.scenarios import engine

    with Session(get_engine()) as session:
        _print(engine.reset(session))
    return 0


def cmd_validate_offline(args: argparse.Namespace) -> int:
    """Compare patterns with the organizers' tags and apply the holdout file. No database."""
    from app.evaluation import validation

    result = validation.run()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "OFFLINE_VALIDATION.md").write_text(validation.render_markdown(result), encoding="utf-8")
    (out / "offline_validation.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    agree = result["tagged_agree"] + sum(r["agrees"] for r in result["holdout"])
    total = len(result["tagged_rows"]) + len(result["holdout"])
    print(f"{agree} of {total} labelled rows agree. Wrote {out / 'OFFLINE_VALIDATION.md'}")
    return 0 if agree == total else 1


def cmd_evaluate(args: argparse.Namespace) -> int:
    """Run the role ablation study and write the report. Needs no database."""
    from app.evaluation.ablation import run_all
    from app.evaluation.report import render_markdown

    configure_logging("cli", "ERROR", stream=sys.stderr)  # hundreds of scoring runs: keep quiet
    results = run_all(per_class=args.per_class, seeds=args.seeds)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "role_ablation.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    # A copy ships inside the image so the running stack can load it for Grafana.
    packaged = Path(__file__).parent / "evaluation" / "results"
    packaged.mkdir(exist_ok=True)
    (packaged / "role_ablation.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    (out / "ROLE_ABLATION.md").write_text(render_markdown(results), encoding="utf-8")
    print(f"Wrote {out / 'ROLE_ABLATION.md'} and {out / 'role_ablation.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    load = sub.add_parser("load-samples", help="Load Data_Pack/samples and extend the history")
    load.add_argument("--if-empty", action="store_true", help="Skip when data is already loaded")
    load.set_defaults(func=cmd_load_samples)

    ingest = sub.add_parser("ingest", help="Ingest one file")
    ingest.add_argument(
        "entity",
        choices=[*ROW_ENTITIES, "dma_boundaries", "pressure_feed_status", "work_order_update"],
    )
    ingest.add_argument("file")
    ingest.set_defaults(func=cmd_ingest)

    sub.add_parser("run-invalid", help="Ingest samples/invalid_ingest.csv").set_defaults(
        func=cmd_run_invalid
    )
    sub.add_parser("extend-history", help="Generate the 28-day baseline").set_defaults(
        func=cmd_extend_history
    )
    export = sub.add_parser("export-generated", help="Export generated baseline rows to CSV")
    export.add_argument("--out", required=True)
    export.set_defaults(func=cmd_export_generated)

    sub.add_parser("seed-users", help="Create the demo users from the environment").set_defaults(
        func=cmd_seed_users
    )
    sub.add_parser(
        "prepare-reporting", help="Load evaluation results and create the Grafana database user"
    ).set_defaults(func=cmd_prepare_reporting)
    replay = sub.add_parser("replay", help="Replay scenarios, e.g. 'replay b c'")
    replay.add_argument("ids", nargs="+", metavar="ID", help="a, b, c, d or e")
    replay.add_argument("--no-reset", action="store_true", help="Stack on the current state")
    replay.set_defaults(func=cmd_replay)
    sub.add_parser("reset", help="Restore the baseline").set_defaults(func=cmd_reset)

    validate = sub.add_parser("validate-offline", help="Check patterns against organizer tags")
    validate.add_argument("--out", required=True, help="Directory for the report")
    validate.set_defaults(func=cmd_validate_offline)

    evaluate = sub.add_parser("evaluate", help="Run the role ablation study")
    evaluate.add_argument("--out", required=True, help="Directory for the report")
    evaluate.add_argument("--per-class", type=int, default=300)
    evaluate.add_argument("--seeds", type=int, default=200)
    evaluate.set_defaults(func=cmd_evaluate)

    args = parser.parse_args(argv)
    # Logs go to stderr so stdout carries only the command's JSON result.
    configure_logging("cli", get_settings().log_level, stream=sys.stderr)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
