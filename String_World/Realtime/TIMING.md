# Timing and physical checks

These are measurements of the shipped fixture, not promises for other
machines. Linux x86-64, one Intel Xeon Platinum 8480+ CPU thread, GCC 13.3.0
with `-O3`, Python 3.11.14, no GPU and no rendering. The native source digest
printed by the benchmark was
`035c86bbe69ec559fbd7ef53332ef5baabb72f54c95c8efcd243084d2d741ca1`.

## Balanced, no pacing

Each row covers three fresh 10-second simulations at 60 Hz. RTF is simulated
seconds divided by elapsed wall seconds, reported as the median of three runs.
The p99 column takes the largest per-run 99th percentile. Timing includes
Python calls, every integrator step, constraints, validity checks and small
state readback. It excludes compilation, world construction, warmup in a
separate world, bulk field copies, report I/O and any external agent.

| Enabled | RTF | Worst p99, ms | Maximum, ms | Over 16.67 ms |
| --- | ---: | ---: | ---: | ---: |
| Air | 86.07× | 0.201 | 0.231 | 0 / 1,800 |
| Liquid | 13.35× | 1.565 | 1.669 | 0 / 1,800 |
| One rigid sphere | 1,347.06× | 0.016 | 0.018 | 0 / 1,800 |
| Cloth | 12.56× | 1.339 | 1.358 | 0 / 1,800 |
| All four with cloth | 5.83× | 3.166 | 3.282 | 0 / 1,800 |
| All four with filament | 9.89× | 2.002 | 2.221 | 0 / 1,800 |
| All four with tetrahedral block | 4.27× | 4.222 | 4.337 | 0 / 1,800 |

During a separate **30-second paced run**, all 1,800 scheduled cloth-scene
updates completed before their deadlines. The p99 including wakeup was
6.736 ms and the maximum was 8.949 ms. Elapsed RTF with pacing was 1.00×.
Compute alone was 4.59×. The operating system may still preempt the process.

## Resolution sweep

Three six-second trials per preset with all four modes and cloth gave the
following results. The density metric is the largest positive SPH density
error relative to the initial rest-lattice normalization.

| Preset | Median RTF | Worst p99, ms | Peak density error | Peak edge strain | Peak CFL |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fast | 12.95× | 1.478 | 16.25% | 3.17% | 0.272 |
| Balanced | 5.13× | 3.559 | 8.67% | 3.78% | 0.234 |
| Fine | 1.61× | 10.890 | 22.87% | 4.19% | 0.350 |

Fine has the densest spatial sampling. Balanced had the smallest peak
compression and more time for other work. For the balanced solid, the
smallest signed tetrahedron volume ratio was 0.976. The liquid mass was
17.496 kg throughout. Contact events occurred with both the soft body and
the liquid. [Tests](tests/test_realtime.py) separately check momentum
exchange, hydrostatic settling, free flight, bounce, air divergence, fixed
supports and control response.

## Comparing other scenes

For the 71-axis robot with two Sharpa hands, see the [native basketball
timings](../../tasks/basketball/README.md#benchmark-a-generated-trial). They
compare three integrations on the same commands, including missed deadlines
and trajectory drift. A 1 ms preview changed the walking dribble by metres.

Elapsed video duration alone gives no measure of solver throughput. For
example, the original [shell and air demonstration](../AERO/README.md#reproducing-the-h100-scene-s8)
records roughly 70 minutes for 2.4 s on an RTX 4090. The original
[MPM water demonstration](../MPM/README.md) records about 117 s for 3.6 s,
and the [harp](../FEM/README.md) about 8.6 minutes for 22.5 s on a 3090 Ti.
Those timings include each runner's own overhead. They come from earlier
runs with different physics, resolutions and hardware. Changing a playback
frame rate does not change these costs.
