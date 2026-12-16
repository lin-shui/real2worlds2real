# Isaac Sim 5.1 compatibility layer

The InSpatio-R2S2R PiPER task is written for Isaac Sim 6.2 / Isaac Lab 3.0.  This directory carries the minimal
adaptation to Isaac Sim 5.1 / Isaac Lab 2.3.  The upstream checkout stays at its pinned commit
`1ff29e54c933f2ad3694410fbdd7e030be2dc695`; the patch is applied to the operator's copy.

1. `apply_inspatio_5_1.py --inspatio-root <checkout>` verifies the commit, checks the patch and applies it
   idempotently.  `--check` only tests that it can apply.
2. `inspatio_5_1.patch` changes only simulation-boundary code:
   - API renames: `.torch` tensor wrappers, `*_to_sim_index` / `set_joint_position_target_index`,
     `root_view` -> `root_physx_view`, `joint_velocity_limit` -> `velocity_limit_sim`;
   - the Lab 3.0 class-based `randomize_rigid_body_com` and RigidObject CoM shape;
   - removal of the `env.sim.physics_manager` check and of warp/torch conversions (Isaac 5.1's PhysX view returns
     torch tensors directly);
   - quaternion convention at the sim boundary: Lab 2.3 uses WXYZ while the upstream code assumes XYZW;
   - the task's `TargetCenterOfMass` term reimplemented against `ManagerTermBase`.
   - expert-role compatibility for pinocchio 2.7: its `Frame` exposes `.parent` instead of `.parentJoint` (the
     fallback is in `collect/experts/planning/kinematics.py`; the station policy path does not need this, but the
     collection/expert rollout does).
3. `prepare_workcell_5_1.py --asset-root <derived workcell>` standardizes camera primitive transform operations in
   the **derived** `robot.usdc` and updates that derived workcell's manifest hash.  Upstream assets are untouched.
4. `collect_plan_5_1.py` launches the 5.1 app and then calls InSpatio's collection planner, because that planner
   imports the task config (and therefore `pxr`) before it starts Isaac Sim.

The patch does not change task geometry, physics parameters, success predicates, instructions, or the layout
distribution.  It is a compatibility port, not a reimplementation.  The semantic quaternion conversion still needs
positive/negative judge and trajectory parity evidence on fixed seeds before claims of equivalence are made.

The SPARK spike results and the itemized API differences are in
[../../../docs/inspatio_5_1_compat_spike.md](../../../docs/inspatio_5_1_compat_spike.md).
