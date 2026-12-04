# Sensor: Raspberry Pi camera, OmniVision OV5647 5 MP

Source key: [OFFICIAL] = OmniVision OV5647 sensor datasheet in this folder (covers the image sensor chip, not the whole camera board). [MEASURE] = not known yet. Updated 24 Nov 2026.

## Sensor (OV5647)
- Resolution: 2592 x 1944 (5 MP) [OFFICIAL]
- Optical format: 1/4 inch [OFFICIAL]
- Pixel size: 1.4 x 1.4 um [OFFICIAL]
- Shutter: rolling [OFFICIAL]
- Max frame rates: 2592 x 1944 at 15 fps, 1080p at 30 fps, 720p at 60 fps, 640 x 480 at 90 fps [OFFICIAL]

## Module
- Likely a third-party board (not an official Raspberry Pi v1.3), check the markings [MEASURE]
- Connector: 15-pin CSI ribbon to the Pi
- Board size: about 25 x 24 mm with 4 corner mounting holes [MEASURE]
- Lens: fixed or adjustable focus, field of view not known [MEASURE]
- Night vision: depends on whether it has an IR-cut filter or IR LEDs [MEASURE]
- Mass: not known [MEASURE]

## On Shadow MK1
- Front camera on the pan/tilt gimbal
- Used for FPV and future computer vision
- Bench test on 11 April passed (live stream opens; delay and display still need fixing)
