# Overview

Shadow MK1 is a small quadcopter with a two-joint arm and a claw, flown in
simulation while the real airframe is being built. The goal is a drone that
takes a short instruction in plain language ("pick up the box and come
home"), decides step by step how to carry it out, and remembers what happened.

The software is layered so that each layer only does one job:

1. **Operator text**: Zero types a command.
2. **Language layer**: a local language model turns the text into a goal
   (task, target, place, what to do after).
3. **Goal check**: plain code decides whether the goal is allowed and
   possible, and turns it into a list of skills.
4. **Mind**: for delivery and inspection jobs, a learned policy picks the
   next skill after every step instead of following a fixed script.
5. **Skills**: hand-written behaviours (take off, search, approach, grab,
   release, return home) that fly the vehicle through ArduPilot.
6. **Memory**: every command, every decision and its outcome is stored in
   SQLite next to the flight telemetry.

The language model and the Mind only ever choose; they never fly the
vehicle directly. Safety checks are in code and do not depend on either.
