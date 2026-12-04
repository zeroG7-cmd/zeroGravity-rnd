# Simulation platform

- **Flight controller**: ArduPilot SITL (software in the loop), the same
  autopilot firmware that will run on the real Navio2.
- **Physics and sensors**: Gazebo Harmonic, world `shadow_runway.sdf`: home
  at (0, 0) m, a 1.5 m square delivery pad at (0, -4) m, two raised pickup
  platforms, and coloured boxes (two orange payloads to deliver, a blue and
  a green box to inspect, a purple distractor). The layout is set in
  `lab/world/world_config.json`.
- **Middleware**: ROS 2 Humble with MAVROS between the skills and ArduPilot.
- **Display**: the Gazebo window runs on a virtual display (Xvfb `:99`,
  1920x1080) so it can be shown in Zero Command and recorded.
- **Frame**: positions are local metres, x east, y north, z up, from the
  launch point.
- **Battery model** (`battery_sim.py`): ArduPilot's simulated battery never
  drains, so a separate model does. 1500 mAh 3S pack; motor current from a
  bench test of the motor and propeller (16.5 A per motor at full throttle,
  scaled with throttle cubed); 1.3 A for the electronics. At empty in flight
  it switches the autopilot to LAND. Hover draws roughly 20 A by this model.
  The pack's voltage curve is a generic LiPo curve, not measured.
- **Safety limits** (`limits.py`, checked every tick by every moving skill):
  geofence 13 m from the origin, maximum altitude 6 m.
