# 02. Frame-loop math

A pipelined renderer has several threads and a GPU working on different frames
at the same time. The frame time is not the sum of their work, and it is often
not the maximum either. This chapter is about modelling that loop well enough
to predict what a saving is worth **before** building it.

## In short

- First find the one thread (or the GPU) that is busy almost the whole frame.
  In the workload behind these notes it was a single submission thread, busy
  92-93 % of every frame while the GPU idled 12-16 ms a frame.
- A simple model, `frame = max(cycles)`, fitted the data well (R² 0.91) and
  predicted that 1 ms less submission work gives 1 ms of frame.
- Then 4-vs-4 tests showed a slope of only **0.2-0.4**: a second loop closed
  through a fence the application waited on. With two frames in flight the
  frame was `2 x frame = A + D + T + W`, and each term cut by 1 ms gives about
  0.5 ms.
- Moving work to another thread gains nothing unless the two parts really run
  in parallel. With one frame in flight they ran one after the other.
- A single submission thread becomes the floor: once everything else is
  shorter, frame = that thread's busy time.

## Lessons

### L1: Find the bound with an identity, not with a guess

Write the frame as an identity of one thread's time, then measure each term.

- **DERIVED** For the submission thread: `frame = busy + choosing + joining +
  idle`, closed to a residual of 0.02 ms by the logged counters.
- **MEASURED** The submission thread was busy 40-41.6 ms of a 43-44.7 ms frame
  (92-93 %). The GPU worked 27-28 ms and waited 12.3-12.9 ms a frame for that
  thread. A copy-back thread worked 5.9 ms a frame beside it, and the
  submission thread waited 0.0 ms for it.
- **DERIVED** Fit over 1,339 one-second windows:
  `frame = 3.95 + 0.989 x busy`, R² 0.911, error 1.02 ms (root mean square).
  Fit of frame time against GPU time alone: R² 0.28.
- **DERIVED** Across 48 earlier A/B tests: 1 ms less submission work gave
  1.00 ± 0.03 ms shorter frames; GPU time had a factor of -0.09 ± 0.15.

A cross-window fit mixes scene load into every term (more draws make every
stage slower). It tells you which terms track the frame; only an A/B shows
cause.

### L2: A max-of-cycles model, and how far it carried

```text
frame = max( S_busy + S_idle , C_app , G_gpu , L_copyback )
```

- **MEASURED** inputs (means): submission busy 40.15 ms + idle 3.48 ms,
  application cycle 34.3 ms, GPU 27.2 ms, copy-back 9.1 ms.
- **DERIVED** max = 43.63 ms against a measured 43.62 ms.
- **DERIVED** A discrete-event simulation of the same loop reproduced the
  application's wait at its present call (9.30 ms simulated, 9.30 ms measured)
  and the GPU's idle time (16.48 ms simulated, 16.51 ms measured).
- **DERIVED** Its predictions: copies -5 ms gives -4.8 to -5.4 ms of frame;
  GPU work -5 ms gives 0.0 ms; copy-back to zero gives 0.0 ms; submission
  work -10 ms gives only -7.4 to -9.1 ms, because the application's own cycle
  takes over.
- **MEASURED** One stack of changes confirmed the model out of sample:
  frame -2.17 ± 0.70 ms for submission work -2.09 ms.

The model was right about what does **not** matter (GPU time, copy-back).
It was wrong about how much the submission thread matters, see L3.

### L3: Two frames in flight make a loop, and the loop halves every saving

Later 4-vs-4 tests on a faster base showed the frame following the submission
work with a slope of only 0.2-0.4.

- **MEASURED** 8 vs 8: submission busy -1.9 to -2.1 ms in every pair, frame
  only -0.35 to -0.75 ms. When busy fell 1.89 ms, the submission thread's idle
  time grew 1.12 ms.
- **MEASURED** The application kept two frames in flight: at the end of frame
  n it waited for a fence of frame n-1. That fence was set by the layer only
  after the GPU work of frame n-1 had run **and** its results had been copied
  back, about 10.5 ms after the frame's present had been submitted
  (**DERIVED** from one run).

The loop, with two frames in flight:

```text
2 x frame = A + D + T + W

A = the application's own part, from that fence to its next frame end
D = from the layer's present of a frame to that frame's fence being set
T = from the application's frame end to its last command lists translated
W = the submission thread's path: busy + choosing + joining
```

T was not measured directly. In its place the numbers below use g + idle:
g = the time until the submission thread had finished the previous frame's
present, idle = the submission thread's idle time. Both are measured; that
their sum is T is the guess.

| term | run 1 (ms) | runs 2-4 (ms) | label |
|---|---|---|---|
| A | 21.31 | 21.3 (taken from run 1) | **MEASURED** in run 1 |
| D | 10.55 | 10.5 (taken from run 1) | **DERIVED** from run 1 |
| T as g + idle | 11.00 + 1.06 = 12.06 | 9.1 + 3.4 = 12.5 | g and idle **MEASURED**; T = g + idle is a **GUESS** |
| W | 41.78 | 37.3 | **MEASURED** |
| sum = 2 x frame | 85.70 | 81.6 | **DERIVED** |
| frame from the loop | 42.85 | 40.8 | **DERIVED** |
| frame measured | 42.86 | 40.65 | **MEASURED** |

- **DERIVED** How much the match proves: A and D were computed from the
  application's fence wait, so A + D + g equals the frame by construction,
  and W + idle = frame is the submission thread's identity from L1. The
  match confirms the bookkeeping. It does not confirm the loop; the slope
  below and the A/B tests in L4 do.
- **DERIVED** Each ms cut from any one of A, D, T or W gives about 0.5 ms of
  frame, until W alone is the bound (frame = W). That fits the 0.2-0.4 slope
  better than the slope of 1.0 the simpler model predicted.

How to use this: when a change shortens a thread's work but the frame barely
moves, look for the thread's **idle** time growing by almost the same amount,
and look for what the waiting side waits on. The idle time is a pointer to the
second loop.

### L4: Removing a wait only helps if the loop closes there

- **MEASURED** The layer limited how far the application could run ahead with
  a gate at its present call (at most 1 present queued). The application
  waited 8.5 ms a frame at that gate. Allowing 2 presents queued cut that wait
  to 0.0 ms, but the frame stayed at about 41 ms (40.86 ms against 41.26 ms,
  2 vs 3 runs, inside the noise).
- **MEASURED** With the gate open the application spent the same time waiting
  elsewhere: its frame-end wait on the late fence (L3). The gate had been
  redundant.
- **MEASURED** A change that cut one waiting term of a thread from 34.6 ms to
  16.2 ms a frame left the frame at 64.7 ms against 64.0 ms.

A wait you remove is worth nothing if another wait in the same loop is as long.
Before removing a wait, find out what the waiting thread would do next and
what it would wait on then.

### L5: Moving work between threads gains nothing unless it lands in parallel

- **MEASURED** Splitting each submission into a front half (one thread) and a
  back half (a second thread) cut the first thread's work by 2-3 ms; the frame
  did not change.
- **MEASURED** On a faster memory setup the application then kept only one
  frame in flight in that mode. The front part (about 35 ms) and the back part
  (about 36 ms) of a frame ran one after the other, and the frame was about
  70 ms: the split made it **worse** than one thread doing both.
- **MEASURED** Raising the number of helper threads for the submission work
  from 8 to 15 gave no win in any run.

Before moving work to another thread, draw the dependency: does the moved work
overlap with the next frame's work on the original thread, or does someone
wait for its result in the same frame? Only the first case gains time.

### L6: The single submission thread becomes the floor

- **DERIVED** In runs 2-4 of the table in L3, W was 37.3 ms against a frame
  of 40.8 ms from the loop (40.65 ms measured): 3.4-3.5 ms under it. Each ms
  of A + D + T is worth 0.5 ms of frame, so once A + D + T fall by about
  7 ms (2 x 3.5; 6.7 with the measured frame), the submission thread alone
  sets the frame (frame = W). From there every ms of submission work counts
  1 to 1 again.
- **MEASURED** In a system trace the submission thread's own CPU work was
  39.4 ms of a 54.5 ms traced frame, plus 7.6 ms blocked on its own helper
  threads and 3.0 ms ready but not scheduled. The command-list translators,
  the GPU, disk, hard faults and other processes were not on the critical path.

Design consequence: a D3D12 frontend that funnels every
`ExecuteCommandLists` through one thread that also prepares memory for it
caps the frame rate at that thread's speed, however fast the GPU is.

## Checklist

- [ ] Write the frame as an identity of the busiest thread's time and close it
      with counters (residual near zero).
- [ ] Measure GPU idle per frame and the idle time of every thread that could
      be the bound.
- [ ] Fit frame time against each candidate term over many windows; confirm
      with an A/B.
- [ ] Before building a saving, predict its effect with the model, and write
      the prediction down.
- [ ] If the result is much smaller than predicted, look for a second loop
      (fences, frames in flight, present limits).
- [ ] Check that moved work overlaps with the next frame instead of being
      waited for in the same frame.

## Not measured

- The time from the application's frame end until its last command lists were
  translated (T above is a guess from the translators' load).
- The fence delay D is derived from one run; a direct stamp of "signal
  submitted" to "fence set" was built but only half judged.
- Why the application's recording threads stood 7.7-8.2 ms each inside a
  17.5 ms recording phase (time blocked inside calls into the layer or kernel
  locks is the guess).
