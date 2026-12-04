# Assembly: Raspberry Pi 3B + Navio2 stack

Source key: [DS] = Navio2 datasheet in Compute_Navio2. [MEASURE] = not known yet. Updated 24 Nov 2026.

## Physical
- Pi 3B + Navio2 boards only: about 65 to 69 g [DS]
- With the 3D-printed case, standoffs and cables: not weighed [MEASURE]. (The old 120 to 150 g was a guess.)
- Dimensions with case: not measured [MEASURE]. The boards are 85 x 56 mm (Pi) with the 55 x 65 mm Navio2 on top.

## Mounting
- Centre of the top plate, about 40 mm above the frame (shadow_measurements.md)
- Inside a 3D-printed case
- Should sit on vibration dampers (Emlid recommendation) [DS]

## Role
- Pi: ROS 2, LiDAR, SLAM, skills
- Navio2: ArduPilot, sensors, PWM to the 4 ESCs

## Connections
- Navio2 PWM 1 to 4 -> ESC signal leads (only one ESC's red 5 V wire connected)
- LiDAR -> Pi USB (via its adapter)
- Camera -> Pi CSI ribbon
- Receiver -> Navio2 RC input
