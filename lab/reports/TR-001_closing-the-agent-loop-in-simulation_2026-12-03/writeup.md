<!-- Your sections. Write under each heading; leave the comment lines, they
     are hints and never show in the report. Rebuilding never changes this file. -->

# Abstract
<!-- Write this last. 4 to 6 sentences: what you tested, how, the main result
     (the number from Results), and what it means. -->
This report covers the first closed loop for Shadow MK1, my simulated delivery drone: a typed command is turned into a goal by a local language model, a learned policy (the Mind) chooses which skill to run at each step, and every decision is saved to memory. Across 12 delivery runs between 28 November and 3 December 2026, 3 fully succeeded (both boxes delivered and a safe return home). The main failures were the payload carrier not confirming a grab, the claw missing the box, and the Mind continuing to search after finishing. The loop works end to end, but it isn't reliable yet; the next step is 10 controlled runs after the fixes (TR-002).

# Introduction
<!-- Why this experiment: the problem, what existed before, and the question.
     Your spec's goal and hypothesis are shown next to this as a starting point. -->
Before this work, Shadow could only carry out my hand-written scripts: search, approach, grab, release and return home, run one after another. Recently I added machine learning and reinforcement learning, called the Mind, to make those hand-coded skills more robust by letting a learned policy choose which skill to run next. But the loop wasn't closed. Nothing connected what I asked Shadow to do to what the Mind decided, and nothing was remembered between flights.

Connecting a typed command to the Mind and the skills is one step closer to my goal: an AI agent for Shadow that understands what it's asked, decides how to do it, acts, and remembers what happened. Longer term I want it to handle more than deliveries, and to talk to it with my voice.

This report asks two questions. Can Shadow complete the delivery task on its own, how often does it succeed, and where does it fail? And does the full loop, from a typed command to a finished delivery, work end to end?

# Discussion
<!-- Why the results came out like this. Go through the failures (listed for you
     in the report), what you think caused each, what limits the result
     (small sample, simulation only, code changed between runs). -->
The loop works. Run #18 shows every part working together: the typed command became a goal, the Mind chose ten skills in a row, recovered from a failed pickup, and the whole run was saved to memory. But only 3 of the 12 runs fully succeeded, so it isn't reliable yet. Most of the failures came from three problems.

The carrier didn't confirm the attach. In 4 of the 7 failed pickups the claw was in the right place, but the payload carrier never confirmed it had taken the box, so the grab timed out. I think the attach message was only sent once and sometimes didn't arrive. I've since changed the grab to resend it up to 3 times, but that fix is tested in TR-002, not here.

The claw missed the knob. In the other 3 failed pickups the claw closed on nothing. The logs show it was about 3 cm to the side of the knob, just outside the 2.5 cm it needs. I think the approach isn't precise enough yet when the drone settles over the box.

The Mind kept searching after it had finished. In runs #5 and #7 Shadow delivered both boxes, then kept choosing to search an empty area instead of going home, and the runs never ended. I changed the training so it stops rewarding searches when there's nothing left to find. In run #18, searching scored -90 once both boxes were delivered, so I think that fix worked, but 12 runs can't prove it.

There are limits to this result. It's simulation only. It's a small number of runs, and my code changed between them (28 November to 3 December). Runs #1 to #10 were rebuilt from older logs. The boxes have no weight, so Shadow never feels the load. Only 2 runs went through the full loop from a typed command. I also found that the arm never confirms its position: when it deploys or folds it just waits and assumes it worked, so an arm problem could cause a failure without the logs showing it.

# Conclusion
<!-- 2 to 4 sentences. Answer the question from the Introduction. -->
Shadow can now go from a typed command to a finished delivery on its own, and the full loop worked end to end in run #18. But it only completed the whole delivery task in 3 of 12 runs, so the answer to how reliable it is: not reliable yet. The main failures are the grab confirmation, the claw's precision, and what the Mind does after it fails or finishes.

# Future work
<!-- What you'll do next because of this, as a short list. -->
- TR-002: run the same command 10 times after today's carrier fixes, same world and full battery each time, with a video of every run.
- Fix the arm so it reads its real position after deploying or folding, instead of assuming, and test it on its own.
- Train the Mind on failed pickups so it makes better choices after a failure.
- Connect the autopilot's simulated battery to Shadow's battery model, so both report the same thing.
- Start testing on the real Shadow with the Navio2.
- Give the agent jobs other than deliveries.
