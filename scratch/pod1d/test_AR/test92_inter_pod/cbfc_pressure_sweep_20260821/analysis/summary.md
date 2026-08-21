# test92 CBFC pressure-propagation sweep

| case | init credit | return threshold | FCT (us) | port1 packets | healthy mean | ratio | port1 blocks | access blocks | endpoint72 blocks | slow-hop blocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| current_384_160 | 384 | 160 | 408.627015 | 1362 | 1365.478 | 0.997453 | 0 | 0 | 0 | 0 |
| credit_288_160 | 288 | 160 | 412.063615 | 1372 | 1365.043 | 1.005096 | 0 | 0 | 20 | 0 |
| credit_288_threshold_256 | 288 | 256 | 411.558693 | 1358 | 1365.652 | 0.994397 | 64 | 1675 | 3975 | 180 |

- Block A (`384/160` -> `288/160`): `mismatched`.
- Block B (`288/160` -> `288/256`): `mismatched`.
- Lowering initial credit to 288 caused 20 endpoint-72 BLOCK events but no source-Access BLOCK and did not de-select port 1.
- Raising the return threshold to 256 propagated pressure to source Access, but all 24 ports blocked; port 1 still carried 99.44% of the healthy-port mean and FCT remained about 411.6 us.
- This rejects global CBFC parameter tuning as a sufficient path-identity signal for the current ADAPTIVE implementation.
- Port counts are trace-derived from CBFC `CONSUME priority:7 deltaCredits:-27` events at Access 1440.
- Queue/port/packet/lifecycle traces were intentionally disabled; raw CBFC and task traces are retained.
