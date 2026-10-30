# Run ledger

Checkpoint policy: continue_full_matrix. Execute sequentially; preserve failures and mismatches.

| Case | Status | Exit | Seconds | Steady Gbps | Jain |
| --- | --- | ---: | ---: | ---: | ---: |
| pilot-8m | success | 0 | 2.096 | 54.55872 | 0.9999998159586658 |
| long-control | success | 0 | 78.816 | 83.62648935064935 | 0.9999450597281313 |
| screen-cnpintervalns-1 | interrupted |  |  |  |  |
| screen-cnpintervalns-2 | skipped |  |  |  |  |
| screen-cnpintervalns-3 | skipped |  |  |  |  |
| screen-alphagain-1 | skipped |  |  |  |  |
| screen-alphagain-2 | skipped |  |  |  |  |
| screen-alphagain-3 | skipped |  |  |  |  |
| screen-alphaupdateintervalns-1 | skipped |  |  |  |  |
| screen-alphaupdateintervalns-2 | skipped |  |  |  |  |
| screen-alphaupdateintervalns-3 | skipped |  |  |  |  |
| screen-rateincreasetimerns-1 | skipped |  |  |  |  |
| screen-rateincreasetimerns-2 | skipped |  |  |  |  |
| screen-rateincreasetimerns-3 | skipped |  |  |  |  |
| screen-bytecounterthreshold-1 | skipped |  |  |  |  |
| screen-bytecounterthreshold-2 | skipped |  |  |  |  |
| screen-bytecounterthreshold-3 | skipped |  |  |  |  |
| screen-fastrecoverylimit-1 | skipped |  |  |  |  |
| screen-fastrecoverylimit-2 | skipped |  |  |  |  |
| screen-fastrecoverylimit-3 | skipped |  |  |  |  |
| screen-rateai-1 | skipped |  |  |  |  |
| screen-rateai-2 | skipped |  |  |  |  |
| screen-rateai-3 | skipped |  |  |  |  |
| screen-hyperairate-1 | skipped |  |  |  |  |
| screen-hyperairate-2 | skipped |  |  |  |  |
| screen-hyperairate-3 | skipped |  |  |  |  |
| screen-initialrate-1 | skipped |  |  |  |  |
| screen-initialrate-2 | skipped |  |  |  |  |
| pipeline-pilot-16m | success | 0 | 1.54 | 60.280516923076924 | 0.9999999562881469 |
| pipeline-long-control | success | 0 | 2.89 | 84.07722666666666 | 0.9999068925440013 |
| pipeline-screen-cnpintervalns-1 | success | 0 | 2.784 | 68.57226893617022 | 0.9999999974156751 |
| pipeline-screen-cnpintervalns-2 | success | 0 | 2.794 | 83.80309610389611 | 0.9998951236330565 |
| pipeline-screen-cnpintervalns-3 | success | 0 | 2.835 | 96.18176 | 0.9957589865690472 |
| pipeline-screen-alphagain-1 | success | 0 | 2.877 | 84.148224 | 0.9999824032812765 |
| pipeline-screen-alphagain-2 | success | 0 | 2.836 | 84.14188180645161 | 0.9999713293757742 |
| pipeline-screen-alphagain-3 | success | 0 | 2.796 | 83.61091282051282 | 0.9998165774368823 |
| pipeline-screen-alphaupdateintervalns-1 | success | 0 | 2.865 | 87.5757568 | 0.999987971855114 |
| pipeline-screen-alphaupdateintervalns-2 | success | 0 | 2.839 | 85.96567006535948 | 0.9999996108345517 |
| pipeline-screen-alphaupdateintervalns-3 | success | 0 | 2.785 | 84.86912 | 0.9999972580477576 |
| pipeline-screen-rateincreasetimerns-1 | success | 0 | 2.853 | 98.10889282442747 | 0.9999999973998372 |
| pipeline-screen-rateincreasetimerns-2 | success | 0 | 2.911 | 95.08013292307692 | 0.9985599005291695 |
| pipeline-screen-rateincreasetimerns-3 | success | 0 | 2.902 | 95.8587912605042 | 0.9924528546394381 |
| pipeline-screen-bytecounterthreshold-1 | success | 0 | 2.841 | 94.18545321100918 | 0.9569416095895045 |
| pipeline-screen-bytecounterthreshold-2 | success | 0 | 2.889 | 94.02843136 | 0.9662401769318069 |
| pipeline-screen-bytecounterthreshold-3 | success | 0 | 2.826 | 92.07359123287671 | 0.9981243073344634 |
| pipeline-screen-fastrecoverylimit-1 | success | 0 | 2.823 | 85.36398367346939 | 0.9980959571512795 |
| pipeline-screen-fastrecoverylimit-2 | success | 0 | 2.824 | 83.87322980392156 | 0.9999242315605975 |
| pipeline-screen-fastrecoverylimit-3 | success | 0 | 2.875 | 83.45058270967742 | 0.9999699122773849 |
| pipeline-screen-rateai-1 | success | 0 | 2.839 | 93.34722865671642 | 0.9933910631719326 |
| pipeline-screen-rateai-2 | success | 0 | 2.907 | 91.70712150943396 | 0.9505873910479956 |
| pipeline-screen-rateai-3 | success | 0 | 3.099 | 90.39773696 | 0.9865905564434386 |
| pipeline-screen-hyperairate-1 | success | 0 | 3.129 | 84.07722666666666 | 0.9999068925440013 |
| pipeline-screen-hyperairate-2 | success | 0 | 3.159 | 84.07722666666666 | 0.9999068925440013 |
| pipeline-screen-hyperairate-3 | success | 0 | 3.231 | 84.07722666666666 | 0.9999068925440013 |
| pipeline-screen-initialrate-1 | success | 0 | 3.171 | 94.72192547008547 | 0.9829545456693782 |
| pipeline-screen-initialrate-2 | success | 0 | 3.237 | 83.80096831168831 | 0.9995358996793116 |
| interact-01 | success | 0 | 2.991 | 98.10889282442747 | 0.9999999973998372 |
| interact-02 | success | 0 | 2.862 | 98.07538604651162 | 0.99995122366173 |
| interact-03 | success | 0 | 2.917 | 95.02002452554744 | 0.9998614675426841 |
| interact-04 | success | 0 | 2.937 | 98.10889282442747 | 0.9999999973998372 |
| interact-05 | success | 0 | 2.953 | 98.06994285714286 | 0.9943476505704304 |
| interact-06 | success | 0 | 2.934 | 90.66636273972603 | 0.9999833113232347 |
| interact-07 | success | 0 | 3.003 | 98.10889282442747 | 0.9999999973998372 |
| interact-08 | success | 0 | 2.914 | 97.89818092307692 | 0.9999594499036683 |
| interact-09 | success | 0 | 2.887 | 97.36098198473283 | 0.9998045721837355 |
| interact-10 | success | 0 | 3.011 | 98.10889282442747 | 0.9999999973998372 |
| interact-11 | success | 0 | 2.897 | 97.99680000000001 | 0.9995710031060409 |
| interact-12 | success | 0 | 2.886 | 95.23852985507247 | 0.9999150589394954 |
| interact-13 | success | 0 | 3.015 | 98.10889282442747 | 0.9999999973998372 |
| interact-14 | success | 0 | 2.969 | 98.10889282442747 | 0.9999999973998372 |
| interact-15 | success | 0 | 2.92 | 97.43526697674419 | 0.9998368307485902 |
| interact-16 | success | 0 | 2.937 | 98.10889282442747 | 0.9999999973998372 |
| interact-17 | success | 0 | 2.964 | 97.82016 | 0.9997986797255306 |
| interact-18 | success | 0 | 2.896 | 97.32608 | 0.9990505922123474 |
| interact-19 | success | 0 | 2.888 | 98.10889282442747 | 0.9999999973998372 |
| interact-20 | success | 0 | 2.938 | 97.5352123076923 | 0.9998934657835944 |
| interact-21 | success | 0 | 2.947 | 98.10889282442747 | 0.9999999973998372 |
| interact-22 | success | 0 | 2.958 | 98.10889282442747 | 0.9999999973998372 |
| confirm-lowpause-long | success | 0 | 15.981 | 97.57416727272727 | 0.9995391007525469 |
| confirm-balanced-long | success | 0 | 14.162 | 97.36650625482625 | 0.9998125737899489 |
| confirm-lowpause-staggered | success | 0 | 2.787 | 96.40345599999999 | 0.8833199289832857 |
| confirm-balanced-staggered | success | 0 | 2.788 | 96.44962909090908 | 0.9901544719457571 |
| confirm-fast-staggered | success | 0 | 2.823 | 98.10895238095237 | 0.999999981028343 |
| confirm-control-staggered | success | 0 | 2.806 | 83.66237538461539 | 0.9216202352744312 |
| confirm-lowpause-short | success | 0 | 0.044 | 65.69984 | 0.9999813437476679 |
| confirm-balanced-short | success | 0 | 0.043 | 98.304 | 1.0 |
| ai-100-sync | success | 0 | 3.032 | 96.93952 | 0.9988057466471162 |
| ai-200-sync | success | 0 | 2.947 | 96.45222697674419 | 0.9994410140086503 |
| ai-400-sync | success | 0 | 2.95 | 95.58500641221374 | 0.9994382063230537 |
| ai-800-sync | success | 0 | 2.908 | 94.83853575757576 | 0.9992875080233535 |
| ai-100-staggered | success | 0 | 2.749 | 96.78475636363636 | 0.9892083433662159 |
| ai-200-staggered | success | 0 | 2.815 | 96.34554046511627 | 0.9881505414823498 |
| ai-400-staggered | success | 0 | 2.784 | 95.67493953488372 | 0.9862836157486494 |
| ai-800-staggered | success | 0 | 2.786 | 95.32291121951219 | 0.9842477889503296 |
| final-short | success | 0 | 0.045 | 98.304 | 1.0 |
| final-long | success | 0 | 15.564 | 95.77248721804511 | 0.9998425055987497 |
| rng-2-control | success | 0 | 2.875 | 83.60980078431372 | 0.9997772928474488 |
| rng-2-sync | success | 0 | 2.888 | 95.62458584615385 | 0.9982268083308466 |
| rng-2-staggered | success | 0 | 2.76 | 95.54212571428572 | 0.9861175194691192 |
| rng-3-control | success | 0 | 2.828 | 82.55164631578947 | 0.999806374147333 |
| rng-3-sync | success | 0 | 2.945 | 95.56340363636363 | 0.9995436021351085 |
| rng-3-staggered | success | 0 | 2.76 | 95.68256 | 0.9828610832071143 |
| late-long-1 | success | 0 | 12.299 | 95.7016111627907 | 0.9984754891322165 |
| late-long-2 | success | 0 | 13.438 | 95.58052790419163 | 0.9965813807056171 |
| late-long-3 | success | 0 | 12.592 | 95.54438168674699 | 0.9947306104235939 |
