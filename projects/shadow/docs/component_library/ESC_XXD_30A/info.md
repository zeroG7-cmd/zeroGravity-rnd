# ESC: XXD 30A (HW30A series) with XT60

Source key: [DS] = compiled datasheet in this folder (Hobbywing HW30A reference plus distributor specs, secondary source). [MEASURE] = not known yet, check on the real part. Updated 24 Nov 2026.

## Specifications
- Type: sensorless brushless ESC, one per motor (4 on Shadow) [DS]
- Current: 30 A continuous, 40 A burst (10 seconds max, with airflow) [DS]
- Battery: 2S to 3S LiPo only, 12.6 V max. NOT rated for 4S. [DS]
- BEC: linear 5 V / 2 A on the red wire of the signal plug [DS]
- Signal: standard analog PWM, 1000 to 2000 us, 50 Hz up to about 400 Hz. No DShot. (The old info.md said DShot, which was wrong.) [DS]
- Max RPM: 35,000 for a 12-pole motor [DS]. The BR2205 is 14-pole, so its limit is a bit lower.

## Protection and defaults
- Arming: throttle must sit at minimum (1050 us or less) for 1 second before the motor will spin [DS]
- Low-voltage cutoff: medium, about 3.0 V/cell, reduces power gradually [DS]
- Signal loss: cuts the motor if PWM is lost for more than 1 second [DS]
- Over-temperature: reduces power above about 110 C [DS]
- Brake: off by default [DS]
- Timing: low/auto by default [DS]

## Physical
- Mass: ~25 to 28 g each with sleeve, XT60 and signal lead [DS]. (The old 7 g was a generic estimate.) Not weighed yet [MEASURE]
- Dimensions: ~45 x 24 x 11 mm [DS]

## Connections
- Input: XT60 male [DS]
- Motor: 3.5 mm bullet plugs [DS]
- Signal plug: white/orange = PWM, red = +5 V BEC out, brown/black = ground [DS]

## Setting up with the Navio2 and ArduPilot
- SAFETY: cover or remove the red 5 V wire on at least 3 of the 4 ESC signal plugs. Emlid says power the servo rail from one BEC only. Otherwise the BECs fight each other through the Navio2. [DS]
- ArduPilot: MOT_PWM_TYPE = 0 (Normal PWM), MOT_PWM_MIN = 1000, MOT_PWM_MAX = 2000, then calibrate the ESC endpoints before the first flight. [DS]
- The 2S/3S limit means MK1 stays on 3S unless the ESCs are replaced.
