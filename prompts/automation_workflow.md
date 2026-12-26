# Automation workflow — daily serial-book audit

## Evening before (15 minutes)
1. Export tomorrow's bookings to CSV (same columns as `examples/bookings.csv`).
2. Run: `parlour-serial-guard bookings.csv --format json > audit.json`
3. Send the REMINDER_DUE day-before drafts (reply 1 confirm / 2 reschedule).
4. Send ADVANCE_MISSING / ADVANCE_SHORT drafts; when a TrxID arrives, verify
   it in your own bKash/Nagad app, then record `advance_paid_taka`.
5. Fix DOUBLE_BOOKED rows by moving one client to a WAITLIST_FIT gap or
   another beautician; message both clients before the day starts.
6. Offer WAITLIST_FIT slots with a reply deadline (e.g. 30 minutes).

## Morning of the day
1. Re-run the audit; send two-hour reminders for serials still unconfirmed.
2. Walk-ins go into the same sheet immediately — two books cause double
   booking. Check the audit again after adding a walk-in.
3. Any serial still unconfirmed 30 minutes before start: call once, then
   release the chair to the waitlist.

## End of day
1. Mark every serial completed / no_show / cancelled (clears PAST_UNRESOLVED).
2. Update `past_no_shows` and `past_visits` per client.
3. Note chair utilisation and revenue at risk; if a beautician is above 85%
   on wedding/Eid weeks, open the waitlist earlier and require advances on
   bridal packages.

## Weekly
- Review the no-show rate. If advances are driving away small-service
  clients, raise `--advance-minutes`/`--advance-price`. If long serials
  still no-show, lower them or raise `--advance-fraction`.
- In CI or a scheduler, add `--strict` so a dirty book fails loudly:
  `parlour-serial-guard bookings.csv --strict`
