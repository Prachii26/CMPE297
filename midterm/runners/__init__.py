"""Runner adapters. `make_runner(name)` picks one by name (env MID_RUNNER)."""
from __future__ import annotations


def make_runner(name: str = "scripted"):
    name = (name or "scripted").lower()
    if name == "scripted":
        from runners.scripted import ScriptedRunner
        return ScriptedRunner()
    if name == "harness":
        from runners.harness_runner import HarnessRunner
        return HarnessRunner()
    if name == "sdk":
        from runners.sdk import SDKRunner
        return SDKRunner()
    raise ValueError(f"unknown runner {name!r} (expected scripted, harness or sdk)")
