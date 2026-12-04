# Battery: FCONEGY 1500mAh 3S 80C LiPo

Source key: [DS] = compiled datasheet in this folder (from FCONEGY listings, secondary source). [MEASURE] = not known yet, weigh or measure the real part. Updated 24 Nov 2026.

## Electrical
- Chemistry: LiPo, soft case [DS]
- Cells: 3S1P [DS]
- Capacity: 1500 mAh, 16.65 Wh [DS]
- Voltage: 11.1 V nominal, 12.6 V full (4.20 V/cell) [DS]
- Minimum under load: 3.3 V/cell (9.9 V). Do not go below this. [DS]
- Storage: 3.80 to 3.85 V/cell (11.4 to 11.55 V) [DS]
- Continuous discharge: 80C = 120 A (theoretical) [DS]
- Charge: 1C (1.5 A) standard, balance mode only [DS]
- Cycle life: 200 or more cycles with proper care [DS]

## Physical
- Mass: ~141 g including XT60 and balance leads [DS]. Real pack not weighed yet [MEASURE]. (The old 136 g figure was a generic estimate, now replaced.)
- Dimensions: 72.0 x 33.0 x 28.5 mm (plus or minus 2 mm) [DS]

## Connectors
- Main: XT60 female [DS]
- Balance: JST-XH 4-pin [DS]

## Integration on Shadow MK1
- Strapped under the frame, about 30 mm below it (from shadow_measurements.md)
- The heaviest single part along with the LiDAR, so it sets the centre of mass. Its fore/aft position on the strap matters: the sim needed the CoM moved 7.5 mm aft to balance.
- Flight time: not known yet. The datasheet's "3 to 5 minutes" is an estimate, not a test. Fill in once a real hover test is logged. [MEASURE]
