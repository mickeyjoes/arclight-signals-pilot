# arclight-signals-pilot

A synthetic, owner-controlled repository for the 24-hour ArcLight Signals pilot
(metadata-only monitoring). Nothing here is software: the files are short text
that the scripted activity below changes, so that the pilot observes commits,
a force push, a tag and pull requests opened, updated, closed and merged.

ArcLight reads this repository's metadata through the public GitHub REST API.
It never checks out or runs anything from it.

The activity is `.github/workflows/pilot-activity.yml`, which runs
`pilot/activity.py` hourly. It does nothing until it is started once with
`workflow_dispatch` (action `start`); it then performs the steps listed in
`pilot/activity.py` as they fall due and stops by itself 25 hours after the
start. Its progress is kept on the `pilot-state` branch, which the pilot does
not monitor.
