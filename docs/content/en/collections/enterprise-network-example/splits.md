# Scenario splits

Counts refer to scenario definitions before expanding seeds.

| Split | Easy | Medium | Hard | Total |
| --- | ---: | ---: | ---: | ---: |
| Train | 10 | 10 | 10 | 30 |
| Development | 5 | 5 | 5 | 15 |
| Canonical test | 10 | 10 | 10 | 30 |
| Surface perturbation | 10 | 10 | 10 | 30 |
| Structural OOD | 0 | 20 | 40 | 60 |
| Total | 35 | 55 | 75 | 165 |

The 60 structural out-of-distribution (OOD) scenarios form six groups of ten, two at Medium and four at Hard. See [evaluation suites](suites.md) for seeds and step budgets.

To compare canonical tests with variants, see [paired scenarios and comparisons](pairs.md) for choosing a reference group and matching episodes.
