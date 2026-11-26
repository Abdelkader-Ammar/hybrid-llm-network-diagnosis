"""Affiche le catalogue des pannes. Usage : python -m faults.list"""
from faults.injector import load_catalog

if __name__ == "__main__":
    cat = load_catalog()
    print(f"{'ID':4} {'Jeu':3} {'Inst':4} {'Famille':8} {'Type':24} Titre")
    for fid in sorted(cat):
        f = cat[fid]
        print(f"{fid:4} {f['set']:3} {len(f['instances']):<4} {f['category']:8} {f['type']:24} {f['title']}")
    dev = sum(1 for f in cat.values() if f["set"] == "D")
    print(f"\n{len(cat)} types : {dev} développement (D), {len(cat) - dev} test (T)")
