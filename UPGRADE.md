# SupremeClippers ranking update

Copy `clipper.py` over the existing script and copy `tests/test_ranking_v2.py` into the existing tests directory. Back up the original script first. No database migration, new dependencies, or configuration changes. Preserve `.env`, `data`, and your existing configuration.

Run `python -m unittest discover -s tests -v`, then `python clipper.py discover`, `python clipper.py rank --limit 30`, and `python clipper.py shortlist --limit 10`.

Rank is a metadata score, not a prediction of content quality. Shortlist filters stale (>3 hours since last observation), old (configured lookback), title-flagged and low-view candidates (<100 views unless age <=6 hours and measured growth >=50 views/hour), and targets 60% IRL/40% gaming with a maximum of two clips per streamer. The shortlist may be smaller than requested. Thresholds are tunable using `--min-views` and `--breakout-rate`. No automatic download or publication occurs. Title heuristics are not a comprehensive content or rights check. Local rights, media and review gates are unchanged.
