# The Mind (decision policy)

The Mind is tabular Q-learning: a lookup table from situation to the value
of each possible move, small enough to read.

**State** (all small integers):
- phase: FIND (nothing located), LOCATED, OVER (above the target), HOLDING
  (payload in the claw);
- battery in tenths of the pack (0 to 9);
- payloads delivered this flight (0, 1, 2 or more);
- failures in a row of the current step (0, 1, 2 or more).

**Moves**: SEARCH, APPROACH, PICKUP, DELIVER, HOME. Each move is a chain of
the hand-written skills. Only moves that make sense in a phase are allowed
(for example DELIVER only when HOLDING).

**Training**: in an abstract simulator whose success rates and times are
rebuilt from real flight experience (`experience.jsonl`), so the loop is
fly, log, rebuild statistics, retrain, fly. The same `policy.py` is used by
the trainer and the live mission, so the policy sees in flight exactly what
it learned on.

**Rails that do not depend on the policy** (`mind_mission.py`): battery
below 10 % forces HOME, even mid-step; any skill's safety limit ends the
flight; at most 40 decisions, then HOME; a failed HOME ends the run as a
failure.

**Jobs** (`shadow/mind/jobs.py`): other jobs (for example inspect) are
described as data files with their own phases, moves and rewards, sharing
the same trainer and runner.
