# Changelog

## v0.1.0 — 2026-12-26

- Initial release: offline CSV serial audit for Bangladesh salons/parlours.
- Double-booking detection including cleanup buffer, same-customer overlap,
  outside-hours and closed-day checks, past-unresolved serials.
- Advance policy (long/high-value/repeat-no-show, loyal waiver) with
  shortfall maths and EN/BN request drafts.
- Day-before and two-hour reminder-due flags with confirm/reschedule drafts.
- Waitlist gap-fit offers, chair utilisation, historical no-show rate,
  revenue at risk, masked phones, text/JSON/CSV output and `--strict` exit.
