#!/usr/bin/env python3
"""Refuse payload transfer unless measured peak and data reserves fit."""

import argparse

parser = argparse.ArgumentParser()
for name in ("runner-free", "runner-peak", "guest-free", "guest-peak", "data-reserve"):
    parser.add_argument("--" + name, type=int, required=True)
a = parser.parse_args()
if any(x <= 0 for x in (a.runner_free, a.runner_peak, a.guest_free, a.guest_peak, a.data_reserve)):
    raise SystemExit("missing measured capacity or reserve")
if a.runner_free < a.runner_peak or a.guest_free < a.guest_peak + a.data_reserve:
    raise SystemExit("insufficient capacity for isolated payload")
print("fixture_capacity=verified")
