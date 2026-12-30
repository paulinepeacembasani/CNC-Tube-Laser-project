# data

| Folder | Contents | Committed? |
|---|---|---|
| `templates/` | Empty CSV templates that KMC records are typed into | Yes |
| `raw/` | Filled-in templates, photos and exports from KMC | **No**, confidential |
| `simulated/` | Files written by the simulator | **No**, can be regenerated from the seed |

**Used by:** `importers/` reads `raw/`. `simulator/` writes `simulated/`. `prediction/` trains on `simulated/`.

Because `raw/` is not on GitHub, keep a backup in storage that both team members can reach and KMC has agreed to.
