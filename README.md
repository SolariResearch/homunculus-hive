# Homunculus Hive

Optional add-on for the Windows **Homunculus Command** app with the Focus Brain AI on Maroll. This repository contains the sync client, the learning-rule experiment, tests, and the public [master snapshot](maroll.json). It does not include a game client or a complete copy of Command.

## Install

1. Close Command. Back up your existing Command and AI folders.
2. [Download the add-on](https://github.com/SolariResearch/homunculus-hive/archive/refs/heads/main.zip) and extract the ZIP. Open PowerShell inside the extracted folder.
3. With Python 3.11 or newer installed, run the following command using your own installation path.

```powershell
py install.py "C:\Games\Maroll\Homunculus Command"
```

4. Open Command, select **Hive mind**, and reload the game AI by changing maps or relogging. Keep Command open while playing. The installer checks for the expected source hooks and stops if they are missing. Run it again to refresh the Python modules. To uninstall, restore the backups.

## Your choices

- **Download** is on by default. No GitHub account is needed. The app requests the public Maroll snapshot at startup and every 15 minutes. The game reads only a numeric cache, refreshed in memory about once per minute. A failed download leaves the last good copy intact. Turning downloads off clears the cache and turns sharing off.
- **Share** is off by default. Install GitHub CLI, run `gh auth login`, then opt in on the Hive mind page. Your signed-in GitHub identity will be visible. The app creates or updates a [public issue](https://github.com/SolariResearch/homunculus-hive/issues) containing numeric combat summaries. Do not enable this if you want to remain anonymous. Turning sharing off stops future updates. Close the issue to withdraw from future aggregates. Past revisions and public copies can remain accessible.
- **Local training** works without GitHub. Replays and candidate learning rules stay on your PC. Keep Command running for evaluation. This add-on never uploads game files, account IDs, character names, credentials or raw fight logs.

## How it learns

Every clean, unassisted kill supplies a monster ID, the original prediction in seconds, and the measured attack time. Summaries from before installation cannot reproduce historical fight order. After at least 96 examples, local search can propose an eight-coefficient recurrence for correcting estimates. It combines the previous correction, current prediction error, previous error and their products. A generated rule changes predicted kill time by at most -20% to +35%. It cannot issue commands or change skills.

The search keeps up to 384 recent observations for evaluation. It scores each prediction before updating from the outcome. It uses relative absolute error with a one-second denominator floor, a cap of 2 and an extra 25% penalty for predicting too little time. Training excludes the last 32 observations. A candidate must improve on held-out replay, then face 32 later clean kills. It must beat both current and original rules by at least 5% plus a small margin, including a separate replay starting with empty memory, and outperform the incumbent in both halves. A later block can restore the original. These tests measure prediction accuracy on completed fights, not survival or EXP. A new rule may never qualify.

## Shared data

Only use this build on Maroll. Each contribution contains up to 1,200 rows. Each row holds type ID, maximum HP divided into 500 HP bands, monster ID, kills, deaths, incoming damage per second, tenths of a second per kill and clean sample count. Long-lived experience is grouped by the last reported HP band. A player with multiple companions of the same type in one band contributes the most recently saved record per monster. Use one contributing installation per GitHub account.

GitHub Actions rebuilds on issue changes and daily. Only the most recent valid open, unlocked report per account counts. Out-of-range and duplicate rows are rejected. Counts per row are capped at 500 per account. Output rows hold type, band, monster, contributor count, capped kills, capped deaths, median damage and median kill time in tenths. Counts are reports, not a live player count. Values are self-reported. Moderators can lock suspect issues. The client matches type and HP band, bounds shared estimates and reduces their influence as local evidence grows. Combat estimates never replace learned skills.

## Verify

Run `py -m unittest -v` from the extracted directory. The tests use synthetic data and temporary files. They do not upload anything.
