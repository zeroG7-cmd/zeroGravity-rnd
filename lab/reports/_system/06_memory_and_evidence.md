# Memory, experiments and evidence

**Database**: everything goes into one SQLite file,
`lab/database/zerogravity_rnd.db`, so a task joins straight onto its flight
data.

- `simulation_runs`, `simulated_telemetry`: each simulator session and its
  telemetry at 1 Hz (position, altitude, autopilot battery, mode).
- `memory_episodes`: one row per command or skill run: what was asked,
  outcome label, start and end time, battery from Shadow's model, the
  simulator session, and the experiment it belongs to.
- `memory_steps`: one row per decision or stage: what Shadow sensed (phase,
  battery, position), what it chose (with the Q-values), what happened and
  how long it took.
- `memory_facts`: named places, rules and known objects.

**Recording vs reporting**: every run is recorded, always. An experiment
(`lab/tools/exp.py`, or the Reports & Evidence room) tags the runs made
while it is active with its id; reports are built only from tagged runs, by
`lab/tools/report.py`, with success decided by the experiment's own rule.
The outcome label in memory only means a run ended normally, not that the
task succeeded.

**Video**: each run's simulator view is recorded automatically by ffmpeg
from the virtual display, named by date and episode, and listed in the
`media` table so reports and Zero Command can link it.

**Daily log**: a digest per day of commits, files changed, runs and
experiments, built from the same sources.
