"""Restaure l'état initial après une panne. Usage : python -m faults.restore F06 --instance 1"""
import argparse
import sys

from faults.injector import FaultInjector

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fault")
    ap.add_argument("--instance", type=int, default=1)
    ap.add_argument("--topo", default="t1")
    a = ap.parse_args()
    sys.exit(0 if FaultInjector(a.topo).restore(a.fault.upper(), a.instance) else 1)
