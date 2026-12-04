# TR-001: Closing the agent loop in simulation

Author: Zero (Sidyfon-Nseabasi Afangide) · Status: draft · Experiment: retro · Runs: 12

## Abstract

This report covers the first closed loop for Shadow MK1, my simulated delivery drone: a typed command is turned into a goal by a local language model, a learned policy (the Mind) chooses which skill to run at each step, and every decision is saved to memory. Across 12 delivery runs between 28 November and 3 December 2026, 3 fully succeeded (both boxes delivered and a safe return home). The main failures were the payload carrier not confirming a grab, the claw missing the box, and the Mind continuing to search after finishing. The loop works end to end, but it isn't reliable yet; the next step is 10 controlled runs after the fixes (TR-002).

## 1. Introduction

Before this work, Shadow could only carry out my hand-written scripts: search, approach, grab, release and return home, run one after another. Recently I added machine learning and reinforcement learning, called the Mind, to make those hand-coded skills more robust by letting a learned policy choose which skill to run next. But the loop wasn't closed. Nothing connected what I asked Shadow to do to what the Mind decided, and nothing was remembered between flights.

Connecting a typed command to the Mind and the skills is one step closer to my goal: an AI agent for Shadow that understands what it's asked, decides how to do it, acts, and remembers what happened. Longer term I want it to handle more than deliveries, and to talk to it with my voice.

This report asks two questions. Can Shadow complete the delivery task on its own, how often does it succeed, and where does it fail? And does the full loop, from a typed command to a finished delivery, work end to end?

## 2. System description

See `lab/reports/_system/`.

## 3. Method

- Command: not stated
- Success rule: `deliver_ok >= 2 and home_ok >= 1`
- Episodes: #1, #2, #3, #4, #5, #6, #7, #8, #9, #11, #17, #18

## 4. Results

Success: 3 of 12 runs (25%).

| Run | Steps | Failed | Delivered | Home | Time (s) | Battery used | Success |
|---|---|---|---|---|---|---|---|
| #1 | 9 | 0 | 2 | yes | 218.0 | – | yes |
| #2 | 1 | 0 | 0 | yes | 35.2 | – | no |
| #3 | 6 | 3 | 0 | yes | 209.1 | – | no |
| #4 | 9 | 1 | 1 | no | 181.5 | – | no |
| #5 | 13 | 4 | 2 | no | 333.0 | – | no |
| #6 | 5 | 0 | 1 | no | 88.1 | – | no |
| #7 | 11 | 2 | 2 | no | 280.5 | – | no |
| #8 | 1 | 0 | 0 | no | 12.1 | – | no |
| #9 | 9 | 0 | 2 | yes | 194.1 | – | yes |
| #11 | 8 | 1 | 1 | yes | 197.7 | 70.6% | no |
| #17 | 0 | 0 | 0 | no | 0.5 | 0.2% | no |
| #18 | 10 | 1 | 2 | yes | 220.2 | 79.5% | yes |

![How many boxes each run delivered. Green = full success, orange = delivered some, red = delivered nothing; "home" = it landed back at home](figures/fig_outcomes.png)

![How often each kind of step worked when the Mind chose it. Green 90% or more, orange 70 to 89%, red under 70%: the shortest bar is the weakest step. Steps with no recorded result, and searches made when nothing was left to find, are left out (they are counted in the failures table)](figures/fig_by_action.png)

![Every run, decision by decision. Each square is one step the Mind chose (S search, A approach, P pickup, D deliver, H home): green worked, red failed, grey = result not recorded. Read across a row to see where that run went wrong](figures/fig_timelines.png)

![Run #18 seen from above: the blue line is where Shadow flew, each dot is where the Mind made a decision (R1, R2...), red dots are steps that failed](figures/fig_example_path.png)

![Run #18: battery left at each decision (left), and how strongly the Mind preferred its choice over the next best option (right; the closer the two lines, the less sure it was)](figures/fig_example_decisions.png)

## 5. Discussion

The loop works. Run #18 shows every part working together: the typed command became a goal, the Mind chose ten skills in a row, recovered from a failed pickup, and the whole run was saved to memory. But only 3 of the 12 runs fully succeeded, so it isn't reliable yet. Most of the failures came from three problems.

The carrier didn't confirm the attach. In 4 of the 7 failed pickups the claw was in the right place, but the payload carrier never confirmed it had taken the box, so the grab timed out. I think the attach message was only sent once and sometimes didn't arrive. I've since changed the grab to resend it up to 3 times, but that fix is tested in TR-002, not here.

The claw missed the knob. In the other 3 failed pickups the claw closed on nothing. The logs show it was about 3 cm to the side of the knob, just outside the 2.5 cm it needs. I think the approach isn't precise enough yet when the drone settles over the box.

The Mind kept searching after it had finished. In runs #5 and #7 Shadow delivered both boxes, then kept choosing to search an empty area instead of going home, and the runs never ended. I changed the training so it stops rewarding searches when there's nothing left to find. In run #18, searching scored -90 once both boxes were delivered, so I think that fix worked, but 12 runs can't prove it.

There are limits to this result. It's simulation only. It's a small number of runs, and my code changed between them (28 November to 3 December). Runs #1 to #10 were rebuilt from older logs. The boxes have no weight, so Shadow never feels the load. Only 2 runs went through the full loop from a typed command. I also found that the arm never confirms its position: when it deploys or folds it just waits and assumes it worked, so an arm problem could cause a failure without the logs showing it.

## 6. Conclusion

Shadow can now go from a typed command to a finished delivery on its own, and the full loop worked end to end in run #18. But it only completed the whole delivery task in 3 of 12 runs, so the answer to how reliable it is: not reliable yet. The main failures are the grab confirmation, the claw's precision, and what the Mind does after it fails or finishes.

## 7. Future work

- TR-002: run the same command 10 times after today's carrier fixes, same world and full battery each time, with a video of every run.
- Fix the arm so it reads its real position after deploying or folding, instead of assuming, and test it on its own.
- Train the Mind on failed pickups so it makes better choices after a failure.
- Connect the autopilot's simulated battery to Shadow's battery model, so both report the same thing.
- Start testing on the real Shadow with the Navio2.
- Give the agent jobs other than deliveries.
