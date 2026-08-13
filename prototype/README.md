# Synthetic supervision prototypes

Plugin-normal simulations of two competing designs plus a rejected override sketch.

```
prototype/
  hermes_fixture.py          # cited Hermes contracts, not Hermes
  policy.py                  # acceptance ≠ terminal
  option_a_thin_observer.py  # recommended shape
  option_b_dual_path.py      # competitor (lifecycle wrap)
  option_c_override_sim.py   # negative control
  run_evals.py
  tests/
```

```bash
PYTHONPATH=. python3 prototype/run_evals.py
```

These prototypes must not be copied into a Hermes tree as if they were upstream. They are research fixtures for this sandbox only.
