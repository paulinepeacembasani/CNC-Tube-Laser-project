# docs

| Document | Use it for |
|---|---|
| `SRS_CNC_Tube_Laser_Monitoring_v1.0.docx` | What the system must do: requirements, data entities, API endpoints, open items (OI-01 to OI-23) |
| `Implementation_Plan_CNC_Tube_Laser.docx` | Facts from the KMC interview, data routes, fault models, evaluation, order of work |
| `Simulation_Plan_CNC_Tube_Laser.docx` | The simulator explained step by step |

The user guides listed in SRS 2.6 will also go here.

## Data route names

The SRS and the implementation plan label the same routes differently.

| Data | SRS | Implementation plan |
|---|---|---|
| Controller (TubePro) logs | A | R1 |
| Operator web log | B | R2 |
| CCTV state detection, if permitted | C | Conditional, no number |
| Digitised records | D | R3 |
| Time study | Section 8.1 | R4 |
| Current clamp | Out of scope | R5, optional, decision pending |

## To settle in the next SRS version

- **Current clamp.** The SRS excludes physical sensors, while the plan lists a clamp as optional. Approve it as an exception or leave it as future work.
- **Interview findings.** The SRS was written before them. Make and model, controller software and shift hours are now known (OI-01, OI-02 and OI-03 are partly answered).
- **No stack light, no controller network connection reported.** This affects CCTV detection (SRS 9.2.3) and Plan B (SRS 7.3).
- **Full and observed streams.** Both plans rely on them, but the SRS does not mention them.
- **Pierce time.** The SRS includes it in the cycle time; the two plans do not.
- **Budget.** The items do not add up to the stated subtotal (OI-22).
