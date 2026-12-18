# Fixed capacity and target arrival rates

Excluded pilot seed 20261117, main compute with the CPU proxy, fixed only. All 3,000 requests arrive at tick zero. Nearest-rank completion times at ranks 600 and 2,400 define the interval (t20, t80]. All completions tied at t80 count. The [CSV](phase4_rates.csv) records both endpoints in microsecond ticks and the count. All rates are requests/s. Multiply unrounded capacity by each ρ and round once to three significant figures. Both compute settings use these same targets. Paired synthetic patterns have identical lengths and simultaneous arrivals here.

| Length | Split | Pattern | Slots | Capacity | ρ 0.25 | ρ 0.5 | ρ 0.75 | ρ 0.9 | ρ 1.1 | ρ 1.5 | ρ 2 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| short | generation-heavy | poisson | 8192 | 3.7125659 | 0.928 | 1.86 | 2.78 | 3.34 | 4.08 | 5.57 | 7.43 |
| short | generation-heavy | poisson | 32768 | 13.730806 | 3.43 | 6.87 | 10.3 | 12.4 | 15.1 | 20.6 | 27.5 |
| short | generation-heavy | poisson | 487819 | 61.622754 | 15.4 | 30.8 | 46.2 | 55.5 | 67.8 | 92.4 | 123 |
| short | generation-heavy | bursty | 8192 | 3.7125659 | 0.928 | 1.86 | 2.78 | 3.34 | 4.08 | 5.57 | 7.43 |
| short | generation-heavy | bursty | 32768 | 13.730806 | 3.43 | 6.87 | 10.3 | 12.4 | 15.1 | 20.6 | 27.5 |
| short | generation-heavy | bursty | 487819 | 61.622754 | 15.4 | 30.8 | 46.2 | 55.5 | 67.8 | 92.4 | 123 |
| short | prompt-heavy | poisson | 8192 | 6.0414551 | 1.51 | 3.02 | 4.53 | 5.44 | 6.65 | 9.06 | 12.1 |
| short | prompt-heavy | poisson | 32768 | 21.31262 | 5.33 | 10.7 | 16.0 | 19.2 | 23.4 | 32.0 | 42.6 |
| short | prompt-heavy | poisson | 487819 | 65.447323 | 16.4 | 32.7 | 49.1 | 58.9 | 72.0 | 98.2 | 131 |
| short | prompt-heavy | bursty | 8192 | 6.0414551 | 1.51 | 3.02 | 4.53 | 5.44 | 6.65 | 9.06 | 12.1 |
| short | prompt-heavy | bursty | 32768 | 21.31262 | 5.33 | 10.7 | 16.0 | 19.2 | 23.4 | 32.0 | 42.6 |
| short | prompt-heavy | bursty | 487819 | 65.447323 | 16.4 | 32.7 | 49.1 | 58.9 | 72.0 | 98.2 | 131 |
| medium | generation-heavy | poisson | 8192 | 0.5740009 | 0.144 | 0.287 | 0.431 | 0.517 | 0.631 | 0.861 | 1.15 |
| medium | generation-heavy | poisson | 32768 | 2.1641393 | 0.541 | 1.08 | 1.62 | 1.95 | 2.38 | 3.25 | 4.33 |
| medium | generation-heavy | poisson | 487819 | 10.931124 | 2.73 | 5.47 | 8.20 | 9.84 | 12.0 | 16.4 | 21.9 |
| medium | generation-heavy | bursty | 8192 | 0.5740009 | 0.144 | 0.287 | 0.431 | 0.517 | 0.631 | 0.861 | 1.15 |
| medium | generation-heavy | bursty | 32768 | 2.1641393 | 0.541 | 1.08 | 1.62 | 1.95 | 2.38 | 3.25 | 4.33 |
| medium | generation-heavy | bursty | 487819 | 10.931124 | 2.73 | 5.47 | 8.20 | 9.84 | 12.0 | 16.4 | 21.9 |
| medium | prompt-heavy | poisson | 8192 | 4.0515118 | 1.01 | 2.03 | 3.04 | 3.65 | 4.46 | 6.08 | 8.10 |
| medium | prompt-heavy | poisson | 32768 | 10.049414 | 2.51 | 5.02 | 7.54 | 9.04 | 11.1 | 15.1 | 20.1 |
| medium | prompt-heavy | poisson | 487819 | 15.885255 | 3.97 | 7.94 | 11.9 | 14.3 | 17.5 | 23.8 | 31.8 |
| medium | prompt-heavy | bursty | 8192 | 4.0515118 | 1.01 | 2.03 | 3.04 | 3.65 | 4.46 | 6.08 | 8.10 |
| medium | prompt-heavy | bursty | 32768 | 10.049414 | 2.51 | 5.02 | 7.54 | 9.04 | 11.1 | 15.1 | 20.1 |
| medium | prompt-heavy | bursty | 487819 | 15.885255 | 3.97 | 7.94 | 11.9 | 14.3 | 17.5 | 23.8 | 31.8 |
| long | generation-heavy | poisson | 8192 | 0.21844743 | 0.0546 | 0.109 | 0.164 | 0.197 | 0.240 | 0.328 | 0.437 |
| long | generation-heavy | poisson | 32768 | 0.78333892 | 0.196 | 0.392 | 0.588 | 0.705 | 0.862 | 1.18 | 1.57 |
| long | generation-heavy | poisson | 487819 | 3.6186534 | 0.905 | 1.81 | 2.71 | 3.26 | 3.98 | 5.43 | 7.24 |
| long | generation-heavy | bursty | 8192 | 0.21844743 | 0.0546 | 0.109 | 0.164 | 0.197 | 0.240 | 0.328 | 0.437 |
| long | generation-heavy | bursty | 32768 | 0.78333892 | 0.196 | 0.392 | 0.588 | 0.705 | 0.862 | 1.18 | 1.57 |
| long | generation-heavy | bursty | 487819 | 3.6186534 | 0.905 | 1.81 | 2.71 | 3.26 | 3.98 | 5.43 | 7.24 |
| long | prompt-heavy | poisson | 8192 | 3.0001345 | 0.750 | 1.50 | 2.25 | 2.70 | 3.30 | 4.50 | 6.00 |
| long | prompt-heavy | poisson | 32768 | 5.2887456 | 1.32 | 2.64 | 3.97 | 4.76 | 5.82 | 7.93 | 10.6 |
| long | prompt-heavy | poisson | 487819 | 6.6527002 | 1.66 | 3.33 | 4.99 | 5.99 | 7.32 | 9.98 | 13.3 |
| long | prompt-heavy | bursty | 8192 | 3.0001345 | 0.750 | 1.50 | 2.25 | 2.70 | 3.30 | 4.50 | 6.00 |
| long | prompt-heavy | bursty | 32768 | 5.2887456 | 1.32 | 2.64 | 3.97 | 4.76 | 5.82 | 7.93 | 10.6 |
| long | prompt-heavy | bursty | 487819 | 6.6527002 | 1.66 | 3.33 | 4.99 | 5.99 | 7.32 | 9.98 | 13.3 |
| mixed | generation-heavy | poisson | 8192 | 0.84868557 | 0.212 | 0.424 | 0.637 | 0.764 | 0.934 | 1.27 | 1.70 |
| mixed | generation-heavy | poisson | 32768 | 3.126483 | 0.782 | 1.56 | 2.34 | 2.81 | 3.44 | 4.69 | 6.25 |
| mixed | generation-heavy | poisson | 487819 | 14.743375 | 3.69 | 7.37 | 11.1 | 13.3 | 16.2 | 22.1 | 29.5 |
| mixed | generation-heavy | bursty | 8192 | 0.84868557 | 0.212 | 0.424 | 0.637 | 0.764 | 0.934 | 1.27 | 1.70 |
| mixed | generation-heavy | bursty | 32768 | 3.126483 | 0.782 | 1.56 | 2.34 | 2.81 | 3.44 | 4.69 | 6.25 |
| mixed | generation-heavy | bursty | 487819 | 14.743375 | 3.69 | 7.37 | 11.1 | 13.3 | 16.2 | 22.1 | 29.5 |
| mixed | prompt-heavy | poisson | 8192 | 4.8087376 | 1.20 | 2.40 | 3.61 | 4.33 | 5.29 | 7.21 | 9.62 |
| mixed | prompt-heavy | poisson | 32768 | 12.846706 | 3.21 | 6.42 | 9.64 | 11.6 | 14.1 | 19.3 | 25.7 |
| mixed | prompt-heavy | poisson | 487819 | 22.320734 | 5.58 | 11.2 | 16.7 | 20.1 | 24.6 | 33.5 | 44.6 |
| mixed | prompt-heavy | bursty | 8192 | 4.8087376 | 1.20 | 2.40 | 3.61 | 4.33 | 5.29 | 7.21 | 9.62 |
| mixed | prompt-heavy | bursty | 32768 | 12.846706 | 3.21 | 6.42 | 9.64 | 11.6 | 14.1 | 19.3 | 25.7 |
| mixed | prompt-heavy | bursty | 487819 | 22.320734 | 5.58 | 11.2 | 16.7 | 20.1 | 24.6 | 33.5 | 44.6 |
| sharegpt | trace | azure | 8192 | 1.2058248 | 0.301 | 0.603 | 0.904 | 1.09 | 1.33 | 1.81 | 2.41 |
| sharegpt | trace | azure | 32768 | 4.3831114 | 1.10 | 2.19 | 3.29 | 3.94 | 4.82 | 6.57 | 8.77 |
| sharegpt | trace | azure | 487819 | 18.066124 | 4.52 | 9.03 | 13.5 | 16.3 | 19.9 | 27.1 | 36.1 |
