"""Checks for cluster.py: python3 extract/test_cluster.py (Ruphan, 12 Dec 2026: VR EXPORTS spellings)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from cluster import cluster

names = ['', 'VR EXPORTS', 'VR EPOATS', 'VR EYSORTS', 'VR EEPOARS', 'VR EXPDATS', 'VR EXECRTS', 'VR EXTORRS', 'VREXPURIS',
         'SKS SPICES', 'SK SPICES', 'SHREEJA SPICES CO', 'SHREE LAAD SPICES', 'GOLDEN TRADING COMPANY', 'GOLDEN SPIES TRADING CO',
         'KAVISH TRADING COMPANY', 'KAVESH TRAPING COPAY', 'PR SPICES', 'PRONTO SPICES']
qty = {1: 2548760, 2: 400, 3: 432, 4: 765, 5: 826, 6: 374, 7: 290, 8: 183, 9: 90000, 10: 2569, 11: 60000, 12: 159,
       13: 300000, 14: 3202, 15: 120000, 16: 368, 17: 80000, 18: 153}
root = cluster(names, qty)
to = lambda n: names[root[names.index(n)]]
for n in names[2:9]:
    assert to(n) == 'VR EXPORTS', n
assert to('KAVESH TRAPING COPAY') == 'KAVISH TRADING COMPANY'
for n in ['SK SPICES', 'SHREE LAAD SPICES', 'GOLDEN SPIES TRADING CO', 'PRONTO SPICES']:
    assert to(n) == n, (n, to(n))
print('cluster ok')
