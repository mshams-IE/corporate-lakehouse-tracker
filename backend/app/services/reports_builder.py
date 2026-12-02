from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models import AuditLog, Dependency, Report, UseCase, WorkspaceMeta, new_id
from app.services.metrics import effort_totals, latest_steerco


def draft_report(db: Session, start: date, end: date) -> Report:
    cases = db.query(UseCase).all()
    deps = db.query(Dependency).filter(Dependency.status != "Closed").all()
    effort = effort_totals(db)
    lines = ["Use-case updates"]
    for c in cases:
        lines.append(f"{c.name} · {c.stage} · {c.health}" + (f"\nNext: {c.next_milestone}" if c.next_milestone else ""))
    lines.extend(["", "Dependencies"])
    for d in deps:
        lines.append(f"{d.name} — {d.next_action}")
    lines.extend(
        [
            "",
            "Resource consumption",
            f"{effort['budget']:.0f} allocated · {effort['used']:.0f} consumed · {effort['balance']:.0f} remaining.",
        ]
    )
    body = "\n".join(lines)
    r = Report(
        id=new_id(),
        name="COE weekly status",
        start=start,
        end=end,
        status="Draft",
        body=body,
        refs=[],
    )
    db.add(r)
    db.commit()
    return r


def digest_html(db: Session) -> str:
    ws = db.query(WorkspaceMeta).first()
    effort = effort_totals(db)
    baseline = latest_steerco(db)
    return f"""<html><body>
    <h1>Corporate Lakehouse weekly digest</h1>
    <p>As of {ws.as_of if ws else date.today()}</p>
    <p>Budget: {effort['budget']:.0f} · Used: {effort['used']:.0f} · Balance: {effort['balance']:.0f}</p>
    <p>Last SteerCo: {baseline.name if baseline else 'None'}</p>
    </body></html>"""