# Release notes

## 2.0.0 (2027-01-01)

The app now works from credit check to final repayment, with a scoring model trained on real
borrowers. It is still a demo: customer histories are made up and no money moves.

### New

- **Checkout:** enter a phone number and amount to get a decision with a score, credit limit,
  dated repayment plan, and the factors that moved the score.
- **Repayments:** start a plan from an approved offer, mark instalments paid, and see what is
  overdue.
- **Decisions, Insights and Model:** searchable history, trends over 7, 30 or 90 days, and
  the model's test results. Every screen works on phones and in dark mode.
- **Saved activity:** decisions and repayment plans are kept in SQLite, so they survive a restart.
- **One-command start:** `./start.sh --demo` installs, trains, builds and runs everything.
- **Optional access key:** set `BNPL_API_KEY` to require a key on everything except `/health`.
- **Demo notice** on every screen.

### Improved

- **Scoring model:** trained on the public Give Me Some Credit data instead of synthetic data.
  On 29,879 borrowers held out from training, AUC rose from 0.824 to 0.860.
- **Speed:** with 20 credit checks running at once, the slowest 1% take about 60 ms, under the
  100 ms target. At 40 at once, one server process misses the target.

### Changed lending rules

- Anyone with more than a 20% estimated chance of default is declined (a score below 620).
- Customers with an overdue instalment are declined.
- Money still owed comes off the available limit.
- Offers expire after 24 hours.

### Fixed

- The same phone number written as `+91…`, `0…` or plain digits counted as three customers.
- Scores from 620 to 649 were shown as high risk in the dashboard.

### Upgrading

- The score scale changed. Scores now follow the odds of default, so do not compare them with
  scores from the earlier version.
- The wording of `reason` in `POST /score` changed. Existing fields are kept and new ones added.
- Browser requests are accepted only from localhost unless you set `BNPL_CORS_ORIGINS`.

### Known limits

- Customer histories are generated from the phone number. No credit bureau is contacted.
- The training data covers US borrowers. Rupee incomes are divided by 15 to match it, which is
  an assumption.
- Do not use it to approve or decline real people.
