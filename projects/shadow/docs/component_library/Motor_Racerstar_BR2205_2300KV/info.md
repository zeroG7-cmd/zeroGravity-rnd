# Motor: Racerstar BR2205 2300KV (Racing Edition)

Source key: [DS] = compiled datasheet in this folder (Racerstar retail specs plus RCGroups bench tests, secondary source). [MEASURE] = not known yet, check on the real part. Updated 24 Nov 2026.

## Specifications
- Type: brushless outrunner, 12N14P [DS]
- Stator: 2205 (22 x 5 mm) [DS]
- KV: 2300 [DS]
- Voltage: 2S to 4S LiPo [DS]. On Shadow MK1 the ESCs limit this to 3S.
- Max continuous current: 27.6 A at 4S with a 5045 prop [DS]
- Variant on Shadow: BR2205 or BR2205S, not confirmed [MEASURE]

## Rotation (a quad needs 2 CW and 2 CCW)
- 2 x CW motors: silver/red prop nut [DS]
- 2 x CCW motors: black prop nut [DS]
- Spin direction is set by the wiring: swap any two of the three motor wires to reverse it.
- On Shadow: props 1 and 3 CCW, props 2 and 4 CW, CW/CCW on the diagonals (from the CAD blade pitch).

## Physical
- Mass: 28.0 g with leads (BR2205), 29 to 30 g (BR2205S) [DS]
- Bell diameter: 27.9 mm [DS]
- Height incl. shaft: 31.5 mm (BR2205), 33.0 mm (BR2205S) [DS]
- Shaft: M5 [DS]
- Mount: 16 x 19 mm, 4 x M3. Screws must not reach the windings. [DS]

## Thrust data (per motor, 100% throttle)
| Prop | Battery | Current | Thrust | Source |
|---|---|---|---|---|
| 5045 2-blade | 3S 11.1 V | 19.2 A | 660 g | factory [DS] |
| DALPROP T5046 3-blade | 3S 11.1 V | ~16.5 A | ~610 g | independent bench [DS] |
| 5045 2-blade | 4S 14.8 V | 27.6 A | 950 g | factory [DS] |

## On Shadow MK1
- Props: 5045 tri-blade (3-blade). The closest real data is the 3S 3-blade bench figure: ~610 g per motor, so ~2440 g for all four. This is what the sim is now calibrated to.
- Exact prop brand and model not confirmed [MEASURE]
- Yaw torque per motor: not published [MEASURE]
