# Lessons from this model

- **SWMM 5 and SWMM 6 give slightly different peaks here.** Against EPA SWMM 5.2.4, OpenSWMM 6.0.0-alpha.4 (branch `swmm6_rel`, commit 219430a) differs by more than 1 % for 4 of 19 peaks. The largest is the flow in conduit 8100: 1.068 and 1.046 cfs, or 2.0 % less.
- **The cause isn't known yet.** Of the first ten models here, this is the only one that differs by more than 1 %. Half of them give exactly the same peaks.
