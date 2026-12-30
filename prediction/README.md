# prediction

Trains the fault models and runs them on new readings.

| Model | Answers | Method | Trained on |
|---|---|---|---|
| M1 | Is the machine behaving abnormally? | Isolation Forest | Real normal operation |
| M2 | When is a component likely to fail? | Weibull / survival analysis | Real fault history |
| M3 | Which fault, F1 to F7? | Random Forest, gradient boosting | Simulated runs, tested on real events |
| M4 | How long until the alarm? | Random Forest, gradient boosting | Simulated runs |

A simple threshold rule is the baseline the models are compared with.

**Training reads:** the observed stream and fault labels in `data/simulated/`, and real data from the database
**When live, reads:** the latest readings from the database
**Writes:** predictions and model versions to the database. `backend/` then sends the alerts

## Training, step by step

1. Generate runs with `python -m simulator batch`: a quarter normal, half with one fault, a quarter with two.
2. Read only the `observed/` files. Every two hours, look back over recent data and compute each reading's level and trend, the scrap and rework rate, and the number of events.
3. Label each of those moments from `labels/`: which faults will trip within the prediction horizon, for example 24 hours (OI-19), and the hours left.
4. Leave out moments between a trip and the end of its repair.
5. Split by run into training, validation and test sets.
6. Train M3 and M4, and compare them with the threshold rule.
7. Test again on runs made with different `--life-scale` and `--noise-scale` values, then on real KMC events.

## Two things to get right

- **Split by whole run**, never by row. Otherwise test data leaks into training.
- **Use the same features and the same reading interval in training and live.** The demo sends the detailed full stream to the database, but the models are trained on the sparser observed stream. Reduce live simulated readings to the observed interval before predicting.

**Requirements:** FR-PRED-01 to FR-PRED-08.
