# 07. What did not work

An honest list of ideas that measured neutral or worse, each with its number.
Most of them are good ideas in general; they failed here because the bound was
somewhere else (chapter 02). Read the "why" column before you dismiss an idea
for your own renderer.

## In short

- Of the ideas below, none moved the frame by more than the run-to-run noise
  in the expected direction, and several made it worse.
- The common cause: the frame was bound by one CPU submission thread and by a
  late fence in a two-frames-in-flight loop. Ideas that saved GPU time,
  freed other threads or removed a wait that was not on that loop were neutral.
- **MEASURED** The target of 33.3 ms a frame (30 fps) was not reached in the
  two weeks. The steady frame on the test route ended at about 39-41 ms.

## Lessons

### L1: The list

Numbers are frame-time means of the steady part of each run unless the row
says otherwise. "Pairs" means base/test runs judged against each other.
The label belongs to the number. The "why" column is our reading of the
evidence in chapters 02-04; where it says "not analysed", there is none.

| idea | what changed | frame effect | label | why (short) |
|---|---|---|---|---|
| Skip ~550 drains/UAV barriers a frame | issued 150-200 instead of 690-830 per frame | 40.3 to 43.1 ms in light scenes; GPU time 31.1 to 32.2 ms; picture broke | **MEASURED** | the GPU was underfed by the CPU, not by drains |
| Real wait instead of a spin on the frame-end fence | spin 22 ms to 0.03 ms of CPU a frame | +0.01 ms (4 vs 4, sd 1.58) | **MEASURED** | the fence was set late; how it was waited for did not matter |
| Latency-tool sleep off / tool off | the sleep before frame start removed | 40.36 / 40.05 ms against 40.85 ms | **MEASURED** | no CPU-GPU queue to shorten |
| Two presents in flight instead of one | application's wait at present 8.5 to 0.0 ms | 40.86 against 41.26 ms (2 vs 3 runs) | **MEASURED** | the same time reappeared as the fence wait |
| Present returns early | present wait 8.5 to 0.4 ms | +0.84 ms | **MEASURED** | as above |
| Guard cold memory, ask only about hot memory | submission work -2.1 ms in 8 of 8 pairs | -0.35 to -0.75 ms (8 vs 8) | **MEASURED** | slope 0.2-0.4 through the second loop |
| Leave blocks unguarded that are written every frame | under a third of the faults removed | not built; copying would nearly double | **DERIVED** | the saved faults cost more copies |
| Split each submission over two threads | first thread's work -2-3 ms | unchanged; later about 70 ms when only one frame was in flight | **MEASURED** | the halves ran one after the other |
| Hold back queue drains | drain waits 34.6 to 16.2 ms a frame | 64.7 against 64.0 ms | **MEASURED** | another wait in the same loop was as long |
| More helper threads for submissions (8 to 15) | more parallel copy workers | no run 3 ms better than both bases | **MEASURED** | spreading work had a loss of its own (2.5 ms a frame) |
| Shard the fault-handler lock | lock split by address | +3.2 ms; +0.4 ms with larger shards | **MEASURED** | not analysed |
| Cache whole translated draws for reuse | per-draw data compared across frames | 0 % exact repeats; retired | **MEASURED** | root constants and buffer addresses change every frame |
| Remember clean ranges to skip unchanged copies | a set of known-clean ranges | +0.1 / -0.3 ms | **MEASURED** | the set rarely found anything; about 720 copies (73 MB) were real |
| Pin the submission thread to its own core | thread affinity | -0.7 ms (neutral); an earlier -3.3 ms was base drift | **MEASURED** | not analysed |
| Compile pipelines ahead, save the cache only at exit | fewer compile waits | -3.4 / -1.1 ms on old bases, then +1.1 ms (2 vs 2) | **MEASURED** | not confirmed; warm runs had few waits left |
| Sweep for stale copies less often, off the submission thread | fewer sweeps | +6.0 ms (single run, likely regression) | **MEASURED** | not analysed |
| Per-draw memo of plain draws | memo of about 500 plain draws a frame | +0.2 ms (12 phases) | **MEASURED** | too few plain draws to matter |
| Readbacks without waiting, from a pool | no wait for readback buffers | -1.0 ms (neutral/small) | **MEASURED** | readbacks were not on the critical path |
| Pair-in-lane form for two shadow programs | different wave mapping | faulty shadow tiles counted 17 and 19 against 10 and 13 in the base runs | **MEASURED** | the shadow fault had another cause |
| Remove all copy-back time | (simulated) | 0.0 ms | **DERIVED** | it ran on another thread nobody waited for |
| Remove 5 or 10 ms of GPU work | (simulated) | 0.0 ms | **DERIVED** | the GPU idled 12-16 ms a frame |

### L2: What did help, for contrast

| change | frame effect | label |
|---|---|---|
| Remove a diagnostic hold that stalled the submission thread 28-32 ms once a second | -1.22 ms (2 vs 3 runs); seconds over 45.5 ms from 26/17/14 to 7/6 | **MEASURED** |
| A stack of submission-path changes | -2.17 ± 0.70 ms (4 vs 4), submission work -2.09 ms | **MEASURED** |
| Fix a timer that counted copies twice | the copies figure fell 0.9 ms (5 %); the frame did not change, the numbers did | **MEASURED** |

### L3: How to use this list

1. Before trying an idea, ask which loop it shortens. If it is not the loop
   that sets the frame (chapter 02), expect zero.
2. Predict the effect, write it down, then judge 4 vs 4 or more (chapter 01).
3. Keep neutral ideas in the code behind a switch, off by default, with the
   measurement next to them. Several became useful once the bound moved.
4. A neutral result on frame time can still be a win on CPU time, power or
   worst-case windows. Report those separately.

## Checklist

- [ ] Every idea has a predicted effect written down before it is built.
- [ ] Every verdict names its run counts and its label.
- [ ] Neutral ideas stay documented, with the reason they were neutral.
- [ ] Ideas are re-judged when the bound moves.

## Not measured

- Combinations of the neutral ideas on a base where the submission thread is
  no longer the bound.
- The real (not simulated) effect of removing copy-back work or GPU work.
