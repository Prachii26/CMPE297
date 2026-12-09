# MLOps artifacts

The artifacts from *Machine Learning Engineering in Action* that this project keeps, and where each one lives.

| artifact | file | produced by |
|---|---|---|
| Project scoping (problem, success criteria, non-goals, stakeholders) | [SCOPING.md](SCOPING.md) | written |
| Experiment tracking: every run, its params, metrics and artifacts | MLflow store in `mlruns/` (regenerated), exported to [mlflow_runs.csv](mlflow_runs.csv) | `python -m datapact.mlops.tracking` |
| Model registry with versions and a promotion rule | MLflow registry `datapact-detector`, mirrored in [registry.json](registry.json) | same |
| Data validation gate at pipeline entry | [data_validation_report.json](data_validation_report.json) | `python -m datapact.validate` |
| Model card | [MODEL_CARD.md](MODEL_CARD.md) | `python -m datapact.mlops.model_card` |
| Monitoring and drift design, with computed drift metrics | [MONITORING.md](MONITORING.md), [drift_report.json](drift_report.json), figure 16 | `python -m datapact.mlops.monitoring` |
| Reproducibility statement | [REPRODUCIBILITY.md](REPRODUCIBILITY.md) | written |
| Regression gate against the champion | — | `python -m datapact.mlops.gate` |
| AgentOps: the agent, its four evaluation layers, the judge holdout, the caught schema failure, tracing and cost | [AGENTOPS.md](AGENTOPS.md) | written from the committed results files |
| The full pipeline in CI, with every artifact uploaded per run | [../../../.github/workflows/datapact.yml](../../../.github/workflows/datapact.yml); passing run [48189543333](https://github.com/Prachii26/CMPE297/actions/runs/48189543333) | GitHub Actions on every push |

To browse the MLflow runs locally: `.\.venv\Scripts\mlflow.exe ui --backend-store-uri sqlite:///mlruns/mlflow.db`
