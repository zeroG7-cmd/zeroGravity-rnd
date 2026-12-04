# Sensor: Slamtec RPLIDAR A2M12 (2D laser scanner)

Source key: [OFFICIAL] = Slamtec A2M12 datasheet v1.0 in this folder (the manufacturer's own document). [MEASURE] = not known yet. Updated 24 Nov 2026.

## Performance
- Range: 0.2 to 12 m on white objects, 10 m on black [OFFICIAL]
- Sample rate: 16,000 points per second [OFFICIAL]
- Scan rate: 10 Hz typical, adjustable from 5 to 15 Hz [OFFICIAL]
- Angular resolution: 0.225 deg, so about 1600 points per turn at 10 Hz [OFFICIAL]
- Scan plane flatness: plus or minus 1.5 deg [OFFICIAL]
- Laser: 785 nm infrared, Class 1 eye-safe [OFFICIAL]

## Electrical
- Supply: 4.9 to 5.2 V. Above the max can damage the core. [OFFICIAL]
- Ripple: 50 mV max [OFFICIAL]
- Current: 450 mA typical, 600 mA max when running [OFFICIAL]
- Start-up: up to 1500 mA, with an inrush of about 2500 mA [OFFICIAL]
- Interface: TTL UART, 256000 baud, 8N1 [OFFICIAL]. Connects to the Pi through a USB adapter.

## Physical
- Mass: 190 g [OFFICIAL]
- Bottom mounting: 4 x M3, screws no longer than 4 mm or the internals get damaged [OFFICIAL]
- Dimensions: see the drawing on the datasheet's Mechanical Dimensions page (about 70 mm diameter, 41 mm tall per the old notes [MEASURE])

## On Shadow MK1
- On top, about 20 mm above the Pi + Navio2 stack
- 190 g up high raises the centre of mass, which makes the drone a little less stable in roll and pitch
- The 11 April bench test failed with a power problem. The datasheet's 1.5 A start-up current is a likely cause if it was running off a weak USB port. Not retested yet.

## Sim settings to match
- 1600 samples per turn, 10 Hz, range 0.2 to 12 m (updated in the Gazebo model on 24 Nov 2026)
