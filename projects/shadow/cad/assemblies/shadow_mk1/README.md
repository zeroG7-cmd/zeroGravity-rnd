# Shadow MK1 assembly (export bundle)

This is the current Shadow model: folded claw arm, gimbal (pan/tilt), 4 props, LiDAR head.

- `shadow_mk1.glb`: segmented, coloured, articulated model used by the Digital Twin (joint limits in node extras).
- Visual and collision STLs live in `../../exports/meshes/` (and `collision/`), units mm in the file, URDF scales by 0.001.
- URDF: `projects/shadow/simulation/urdf/shadow.xacro` (mesh paths use `package://shadow_description/`).

Source of truth is still the Fusion design. The STEP/Fusion source for the arm, gimbal and claw is NOT in this repo yet: export the assembly here (STEP) when ready.
Masses in the URDF are CAD estimates, not scale weights.
