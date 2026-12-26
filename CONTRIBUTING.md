# Contributing

Thanks for helping parlours and salons lose fewer chair-hours.

1. Open an issue describing the booking-book problem first.
2. Keep the tool offline and dependency-free (Python standard library only).
3. Never add payment collection, wallet login, or message sending — the shop
   checks advances and sends drafts itself.
4. Add a unit test for every new verdict or policy rule, using obviously
   fictional sample data.
5. Run `python -m unittest discover -s tests -v` before opening a PR.
