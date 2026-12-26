# SPDX-License-Identifier: MIT
import json
import unittest
from datetime import datetime
from pathlib import Path

from parlour_serial_guard.core import (
    Policy, audit, load_csv, mask_phone, render_csv, render_text,
    required_advance,
)

HEADER = ("booking_id,customer_name,phone,service,staff,date,start_time,"
          "duration_min,buffer_min,price_taka,advance_paid_taka,status,"
          "channel,reminder_day_before,reminder_2h,past_no_shows,past_visits\n")
AS_OF = datetime(2027, 1, 1, 18, 0)


def run(rows, policy=None, as_of=AS_OF):
    policy = policy or Policy()
    return audit(load_csv(HEADER + rows, policy), policy, as_of)


def verdicts(report, booking_id=None):
    return [f.verdict for f in report.findings
            if booking_id is None or f.booking_id == booking_id]


class TestAdvancePolicy(unittest.TestCase):
    def test_long_serial_needs_advance(self):
        r = run("B1,A,01710000001,Bridal,Sharmin,2027-01-03,10:00,240,15,15000,0,booked,online,yes,yes,0,2\n")
        self.assertIn("ADVANCE_MISSING", verdicts(r, "B1"))
        f = [x for x in r.findings if x.verdict == "ADVANCE_MISSING"][0]
        self.assertEqual(f.advance_short_taka, 3000)  # 20% of 15000
        self.assertIn("TrxID", f.draft_en)
        self.assertTrue(f.draft_bn)

    def test_short_advance(self):
        r = run("B1,A,01710000001,Makeup,Mitu,2027-01-03,16:00,90,10,4000,200,booked,online,yes,yes,0,1\n")
        self.assertIn("ADVANCE_SHORT", verdicts(r, "B1"))
        f = [x for x in r.findings if x.verdict == "ADVANCE_SHORT"][0]
        self.assertEqual(f.advance_short_taka, 600)  # 800 required - 200 paid

    def test_small_service_no_advance(self):
        r = run("B1,A,01710000001,Threading,Mitu,2027-01-03,11:00,15,5,150,0,confirmed,walkin,yes,yes,0,1\n")
        self.assertEqual(r.findings, [])

    def test_repeat_no_show_forces_advance_on_small_service(self):
        r = run("B1,A,01710000001,Haircut,Mitu,2027-01-03,11:00,45,10,800,0,booked,phone,yes,yes,3,1\n")
        self.assertIn("ADVANCE_MISSING", verdicts(r, "B1"))

    def test_loyal_client_waiver(self):
        bookings = load_csv(HEADER +
            "B1,A,01710000001,Bridal,Sharmin,2027-01-03,10:00,240,15,15000,0,booked,online,yes,yes,0,25\n",
            Policy())
        amount, why = required_advance(bookings[0], Policy())
        self.assertEqual(amount, 0.0)
        self.assertIn("loyal", why)

    def test_advance_never_exceeds_price(self):
        bookings = load_csv(HEADER +
            "B1,A,01710000001,Long cheap,Sharmin,2027-01-03,10:00,120,10,500,0,booked,online,yes,yes,0,1\n",
            Policy())
        amount, _ = required_advance(bookings[0], Policy())
        self.assertEqual(amount, 200)  # minimum floor, below price


class TestSchedule(unittest.TestCase):
    def test_double_booking_includes_buffer(self):
        r = run(
            "B1,A,01710000001,Facial,Sharmin,2027-01-03,10:00,60,10,1800,0,confirmed,phone,yes,yes,0,1\n"
            "B2,B,01810000002,Haircut,Sharmin,2027-01-03,11:05,45,10,800,0,confirmed,phone,yes,yes,0,1\n")
        self.assertIn("DOUBLE_BOOKED", verdicts(r, "B2"))

    def test_back_to_back_after_buffer_is_fine(self):
        r = run(
            "B1,A,01710000001,Facial,Sharmin,2027-01-03,10:00,60,10,1800,0,confirmed,phone,yes,yes,0,1\n"
            "B2,B,01810000002,Haircut,Sharmin,2027-01-03,11:10,45,10,800,0,confirmed,phone,yes,yes,0,1\n")
        self.assertNotIn("DOUBLE_BOOKED", verdicts(r))

    def test_cancelled_does_not_block(self):
        r = run(
            "B1,A,01710000001,Facial,Sharmin,2027-01-03,10:00,60,10,1800,0,cancelled,phone,yes,yes,0,1\n"
            "B2,B,01810000002,Haircut,Sharmin,2027-01-03,10:30,45,10,800,0,confirmed,phone,yes,yes,0,1\n")
        self.assertNotIn("DOUBLE_BOOKED", verdicts(r))

    def test_same_customer_overlap_across_staff(self):
        r = run(
            "B1,A,01710000001,Bridal,Sharmin,2027-01-03,10:00,240,15,15000,3000,confirmed,online,yes,yes,0,1\n"
            "B2,A,+8801710000001,Mehndi,Mitu,2027-01-03,10:30,60,10,1200,0,confirmed,phone,yes,yes,0,1\n")
        self.assertIn("SAME_CUSTOMER_OVERLAP", verdicts(r, "B2"))

    def test_outside_hours_and_closed_day(self):
        policy = Policy(closed_weekdays=(5,))  # Saturday; 2027-01-02 is Saturday
        r = run("B1,A,01710000001,Facial,Mitu,2027-01-02,20:30,60,10,1800,0,confirmed,phone,yes,yes,0,1\n",
                policy=policy)
        self.assertIn("OUTSIDE_HOURS", verdicts(r, "B1"))
        self.assertIn("CLOSED_DAY", verdicts(r, "B1"))

    def test_past_unresolved(self):
        r = run("B1,A,01710000001,Facial,Mitu,2026-12-31,12:00,60,10,1800,0,booked,phone,yes,yes,0,1\n")
        self.assertIn("PAST_UNRESOLVED", verdicts(r, "B1"))

    def test_no_duration(self):
        r = run("B1,A,01710000001,Facial,Mitu,2027-01-03,12:00,0,10,1800,0,confirmed,phone,yes,yes,0,1\n")
        self.assertIn("NO_DURATION", verdicts(r, "B1"))


class TestRemindersAndWaitlist(unittest.TestCase):
    def test_day_before_reminder_due(self):
        r = run("B1,A,01710000001,Facial,Mitu,2027-01-02,12:00,60,10,1800,0,confirmed,phone,no,no,0,1\n")
        self.assertIn("REMINDER_DUE", verdicts(r, "B1"))
        f = [x for x in r.findings if x.verdict == "REMINDER_DUE"][0]
        self.assertIn("Reply 1", f.draft_en)

    def test_no_reminder_needed_far_ahead(self):
        r = run("B1,A,01710000001,Facial,Mitu,2027-01-10,12:00,60,10,1800,0,confirmed,phone,no,no,0,1\n")
        self.assertEqual(r.findings, [])

    def test_waitlist_fit(self):
        r = run(
            "B1,A,01710000001,Facial,Sharmin,2027-01-03,10:00,60,10,1800,0,confirmed,phone,yes,yes,0,1\n"
            "B2,B,01810000002,Haircut,Sharmin,2027-01-03,12:00,45,10,800,0,waitlist,phone,no,no,0,1\n")
        self.assertIn("WAITLIST_FIT", verdicts(r, "B2"))

    def test_waitlist_no_fit_when_day_full(self):
        rows = "".join(
            f"B{i},C{i},0171000000{i},Service,Sharmin,2027-01-03,{10+i}:00,55,5,1000,0,confirmed,phone,yes,yes,0,1\n"
            for i in range(1, 10))
        rows += ("B9,W,01910000009,Bridal,Sharmin,2027-01-03,10:00,240,15,15000,0,"
                 "waitlist,phone,no,no,0,1\n")
        r = run(rows)
        self.assertNotIn("WAITLIST_FIT", verdicts(r, "B9"))


class TestSummaryAndOutput(unittest.TestCase):
    def test_example_file(self):
        text = (Path(__file__).parent.parent / "examples" / "bookings.csv").read_text()
        report = audit(load_csv(text, Policy()), Policy(), AS_OF)
        v = verdicts(report)
        self.assertIn("ADVANCE_MISSING", v)       # bridal, no advance
        self.assertIn("ADVANCE_SHORT", v)         # party makeup
        self.assertIn("DOUBLE_BOOKED", v)         # facial inside hair treatment buffer
        self.assertIn("SAME_CUSTOMER_OVERLAP", v)  # Ruma bridal + mehndi
        self.assertIn("WAITLIST_FIT", v)
        self.assertEqual(report.summary["no_show_rate_pct"], 50.0)
        self.assertGreater(report.summary["revenue_at_risk_taka"], 0)
        self.assertGreater(report.summary["advance_short_taka"], 0)

    def test_phones_masked_everywhere(self):
        r = run("B1,A,01712345678,Bridal,Sharmin,2027-01-02,10:00,240,15,15000,0,booked,online,no,no,0,1\n")
        blob = render_text(r) + render_csv(r) + json.dumps(r.as_dict())
        self.assertNotIn("01712345678", blob)
        self.assertEqual(mask_phone("01712345678"), "017****78")

    def test_bad_status_rejected(self):
        with self.assertRaises(ValueError):
            load_csv(HEADER + "B1,A,0171,Facial,Mitu,2027-01-03,12:00,60,10,100,0,maybe,phone,no,no,0,1\n",
                     Policy())

    def test_bad_date_rejected(self):
        with self.assertRaises(ValueError):
            load_csv(HEADER + "B1,A,0171,Facial,Mitu,03-01-2027,12:00,60,10,100,0,booked,phone,no,no,0,1\n",
                     Policy())

    def test_utilisation(self):
        r = run("B1,A,01710000001,Facial,Mitu,2027-01-03,10:00,60,0,1800,0,confirmed,phone,yes,yes,0,1\n")
        # 60 of 660 open minutes = 9.1%
        self.assertIn(9.1, r.summary["chair_utilisation_pct"].values())


if __name__ == "__main__":
    unittest.main()
