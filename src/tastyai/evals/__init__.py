"""The evaluation of the assistant (add-evaluation-suite).

A fixed set of conversations (`evals/cases.yaml`) is held with the real assistant on a
fixed evaluation catalog. Each reply is checked in code (`checks.py`) and judged by a
second model (`judge.py`); the results are scores on the traces of the turns, a report,
and a verdict against a saved baseline (`report.py`).
"""
