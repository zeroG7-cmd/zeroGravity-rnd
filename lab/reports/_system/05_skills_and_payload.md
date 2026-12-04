# Skills, arm and payload carrier

**Skills** (`shadow/skills/`): each is a small class that runs one
behaviour against the live simulator and returns pass or fail with a reason:
arm, takeoff, go_to, search (lawnmower sweep with the camera detector and an
object map), approach_target, deploy and fold the arm, claw_grab, release,
rtl and others. `run_skill.py` runs one skill from the command line and
records the result.

**Perception**: a YOLO detector on the simulated nose camera labels the
coloured boxes; search keeps a map of where each object was seen, and a
long-term memory of objects survives a reset.

**Grabbing**: claw_grab only closes when the claw is within 2.5 cm sideways
and 3 cm vertically of the payload's knob, checked against the true
positions from Gazebo.

**Payload carrier** (`scripts/payload_carrier.py`): a physics joint between
drone and payload made the drone flip, so there is none. Payloads have
gravity switched off; on attach the payload is moved to its place under the
claw about 50 times a second; on detach it is set down 3 mm above whatever is
below it and pinned there. The listener and the mover are two separate
processes, because in one process they starved each other.

Honest limits of this approach: the payload's mass is not felt by the
drone, and it cannot be knocked off.
