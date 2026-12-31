# Lessons from this model

- **The two rules never act.** They start the pump at 4 ft and stop it under 1 ft. The pump also has a startup depth of 2 ft and a shutoff depth of 1 ft, so it starts at 2 ft and the water never gets to 4 ft.
- **How to see it:** the deepest water at SU1 is 2.03 ft, the pump starts 244 times, and with `CONTROLS YES` under `[REPORT]` the list of control actions is empty (EPA SWMM 5.2.4).
- **To test rules,** set the pump's startup and shutoff depths to 0 first.
