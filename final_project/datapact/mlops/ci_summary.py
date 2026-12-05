"""Markdown summary of a pipeline run, for the GitHub Actions job page ($GITHUB_STEP_SUMMARY).

    python -m datapact.mlops.ci_summary >> $GITHUB_STEP_SUMMARY
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(rel):
    p = ROOT / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main() -> None:
    m = _load("results/metrics.json")
    v = _load("docs/mlops/data_validation_report.json")
    reg = _load("docs/mlops/registry.json")
    ae = _load("results/auto_eval.json")
    print("## DataPact pipeline run\n")
    if v:
        print(f"**Data validation:** {'passed' if v['passed'] else 'FAILED'} ({v['n_checks']} checks)\n")
    if m:
        h = m["held_out"]["hgb"]
        champ = reg["champion"]["held_out_pr_auc"] if reg else None
        print(f"**Held-out PR-AUC (HGB):** {h['pr_auc']:.4f}"
              + (f" vs champion {champ:.4f} -> {'OK' if h['pr_auc'] >= champ - 0.005 else 'REGRESSION'}" if champ else "")
              + f"  \nRandom-scorer baseline: {m['positive_rate']['test']:.3f}\n")
        print("| approach | PR-AUC | ROC-AUC | precision | recall | F1 |\n|---|---|---|---|---|---|")
        for a in ("hgb", "mlp", "logreg", "rules", "stats", "iforest"):
            x = m["held_out"][a]
            print(f"| {a} | {x['pr_auc']:.3f} | {x['roc_auc']:.3f} | {x['precision']:.3f} | {x['recall']:.3f} | {x['f1']:.3f} |")
        print("\n**Weakest defect types (HGB, PR-AUC vs clean):** " + ", ".join(
            f"{t.replace('_', ' ')} {d['pr_auc']:.2f}" for t, d in
            sorted(h["pr_auc_by_type"].items(), key=lambda kv: kv[1]["pr_auc"])[:3]))
        print(f"\n**Training time:** {m['timings_seconds']['train_and_tune_total']} s")
    if ae:
        o = ae["layer2_contract"]["offline"]["overall"]
        print("\n**Contract vs model (held-out column-batches):**\n\n| detector | precision | recall | false alarms |\n|---|---|---|---|")
        for k in ("model", "contract", "model_or_contract", "model_and_contract"):
            print(f"| {k} | {o[k]['precision']:.3f} | {o[k]['recall']:.3f} | {o[k]['false_alarms']} |")
        jv, dv = ae["judge_validation"], ae.get("judge_validation_dev")
        print(f"\n**Explanation judge** ({jv['judge']}): accuracy {jv['accuracy']:.3f}, kappa {jv['cohen_kappa']:.3f} "
              f"on {jv['n']} held-out hand-labelled items"
              + (f" (development set, used to correct the judge: {dv['accuracy']:.3f})" if dv else ""))
        ga = ae.get("grounding_adversarial")
        if ga:
            print(f"\n**Grounding check on adversarial citations:** detection {ga['current_detection_rate']:.2f}, "
                  f"false alarms on genuine quotes {ga['current_false_alarm_rate']:.2f}; "
                  f"existence check misses: {', '.join(ga['missed']['current']) or 'none'}")


if __name__ == "__main__":
    main()
