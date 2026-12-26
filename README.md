<p align="center"><img src="assets/banner.svg" alt="Parlour Serial Guard banner" width="100%"></p>

<h1 align="center">Parlour Serial Guard</h1>

<p align="center"><strong>No double-booked chairs. No empty bridal slots.</strong><br>
Offline serial-book audit for Bangladesh salons and parlours: double-booking,
advance policy, reminders, and waitlist fit — from the CSV you already keep.</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT">
  <img src="https://img.shields.io/github/actions/workflow/status/abusamet/parlour-serial-guard/ci.yml?branch=main" alt="CI">
  <img src="https://img.shields.io/badge/version-0.1.0-informational.svg" alt="Version 0.1.0">
  <img src="https://img.shields.io/badge/python-3.9%2B-yellow.svg" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg" alt="PRs welcome">
</p>

## Why this exists

A parlour's scarcest asset is chair time. A two-hour hair treatment held for
a client who never comes cannot be sold twice: the beautician waits, the
salary runs, and the client who wanted that slot was turned away. Three
no-shows a week can quietly cost a parlour tens of thousands of taka a month.
The fixes are well known — a day-before reminder, a small advance on long or
bridal serials (never on threading), one book for walk-ins and phone
bookings alike, and a waiting list for wedding/Eid season — but they only
work if somebody checks the book every evening. Global booking tools assume
card payments and email; they do not know bKash advances, TrxID checking, or
reply-1-to-confirm SMS habits.

Parlour Serial Guard is that evening check, as a deterministic offline tool.
It reads your booking CSV and tells the front desk exactly what to fix and
what to send — in English and Bangla drafts a human reviews and sends. It
never collects money, never touches a wallet, and never sends a message.

## Key features

- **Double-booking detection** per beautician/staff member, including the
  cleanup buffer between serials — a facial starting five minutes into the
  previous client's buffer is flagged, back-to-back after the buffer is not.
- **Same-customer overlap** across staff, with BD phone normalisation
  (`017...` and `+88017...` are the same client).
- **Advance policy engine** — long serials (default 90+ min), high-value
  serials (default Tk 2,000+), and repeat no-shows require an advance
  (default 20%, minimum Tk 200, never above the price); loyal clients with a
  clean record are waived. Shortfalls come with EN/BN request drafts that
  state the advance is deducted from the bill.
- **Reminder-due flags** — day-before (reply 1 confirm / 2 reschedule) and
  two-hour reminders, only when not already recorded as sent.
- **Waitlist fit** — a waitlisted client is matched to a real free gap for
  her beautician that fits service + buffer, with an offer draft.
- **Book hygiene** — outside-hours, closed-weekday, missing-duration, and
  past-unresolved serials (mark completed / no-show / cancelled).
- **Numbers that matter** — revenue at risk, total advance short, historical
  no-show rate, and chair utilisation per staff member per day.
- **Safe by design** — phone numbers masked in every output, sample data
  obviously fictional, zero dependencies, `--strict` exit code for
  automation, text / JSON / CSV output.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture flow" width="90%"></p>

```
bookings.csv ──▶ policy engine ──▶ audit findings ──▶ front desk (human sends)
                 advance/hours/     verdicts +          record outcome back
                 buffer rules       EN/BN drafts        into the sheet
```

## Quick start

Requires Python 3.9+. No dependencies, nothing to install from a package
index — clone and run:

```bash
git clone https://github.com/abusamet/parlour-serial-guard.git
cd parlour-serial-guard
python3 -m parlour_serial_guard examples/bookings.csv --as-of "2027-01-01 18:00"
```

Verified output on the bundled fictional example (trimmed):

```text
Parlour Serial Guard — audit as of 2027-01-01 18:00
Bookings: 9 (active 6, waitlist 1)  Findings: 11
Revenue at risk: Tk 25,650  Advance short: Tk 3,600
Historical no-show rate: 50.0% of 2 finished serials
Chair utilisation Mitu 2027-01-02: 28.8%
Chair utilisation Sharmin 2027-01-02: 68.9%

[ADVANCE_MISSING] B-101 2027-01-02 10:00 Ruma Akter (017****01) Bridal package with Sharmin — Policy requires Tk 3,000 advance (long serial (240 min); high value (Tk 15,000)); recorded Tk 0.
[DOUBLE_BOOKED] B-102 2027-01-02 13:00 Tania Rahman (018****02) Hair treatment with Sharmin — Overlaps B-101 (Bridal package 10:00-14:15 incl. buffer) for staff Sharmin.
[WAITLIST_FIT] B-107 2027-01-02 18:00 Sadia Afrin (013****07) Haircut with Sharmin — Fits a free gap for Sharmin on 2027-01-02: 15:40-21:00 (needs 55 min incl. buffer).
```

Your own book: export the same columns as `examples/bookings.csv`
(`booking_id, customer_name, phone, service, staff, date, start_time,
duration_min, buffer_min, price_taka, advance_paid_taka, status, channel,
reminder_day_before, reminder_2h, past_no_shows, past_visits`), then:

```bash
python3 -m parlour_serial_guard bookings.csv                 # text report
python3 -m parlour_serial_guard bookings.csv --format json   # for agents/scripts
python3 -m parlour_serial_guard bookings.csv --strict        # exit 1 if findings
python3 -m parlour_serial_guard bookings.csv --closed-weekdays 4 \
    --advance-minutes 120 --advance-price 3000 --advance-fraction 0.25
```

Run the tests:

```bash
python3 -m unittest discover -s tests -v   # 22 tests
```

## Agentic prompts & automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — system prompt for a
  booking-desk assistant that turns audit JSON into reviewed message drafts:
  language mirroring, advance rules, no wallet/PIN requests, no slot
  promises the audit has not verified.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) — the
  evening-before / morning / end-of-day routine, plus weekly policy tuning.

## Honest limitations

- This is an audit, not a booking system: no online booking page, no payment
  collection, no SMS/WhatsApp sending. Advances are verified by you in your
  own bKash/Nagad app and recorded in the sheet.
- Policy defaults (90 min / Tk 2,000 / 20%) are starting points from common
  Bangladesh parlour practice, not a guarantee of fewer no-shows — tune them
  against your own no-show rate.
- One row is one serial with one staff member; multi-beautician bridal
  packages should be entered as one row per beautician.
- Dates/times are naive local time (Asia/Dhaka assumed); no timezone maths.

## Roadmap

- Service catalogue file so duration/buffer/price fill in by service name.
- Per-staff working days and lunch-break windows.
- Eid/wedding-season mode: stricter advance rules inside a date range.
- Banglish draft variants alongside EN/BN.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Keep it offline, dependency-free,
and free of payment collection or message sending; fictional sample data
only, with a test for every new verdict.

## License

MIT © 2026 Abu Samet Ibna Haque — see [LICENSE](LICENSE).
