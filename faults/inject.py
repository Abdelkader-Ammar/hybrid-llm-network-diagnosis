"""Injecte une panne du catalogue. Usage : python -m faults.inject F06 --instance 1"""
import argparse

from faults.injector import FaultInjector

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fault")
    ap.add_argument("--instance", type=int, default=1)
    ap.add_argument("--topo", default="t1")
    a = ap.parse_args()
    fi = FaultInjector(a.topo).inject(a.fault.upper(), a.instance)
    print(f"Cause attendue : {fi.expected['category']}/{fi.expected['type']} sur {fi.expected['devices']}")
