"""Tenant-scoped analytics aggregates.

Every number in this module is computed from stored tenant records. Nothing is
estimated, cached or seeded: a school with no invoices sees empty currency
buckets and a school with no attendance sees a zero rate.

Formulas and windows are deliberate:

* ``range`` uses the school timezone and an inclusive window of ``days`` days,
  so ``days=1`` means today only and ``days=30`` covers today and the previous
  29 local dates.
* ``students.active``, ``students.by_class``, ``enrollments.active``,
  ``enrollments.by_class``, ``complaints.open`` and ``fees.*.outstanding`` are
  current snapshots. ``students.new``, ``attendance.*``, ``fees.*.invoiced``,
  ``fees.*.collected``, ``complaints.created``, ``homework.*`` and
  ``messages.count`` count events inside the selected window.
* Money is grouped by currency and never summed across currencies. Outstanding
  is ``max(invoice amount - recorded payments, 0)`` per non-void invoice, while
  invoiced and collected are flows inside the window.
* Complaint overdue uses the tenant's ``complaint_sla_hours``. Resolved means
  the complaint currently has ``status='resolved'`` and was last updated inside
  the window; the schema stores no dedicated ``resolved_at`` column.
"""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import Message, SchoolClass, Student, TenantSettings
from app.modules.upgrade_models import (
    AttendanceRecord,
    Complaint,
    Enrollment,
    Homework,
    HomeworkSubmission,
    Invoice,
    Payment,
)

ANALYTICS_ROLES = ("school_admin", "principal", "accountant")
DEFAULT_SLA_HOURS = 48
ATTENDANCE_STATUSES = ("present", "late", "absent", "excused")


def _school_timezone(settings_row: TenantSettings | None):
    if settings_row is not None:
        try:
            return ZoneInfo(settings_row.timezone)
        except Exception:
            pass
    return timezone.utc


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _class_label_map(db: Session, tenant_id: str, class_ids: set[str]) -> dict[str, str]:
    if not class_ids:
        return {}
    rows = db.query(SchoolClass).filter(
        SchoolClass.tenant_id == tenant_id,
        SchoolClass.id.in_(class_ids),
    ).all()
    return {row.id: f"{row.name} · {row.section}" for row in rows}


def _attendance_block(
    db: Session, tenant_id: str, since: date, until: date
) -> dict:
    rows = (
        db.query(
            AttendanceRecord.attendance_date,
            AttendanceRecord.status,
            func.count(AttendanceRecord.id),
        )
        .filter(
            AttendanceRecord.tenant_id == tenant_id,
            AttendanceRecord.attendance_date >= since.isoformat(),
            AttendanceRecord.attendance_date <= until.isoformat(),
        )
        .group_by(AttendanceRecord.attendance_date, AttendanceRecord.status)
        .all()
    )
    by_day: dict[str, dict[str, int]] = {}
    totals = {status: 0 for status in ATTENDANCE_STATUSES}
    for day, status, count in rows:
        bucket = by_day.setdefault(
            day, {item: 0 for item in ATTENDANCE_STATUSES}
        )
        if status in bucket:
            bucket[status] += int(count or 0)
            totals[status] += int(count or 0)
    recorded = sum(totals.values())
    attended = totals["present"] + totals["late"]
    day = since
    series = []
    while day <= until:
        key = day.isoformat()
        counts = by_day.get(key, {item: 0 for item in ATTENDANCE_STATUSES})
        day_recorded = sum(counts.values())
        day_attended = counts["present"] + counts["late"]
        series.append(
            {
                "date": key,
                "recorded": day_recorded,
                "present": counts["present"],
                "late": counts["late"],
                "absent": counts["absent"],
                "excused": counts["excused"],
                "rate": round(day_attended * 100 / day_recorded, 1)
                if day_recorded
                else 0.0,
            }
        )
        day += timedelta(days=1)
    return {
        "recorded": recorded,
        **totals,
        "rate": round(attended * 100 / recorded, 1) if recorded else 0.0,
        "series": series,
    }


def _fees_block(db: Session, tenant_id: str, since: date, until: date) -> dict:
    invoices = (
        db.query(Invoice)
        .filter(Invoice.tenant_id == tenant_id, Invoice.status != "void")
        .all()
    )
    paid_totals = {}
    if invoices:
        rows = (
            db.query(Payment.invoice_id, func.sum(Payment.amount))
            .filter(
                Payment.tenant_id == tenant_id,
                Payment.invoice_id.in_([row.id for row in invoices]),
            )
            .group_by(Payment.invoice_id)
            .all()
        )
        paid_totals = {row[0]: int(row[1] or 0) for row in rows}

    buckets: dict[str, dict] = {}

    def bucket(currency: str) -> dict:
        return buckets.setdefault(
            currency or "PKR",
            {
                "currency": currency or "PKR",
                "invoiced": 0,
                "collected": 0,
                "outstanding": 0,
                "invoice_count": 0,
            },
        )

    for invoice in invoices:
        entry = bucket(invoice.currency)
        entry["outstanding"] += max(
            invoice.amount - paid_totals.get(invoice.id, 0), 0
        )
        created_on = invoice.created_at.date() if invoice.created_at else None
        if created_on and since <= created_on <= until:
            entry["invoiced"] += invoice.amount
            entry["invoice_count"] += 1

    collection_rows = (
        db.query(Payment.currency, func.sum(Payment.amount))
        .filter(
            Payment.tenant_id == tenant_id,
            func.date(Payment.paid_at) >= since.isoformat(),
            func.date(Payment.paid_at) <= until.isoformat(),
        )
        .group_by(Payment.currency)
        .all()
    )
    for currency, amount in collection_rows:
        bucket(currency)["collected"] += int(amount or 0)

    return {
        "by_currency": [
            buckets[key] for key in sorted(buckets, key=lambda item: item)
        ]
    }


def _complaints_block(
    db: Session,
    tenant_id: str,
    since: date,
    until: date,
    sla_hours: int,
) -> dict:
    rows = db.query(Complaint).filter(Complaint.tenant_id == tenant_id).all()
    now = datetime.now(timezone.utc)
    open_count = 0
    overdue = 0
    created = 0
    resolved = 0
    for row in rows:
        is_open = row.status not in ("resolved", "rejected")
        if is_open:
            open_count += 1
            created_at = _aware(row.created_at)
            if sla_hours and created_at and now - created_at > timedelta(hours=sla_hours):
                overdue += 1
        created_at = row.created_at.date() if row.created_at else None
        if created_at and since <= created_at <= until:
            created += 1
        updated_at = row.updated_at.date() if row.updated_at else None
        if (
            row.status == "resolved"
            and updated_at
            and since <= updated_at <= until
        ):
            resolved += 1
    return {
        "open": open_count,
        "overdue": overdue,
        "created": created,
        "resolved": resolved,
        "sla_hours": sla_hours,
    }


def tenant_overview(db: Session, tenant_id: str, days: int) -> dict:
    settings_row = db.query(TenantSettings).filter_by(tenant_id=tenant_id).first()
    today = datetime.now(_school_timezone(settings_row)).date()
    since = today - timedelta(days=days - 1)
    until = today

    active_students = (
        db.query(Student)
        .filter(Student.tenant_id == tenant_id, Student.status == "active")
        .all()
    )
    student_class_ids = {row.class_id for row in active_students if row.class_id}
    student_labels = _class_label_map(db, tenant_id, student_class_ids)
    student_counts: dict[str, int] = {}
    for row in active_students:
        key = row.class_id or ""
        student_counts[key] = student_counts.get(key, 0) + 1
    by_class = [
        {
            "class_id": class_id or None,
            "class_label": student_labels.get(class_id, ""),
            "count": count,
        }
        for class_id, count in student_counts.items()
    ]
    by_class.sort(key=lambda item: (-item["count"], item["class_label"]))
    new_students = (
        db.query(func.count(Student.id))
        .filter(
            Student.tenant_id == tenant_id,
            func.date(Student.created_at) >= since.isoformat(),
            func.date(Student.created_at) <= until.isoformat(),
        )
        .scalar()
        or 0
    )

    active_enrollments = (
        db.query(Enrollment)
        .filter(
            Enrollment.tenant_id == tenant_id,
            Enrollment.status == "active",
        )
        .all()
    )
    enrollment_class_ids = {row.class_id for row in active_enrollments}
    enrollment_labels = _class_label_map(db, tenant_id, enrollment_class_ids)
    enrollment_counts: dict[str, int] = {}
    for row in active_enrollments:
        enrollment_counts[row.class_id] = enrollment_counts.get(row.class_id, 0) + 1
    enrollment_by_class = [
        {
            "class_id": class_id,
            "class_label": enrollment_labels.get(class_id, ""),
            "count": count,
        }
        for class_id, count in enrollment_counts.items()
    ]
    enrollment_by_class.sort(key=lambda item: (-item["count"], item["class_label"]))

    assigned = (
        db.query(func.count(Homework.id))
        .filter(
            Homework.tenant_id == tenant_id,
            func.date(Homework.created_at) >= since.isoformat(),
            func.date(Homework.created_at) <= until.isoformat(),
        )
        .scalar()
        or 0
    )
    submissions = (
        db.query(func.count(HomeworkSubmission.id))
        .filter(
            HomeworkSubmission.tenant_id == tenant_id,
            func.date(HomeworkSubmission.submitted_at) >= since.isoformat(),
            func.date(HomeworkSubmission.submitted_at) <= until.isoformat(),
        )
        .scalar()
        or 0
    )
    graded = (
        db.query(func.count(HomeworkSubmission.id))
        .filter(
            HomeworkSubmission.tenant_id == tenant_id,
            HomeworkSubmission.graded_at.isnot(None),
            func.date(HomeworkSubmission.graded_at) >= since.isoformat(),
            func.date(HomeworkSubmission.graded_at) <= until.isoformat(),
        )
        .scalar()
        or 0
    )
    message_count = (
        db.query(func.count(Message.id))
        .filter(
            Message.tenant_id == tenant_id,
            func.date(Message.created_at) >= since.isoformat(),
            func.date(Message.created_at) <= until.isoformat(),
        )
        .scalar()
        or 0
    )

    sla_hours = (
        settings_row.complaint_sla_hours
        if settings_row and settings_row.complaint_sla_hours is not None
        else DEFAULT_SLA_HOURS
    )

    return {
        "range": {
            "days": days,
            "since": since.isoformat(),
            "until": until.isoformat(),
            "timezone": settings_row.timezone if settings_row else "UTC",
        },
        "students": {
            "active": len(active_students),
            "new": int(new_students),
            "by_class": by_class,
        },
        "attendance": _attendance_block(db, tenant_id, since, until),
        "fees": _fees_block(db, tenant_id, since, until),
        "complaints": _complaints_block(db, tenant_id, since, until, sla_hours),
        "homework": {
            "assigned": int(assigned),
            "submissions": int(submissions),
            "graded": int(graded),
        },
        "messages": {"count": int(message_count)},
        "enrollments": {
            "active": len(active_enrollments),
            "by_class": enrollment_by_class,
        },
    }
