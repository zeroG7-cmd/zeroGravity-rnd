# Language layer and goal check

**Language layer** (`shadow/mind/language.py`). A local model run by Ollama
(default `qwen3.5:4b`, temperature 0, thinking off) receives the command and
must answer in a fixed JSON shape: task (deliver, inspect, go_to, search,
takeoff, land, rtl, status or refuse), target, place, then (rtl, land or
stay), use (mind or script) and a reason. The model is a setting and can be
swapped without changing anything else.

**Goal check** (`shadow/mind/goal.py`). The model's goal is only a
suggestion. Plain code then:

- refuses anything off a whitelist of skills;
- requires a live simulator connection and at least 20 % battery before
  starting a flying task;
- only accepts places and objects that memory knows (delivery is currently
  limited to the orange payloads and the delivery pad);
- turns the goal into at most 8 skills, for example deliver becomes
  `mind_mission`, go_to becomes arm, take off, go_to, then the "then" step.

**Agent runner** (`scripts/shadow_agent.py`). Opens one memory episode per
command, runs each planned skill, stops at the first failed skill and
prints a short report.
