# SPDX-License-Identifier: MIT
"""Offline salon/parlour serial (appointment) audit for Bangladesh.

Reads the booking book a parlour already keeps (CSV exported from a sheet or
notebook transcription) and answers, deterministically and offline:

* Is any beautician/staff member double-booked, counting cleanup buffer?
* Which long or high-value serials are held without the advance your own
  policy requires (and how much is short)?
* Which upcoming serials still need the day-before / two-hour reminder?
* Which waitlist clients actually fit into a freed gap?
* How much chair revenue is at risk, and what is each staff member's
  utilisation for the day?

It never collects money, sends messages, or talks to a wallet. Advances are
recorded by the shop after checking the transaction ID in its own
bKash/Nagad app; this tool only audits the record.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

ACTIVE = {"booked", "confirmed"}
KNOWN_STATUSES = ACTIVE | {"cancelled", "completed", "no_show", "waitlist"}


@dataclass(frozen=True)
class Policy:
    """Shop rules. Defaults are starting points, not industry law."""

    open_time: str = "10:00"
    close_time: str = "21:00"
    advance_required_minutes: int = 90      # serials this long need an advance
    advance_required_price: float = 2000.0  # ...or this expensive
    advance_fraction: float = 0.20          # share of price to ask for
    advance_minimum: float = 200.0          # floor for a required advance
    repeat_no_show_threshold: int = 2       # past no-shows that force advance
    loyal_visit_waiver: int = 10            # past visits that waive advance
    default_buffer_minutes: int = 10        # cleanup between serials
    closed_weekdays: Tuple[int, ...] = ()   # Monday=0 .. Sunday=6


@dataclass
class Booking:
    booking_id: str
    customer_name: str
    phone: str
    service: str
    staff: str
    start: datetime
    duration_minutes: int
    buffer_minutes: int
    price_taka: float
    advance_paid_taka: float
    status: str
    channel: str = ""
    reminder_day_before: bool = False
    reminder_two_hour: bool = False
    past_no_shows: int = 0
    past_visits: int = 0

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.duration_minutes)

    @property
    def blocked_until(self) -> datetime:
        """End of service plus cleanup buffer: chair is free after this."""
        return self.end + timedelta(minutes=self.buffer_minutes)

    @property
    def phone_key(self) -> str:
        digits = re.sub(r"\D", "", self.phone or "")
        if digits.startswith("880"):
            digits = digits[3:]
        return digits.lstrip("0")


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("880"):
        digits = "0" + digits[3:]
    if len(digits) <= 4:
        return "***"
    return digits[:3] + "****" + digits[-2:]


def _num(value: str, default: float = 0.0) -> float:
    try:
        return float(str(value).replace(",", "").strip() or default)
    except ValueError:
        return default


def _yes(value: str) -> bool:
    return str(value).strip().lower() in {"yes", "y", "true", "1", "sent", "done"}


def parse_bookings(rows: Iterable[Dict[str, str]], policy: Policy) -> List[Booking]:
    bookings: List[Booking] = []
    for i, row in enumerate(rows, start=1):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        date_s = row.get("date", "")
        time_s = row.get("start_time", "") or "00:00"
        try:
            start = datetime.strptime(f"{date_s} {time_s}", "%Y-%m-%d %H:%M")
        except ValueError:
            raise ValueError(
                f"row {i}: date/start_time must be YYYY-MM-DD and HH:MM, "
                f"got {date_s!r} {time_s!r}"
            )
        status = (row.get("status") or "booked").lower().replace(" ", "_").replace("-", "_")
        if status not in KNOWN_STATUSES:
            raise ValueError(f"row {i}: unknown status {status!r}")
        buffer_raw = row.get("buffer_min", "")
        bookings.append(
            Booking(
                booking_id=row.get("booking_id") or f"row-{i}",
                customer_name=row.get("customer_name", ""),
                phone=row.get("phone", ""),
                service=row.get("service", ""),
                staff=row.get("staff", "") or "unassigned",
                start=start,
                duration_minutes=int(_num(row.get("duration_min", ""), 0)),
                buffer_minutes=int(_num(buffer_raw, policy.default_buffer_minutes))
                if buffer_raw != ""
                else policy.default_buffer_minutes,
                price_taka=_num(row.get("price_taka", "")),
                advance_paid_taka=_num(row.get("advance_paid_taka", "")),
                status=status,
                channel=row.get("channel", "").lower(),
                reminder_day_before=_yes(row.get("reminder_day_before", "")),
                reminder_two_hour=_yes(row.get("reminder_2h", "")),
                past_no_shows=int(_num(row.get("past_no_shows", ""))),
                past_visits=int(_num(row.get("past_visits", ""))),
            )
        )
    return bookings


def required_advance(b: Booking, policy: Policy) -> Tuple[float, str]:
    """Advance your policy requires for this serial, and why ('' if none)."""
    reasons: List[str] = []
    if b.duration_minutes >= policy.advance_required_minutes:
        reasons.append(f"long serial ({b.duration_minutes} min)")
    if b.price_taka >= policy.advance_required_price:
        reasons.append(f"high value (Tk {b.price_taka:,.0f})")
    if b.past_no_shows >= policy.repeat_no_show_threshold:
        reasons.append(f"{b.past_no_shows} past no-shows")
    if not reasons:
        return 0.0, ""
    if b.past_visits >= policy.loyal_visit_waiver and b.past_no_shows == 0:
        return 0.0, "waived for loyal client"
    amount = max(policy.advance_minimum, round(b.price_taka * policy.advance_fraction))
    return min(amount, b.price_taka) if b.price_taka else amount, "; ".join(reasons)


@dataclass
class Finding:
    booking_id: str
    verdict: str
    detail: str
    customer_name: str = ""
    phone_masked: str = ""
    service: str = ""
    staff: str = ""
    start: str = ""
    price_taka: float = 0.0
    advance_short_taka: float = 0.0
    draft_en: str = ""
    draft_bn: str = ""

    def as_dict(self) -> Dict[str, object]:
        return dict(self.__dict__)


@dataclass
class Report:
    as_of: str
    findings: List[Finding] = field(default_factory=list)
    summary: Dict[str, object] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, object]:
        return {
            "as_of": self.as_of,
            "summary": self.summary,
            "findings": [f.as_dict() for f in self.findings],
        }


def _hhmm(s: str) -> Tuple[int, int]:
    h, m = s.split(":")
    return int(h), int(m)


def _overlaps(a: Booking, b: Booking) -> bool:
    return a.start < b.blocked_until and b.start < a.blocked_until


def audit(bookings: Sequence[Booking], policy: Policy, as_of: datetime) -> Report:
    findings: List[Finding] = []
    active = [b for b in bookings if b.status in ACTIVE]
    waitlist = [b for b in bookings if b.status == "waitlist"]

    def add(b: Booking, verdict: str, detail: str, short: float = 0.0,
            draft_en: str = "", draft_bn: str = "") -> None:
        findings.append(Finding(
            booking_id=b.booking_id, verdict=verdict, detail=detail,
            customer_name=b.customer_name, phone_masked=mask_phone(b.phone),
            service=b.service, staff=b.staff,
            start=b.start.strftime("%Y-%m-%d %H:%M"),
            price_taka=b.price_taka, advance_short_taka=short,
            draft_en=draft_en, draft_bn=draft_bn,
        ))

    open_h, open_m = _hhmm(policy.open_time)
    close_h, close_m = _hhmm(policy.close_time)

    for b in active:
        day_open = b.start.replace(hour=open_h, minute=open_m)
        day_close = b.start.replace(hour=close_h, minute=close_m)
        if b.start.weekday() in policy.closed_weekdays:
            add(b, "CLOSED_DAY", "Serial is booked on a closed weekday.")
        if b.start < day_open or b.end > day_close:
            add(b, "OUTSIDE_HOURS",
                f"Runs {b.start:%H:%M}-{b.end:%H:%M}, outside "
                f"{policy.open_time}-{policy.close_time}.")
        if b.duration_minutes <= 0:
            add(b, "NO_DURATION", "Duration is missing; chair time cannot be held safely.")
        if b.start < as_of:
            add(b, "PAST_UNRESOLVED",
                "Start time has passed but status is still "
                f"{b.status}; mark completed/no_show/cancelled.")
        req, why = required_advance(b, policy)
        if req > 0 and b.advance_paid_taka < req:
            short = req - b.advance_paid_taka
            verdict = "ADVANCE_MISSING" if b.advance_paid_taka == 0 else "ADVANCE_SHORT"
            add(b, verdict,
                f"Policy requires Tk {req:,.0f} advance ({why}); "
                f"recorded Tk {b.advance_paid_taka:,.0f}.",
                short=short,
                draft_en=(f"Assalamu alaikum {b.customer_name}, to hold your "
                          f"{b.service} serial on {b.start:%d %b at %H:%M}, please send "
                          f"Tk {short:,.0f} advance by bKash/Nagad and share the TrxID. "
                          "It will be deducted from your bill."),
                draft_bn=(f"আসসালামু আলাইকুম {b.customer_name}, {b.start:%d %b %H:%M}-এ "
                          f"{b.service}-এর সিরিয়ালটি রাখতে অনুগ্রহ করে "
                          f"{short:,.0f} টাকা অগ্রিম বিকাশ/নগদে পাঠিয়ে TrxID জানান। "
                          "টাকাটি বিল থেকে বাদ যাবে।"))
        # Reminders: day-before inside 24h, two-hour inside 2h.
        until = b.start - as_of
        if timedelta(0) < until <= timedelta(hours=24) and not b.reminder_day_before:
            add(b, "REMINDER_DUE",
                "Starts within 24 hours and no day-before reminder is recorded.",
                draft_en=(f"Assalamu alaikum {b.customer_name}, your {b.service} "
                          f"appointment is {b.start:%d %b at %H:%M}. Reply 1 to confirm, "
                          "2 to reschedule."),
                draft_bn=(f"আসসালামু আলাইকুম {b.customer_name}, আগামীকাল "
                          f"{b.start:%H:%M}-এ আপনার {b.service} অ্যাপয়েন্টমেন্ট। "
                          "আসলে ১, সময় বদলাতে ২ লিখে রিপ্লাই দিন।"))
        elif timedelta(0) < until <= timedelta(hours=2) and not b.reminder_two_hour:
            add(b, "REMINDER_DUE",
                "Starts within 2 hours and no two-hour reminder is recorded.")

    # Double-booking per staff member, buffer included.
    by_staff: Dict[str, List[Booking]] = {}
    for b in active:
        by_staff.setdefault(b.staff.lower(), []).append(b)
    double_booked_ids = set()
    for staff_bookings in by_staff.values():
        ordered = sorted(staff_bookings, key=lambda x: x.start)
        for i, a in enumerate(ordered):
            for other in ordered[i + 1:]:
                if other.start >= a.blocked_until:
                    break
                if _overlaps(a, other):
                    double_booked_ids.add(a.booking_id)
                    double_booked_ids.add(other.booking_id)
                    add(other, "DOUBLE_BOOKED",
                        f"Overlaps {a.booking_id} ({a.service} "
                        f"{a.start:%H:%M}-{a.blocked_until:%H:%M} incl. buffer) "
                        f"for staff {other.staff}.")

    # Same customer holding overlapping serials with different staff.
    by_phone: Dict[str, List[Booking]] = {}
    for b in active:
        if b.phone_key:
            by_phone.setdefault(b.phone_key, []).append(b)
    for same in by_phone.values():
        ordered = sorted(same, key=lambda x: x.start)
        for i, a in enumerate(ordered):
            for other in ordered[i + 1:]:
                if other.start >= a.end:
                    break
                if other.staff.lower() != a.staff.lower():
                    add(other, "SAME_CUSTOMER_OVERLAP",
                        f"Same phone also holds {a.booking_id} "
                        f"({a.start:%H:%M}-{a.end:%H:%M}) with {a.staff}.")

    # Waitlist fit: a waitlist serial that fits a real gap for its staff.
    open_minutes = (close_h * 60 + close_m) - (open_h * 60 + open_m)
    for w in waitlist:
        if w.duration_minutes <= 0:
            continue
        day = w.start.date()
        busy = sorted(
            (b for b in active
             if b.staff.lower() == w.staff.lower() and b.start.date() == day),
            key=lambda x: x.start,
        )
        cursor = w.start.replace(hour=open_h, minute=open_m)
        day_close = w.start.replace(hour=close_h, minute=close_m)
        gaps: List[Tuple[datetime, datetime]] = []
        for b in busy:
            if b.start > cursor:
                gaps.append((cursor, b.start))
            cursor = max(cursor, b.blocked_until)
        if cursor < day_close:
            gaps.append((cursor, day_close))
        need = w.duration_minutes + w.buffer_minutes
        fit = next((g for g in gaps
                    if (g[1] - g[0]).total_seconds() / 60 >= need
                    and g[1] > as_of), None)
        if fit:
            offer_at = min(max(fit[0], as_of, w.start),
                           fit[1] - timedelta(minutes=need))
            add(w, "WAITLIST_FIT",
                f"Fits a free gap for {w.staff} on {day}: "
                f"{fit[0]:%H:%M}-{fit[1]:%H:%M} (needs {need} min incl. buffer).",
                draft_en=(f"Assalamu alaikum {w.customer_name}, a slot opened for "
                          f"{w.service} on {day} around {offer_at:%H:%M}. "
                          "Please reply to confirm."),
                draft_bn=(f"আসসালামু আলাইকুম {w.customer_name}, {day} "
                          f"{offer_at:%H:%M} নাগাদ {w.service}-এর একটি স্লট খালি হয়েছে। "
                          "নিশ্চিত করতে রিপ্লাই দিন।"))

    # Summaries.
    verdict_counts: Dict[str, int] = {}
    for f in findings:
        verdict_counts[f.verdict] = verdict_counts.get(f.verdict, 0) + 1
    flagged_ids = {f.booking_id for f in findings}
    at_risk = sum(b.price_taka for b in active
                  if b.booking_id in flagged_ids and b.start >= as_of)
    advance_short_total = sum(f.advance_short_taka for f in findings)
    history = [b for b in bookings if b.status in {"completed", "no_show"}]
    no_shows = sum(1 for b in history if b.status == "no_show")
    utilisation: Dict[str, float] = {}
    for staff_key, staff_bookings in by_staff.items():
        per_day: Dict[str, int] = {}
        for b in staff_bookings:
            per_day[str(b.start.date())] = per_day.get(str(b.start.date()), 0) \
                + b.duration_minutes + b.buffer_minutes
        for day, minutes in per_day.items():
            if open_minutes > 0:
                utilisation[f"{staff_bookings[0].staff} {day}"] = round(
                    100.0 * minutes / open_minutes, 1)
    summary: Dict[str, object] = {
        "bookings_total": len(bookings),
        "active": len(active),
        "waitlist": len(waitlist),
        "findings": len(findings),
        "verdicts": dict(sorted(verdict_counts.items())),
        "double_booked": len(double_booked_ids),
        "revenue_at_risk_taka": at_risk,
        "advance_short_taka": advance_short_total,
        "history_completed_or_no_show": len(history),
        "no_show_rate_pct": round(100.0 * no_shows / len(history), 1) if history else None,
        "chair_utilisation_pct": dict(sorted(utilisation.items())),
    }
    findings.sort(key=lambda f: (f.start, f.booking_id, f.verdict))
    return Report(as_of=as_of.strftime("%Y-%m-%d %H:%M"), findings=findings,
                  summary=summary)


def load_csv(text: str, policy: Policy) -> List[Booking]:
    return parse_bookings(csv.DictReader(io.StringIO(text)), policy)


def render_text(report: Report) -> str:
    s = report.summary
    lines = [
        f"Parlour Serial Guard — audit as of {report.as_of}",
        f"Bookings: {s['bookings_total']} (active {s['active']}, "
        f"waitlist {s['waitlist']})  Findings: {s['findings']}",
        f"Revenue at risk: Tk {s['revenue_at_risk_taka']:,.0f}  "
        f"Advance short: Tk {s['advance_short_taka']:,.0f}",
    ]
    if s["no_show_rate_pct"] is not None:
        lines.append(f"Historical no-show rate: {s['no_show_rate_pct']}% "
                     f"of {s['history_completed_or_no_show']} finished serials")
    for who, pct in s["chair_utilisation_pct"].items():  # type: ignore[union-attr]
        lines.append(f"Chair utilisation {who}: {pct}%")
    lines.append("")
    if not report.findings:
        lines.append("No problems found. The serial book is clean.")
    for f in report.findings:
        lines.append(f"[{f.verdict}] {f.booking_id} {f.start} {f.customer_name} "
                     f"({f.phone_masked}) {f.service} with {f.staff} — {f.detail}")
        if f.draft_en:
            lines.append(f"  EN draft: {f.draft_en}")
        if f.draft_bn:
            lines.append(f"  BN draft: {f.draft_bn}")
    return "\n".join(lines) + "\n"


def render_csv(report: Report) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["booking_id", "verdict", "start", "customer_name",
                     "phone_masked", "service", "staff", "price_taka",
                     "advance_short_taka", "detail"])
    for f in report.findings:
        writer.writerow([f.booking_id, f.verdict, f.start, f.customer_name,
                         f.phone_masked, f.service, f.staff, f.price_taka,
                         f.advance_short_taka, f.detail])
    return out.getvalue()
