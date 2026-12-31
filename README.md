# Homunculus Hive

Optional add-on for the Windows **Homunculus Command** app with the Focus Brain AI on Maroll. This repository contains the sync client, the learning-rule experiment, tests, and the public [master snapshot](maroll.json). It does not include a game client or a complete copy of Command.

## Install

1. Close Command. Back up your existing Command and AI folders.
2. [Download the add-on](https://github.com/SolariResearch/homunculus-hive/archive/refs/heads/main.zip) and extract the ZIP. Open PowerShell inside the extracted folder.
3. With Python 3.11 or newer installed, run the following command using your own installation path.

```powershell
py install.py "C:\Games\Maroll\Homunculus Command"
```

4. Open Command, select **Hive mind**, and reload the game AI by changing maps or relogging. Keep Command open while playing. Combat tournaments additionally require the multi-type Command simulator (`tests/run.py` and `tests/sim.lua`) and Python with `lupa.lua51`. These existing local game dependencies are not distributed here. Without them the tests stop and the current tactics remain in place. The installer checks for the expected source hooks and stops if they are missing. Run it again to refresh the Python modules. To uninstall, restore the backups.

## Your choices

- **Download** is on by default. No GitHub account is needed. The app requests the public Maroll snapshot at startup and every 15 minutes. The game reads only a numeric cache, refreshed in memory about once per minute. A failed download leaves the last good copy intact. Turning downloads off clears the cache and turns sharing off.
- **Share** is off by default. Install GitHub CLI, run `gh auth login`, then opt in on the Hive mind page. Your signed-in GitHub identity will be visible. The app creates or updates a [public issue](https://github.com/SolariResearch/homunculus-hive/issues) containing numeric combat summaries. Do not enable this if you want to remain anonymous. Turning sharing off stops future updates. Close the issue to withdraw from future aggregates. Past revisions and public copies can remain accessible.
- **Local training** works without GitHub. Replays and candidate learning rules stay on your PC. Keep Command running for evaluation. This add-on never uploads game files, account IDs, character names, credentials or raw fight logs.

## How it learns

Every clean, unassisted kill supplies a monster ID, the original prediction in seconds, and the measured attack time. Summaries from before installation cannot reproduce historical fight order. After at least 96 examples, local search can grow, prune and recombine two mathematical expressions. One predicts the correction, the other decides what to remember. Both can reuse the previous correction, prediction error, memory and observed residual. Each expression can contain up to 49 tokens. Successful mutations become more likely. Existing eight-number rules still work. Command updates local corrections about every ten seconds. A generated rule changes predicted kill time by at most -20% to +35%. It cannot issue commands or change skills.

The search keeps up to 384 recent observations for evaluation. It scores each prediction before updating from the outcome. It uses relative absolute error with a one-second denominator floor, a cap of 2 and an extra 25% penalty for predicting too little time. Training excludes the last 32 observations. A candidate must improve on held-out replay, then face 32 later clean kills. It must beat both current and original rules by at least 5% plus a small margin, including a separate replay starting with empty memory, and outperform the incumbent in both halves. A later block can restore the original. These tests measure prediction accuracy on completed fights, not survival or EXP. A new rule may never qualify.

## Combat experiments

Open **Hive mind** for the current version and latest result. **Run trial** uses the active companion or the most recently reported type. Automatic testing requires a fresh report, at least 24 additional kills and 30 minutes since the previous trial. **Restore original tactics** clears the active combat adjustment and pauses new tournaments. **Resume** enables testing again. These controls leave prediction training in place.

Each generation mutates small numerical circuits that score legal plans. A circuit can use risk, missing HP, pressure on the owner, target distance, reward, pursuit, SP, recovery, Emergency Avoid or Mental Change. It can combine previous nodes into new decisions. It cannot grant a skill, change manual commands, rewrite the evaluator or execute downloaded code. The learner changes its preferred mutations, screening penalties and practice maps using results from earlier generations.

A separate simulator checks the best proposal in ten pairs across five maps and varied stats. A challenger needs 3% more EXP overall and gains on two maps. Any additional death for either player or companion in any pair, an invalid skill, or losing every kill on a productive case disqualifies it. It must repeat this on fresh terrain. Verification uses synthetic profiles and models the effects of only two Lif buffs. It cannot guarantee live benefits. All other species receive skill compatibility checks but their unique skill effects are not simulated.

The game reads accepted tactics about every ten seconds. Command keeps a local version history and restores original tactics if it sees two deaths before 20 kills in a monitored block. Keep Command running for monitoring. The local learner also retains up to 32 prediction revisions. There are no automatic source code downloads.

**Also share verified tactics** is separately optional. After the first monitored block of 20 kills, a retained circuit can accompany your public issue as a type ID and up to 64 integers. Other installations can try it as a proposal. Each installation verifies it independently. Clearing the box removes the suggestion on the next successful statistics upload. Old public copies may remain.

## Shared data

Only use this build on Maroll. Each contribution contains up to 1,200 rows. Each row holds type ID, maximum HP divided into 500 HP bands, monster ID, kills, deaths, incoming damage per second, tenths of a second per kill and clean sample count. Long-lived experience is grouped by the last reported HP band. A player with multiple companions of the same type in one band contributes the most recently saved record per monster. Use one contributing installation per GitHub account.

GitHub Actions rebuilds on issue changes and daily. Only the most recent valid open, unlocked report per account counts. Out-of-range and duplicate rows are rejected. Counts per row are capped at 500 per account. Output rows hold type, band, monster, contributor count, capped kills, capped deaths, median damage and median kill time in tenths. Counts are reports, not a live player count. Values are self-reported. Moderators can lock suspect issues. The client matches type and HP band, bounds shared estimates and reduces their influence as local evidence grows. Combat estimates never replace learned skills.

## Verify

Run `py -m unittest -v` from the extracted directory. The tests use synthetic data and temporary files. They do not upload anything.
