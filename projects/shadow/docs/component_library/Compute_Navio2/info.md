# Flight controller: Emlid Navio2 (autopilot HAT for Raspberry Pi)

Source key: [DS] = compiled datasheet in this folder (from Emlid docs and the ArduPilot hardware guide, secondary source). [MEASURE] = not known yet. Updated 24 Nov 2026.

## Onboard hardware
- IMU 1: InvenSense MPU-9250 (gyro, accel, magnetometer) [DS]
- IMU 2: ST LSM9DS1 (gyro, accel, magnetometer). ArduPilot's default primary compass. [DS]
- Barometer: TE MS5611, about 10 cm resolution, own I2C bus [DS]
- GNSS: u-blox NEO-M8N (GPS, GLONASS, BeiDou, Galileo), external antenna on MCX [DS]
- RC I/O co-processor: STM32F103, makes the PWM outputs and reads PPM/S.Bus [DS]
- ADC: 6 channels [DS]

## Interfaces
- PWM outputs: 14 channels, 50 Hz up to 400+ Hz [DS]
- RC input: PPM or S.Bus [DS]
- UART (/dev/ttyAMA0), I2C, ADC, POWER ports, all DF13 connectors [DS]
- Signal lines are 3.3 V logic. 5 V on a signal pin can damage the Pi or the STM32. [DS]

## Power
- Input: 4.8 to 5.3 V. Over 5.3 V can permanently damage the Navio2 and the Pi. [DS]
- Three redundant inputs: POWER port module, servo rail BEC, Pi micro USB [DS]
- Draw: ~150 mA at 5 V, not counting the Pi [DS]

## ArduPilot battery monitor (Emlid power module)
- BATT_VOLT_PIN 2, voltage multiplier 11.3 [DS]
- BATT_CURR_PIN 3, current multiplier about 17.0, calibrate under load [DS]

## Physical
- Mass: 23 g (board only) [DS]
- Dimensions: 55 x 65 mm, Raspberry Pi HAT footprint [DS]
- With a Pi 3 Model B: about 65 to 69 g, no case [DS]

## Setup checklist (Emlid)
- Servo rail powered from one ESC BEC only [DS]
- Cover the barometer with open-cell foam (sunlight and prop wash cause altitude drift) [DS]
- GNSS antenna over a ground plane of at least 70 x 70 mm, away from ESCs and power wires [DS]
- Mount the stack on vibration dampers [DS]

## On Shadow MK1
- Stacked on the Raspberry Pi 3B via the GPIO header, inside the 3D-printed case on the top plate
- Runs ArduPilot, drives the 4 ESCs from PWM outputs 1 to 4
