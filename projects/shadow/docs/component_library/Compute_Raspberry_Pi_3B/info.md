# Companion computer: Raspberry Pi 3 Model B

Source key: [OFFICIAL] = Raspberry Pi Ltd document. [MEASURE] = not known yet. Updated 24 Nov 2026.

NOTE: the PDF in this folder is the Pi 3 Model **B+** product brief, not the Model B. The B+ is a different board (1.4 GHz, 5 GHz Wi-Fi, Bluetooth 4.2). The official Model B brief is linked in the sources file. The specs below are for the Model B, so check which board is actually on Shadow [MEASURE].

## Specifications (Model B)
- CPU: Broadcom BCM2837, quad-core Cortex-A53, 1.2 GHz [Model B brief, linked in the sources file, PDF not in this folder]
- RAM: 1 GB [OFFICIAL]
- Wi-Fi: 2.4 GHz 802.11n, Bluetooth 4.1 [Model B brief, linked in the sources file, PDF not in this folder]
- USB: 4 x USB 2.0 [OFFICIAL]
- Camera: MIPI CSI port [OFFICIAL]
- GPIO: 40-pin header [OFFICIAL]
- Same board footprint as the Pi 3B+ and Pi 2B [OFFICIAL, B+ brief]

## Power
- 5 V, 2.5 A supply recommended, via micro USB or the GPIO header [OFFICIAL]
- On Shadow it is powered through the Navio2 (which must stay at 4.8 to 5.3 V)

## Physical
- Dimensions: 85 x 56 mm board [OFFICIAL]
- Mass on its own: not in either brief [MEASURE]. With the Navio2 the pair is about 65 to 69 g without a case (Navio2 datasheet).

## On Shadow MK1
- Runs ROS 2 and the high-level code (LiDAR processing, SLAM, skills)
- Navio2 stacked on top via the GPIO header
- The Pi 3B is weak for onboard vision. That is why a Jetson is planned for later builds.
