"""Curves: keeps each decoder's passes for the whole installation, publishes
each locomotive's speed curve, and runs decoder setup. It imports `tc49.lib`
and itself only (ADR-0013)."""

from tc49.curves.curves import Curves as Curves
