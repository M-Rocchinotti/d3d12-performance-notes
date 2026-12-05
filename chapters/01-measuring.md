# 01. Measuring honestly

How to tell a real frame-time change from noise when every run of a large
D3D12 workload is a little different. Most of the mistakes in the two weeks
behind these notes were measuring mistakes, not coding mistakes.

## In short

- Two runs with the same build, settings and route differed by up to about
  **3.75 ms** of mean frame time. A single A/B pair proves nothing below that.
- Judge **4 runs against 4 runs** at least, on the run means, and only call a
  result real when a test on the run means says so.
- Throw away the warm-up. The first 20-60 s are slow and spiky because
  pipelines and shader caches are still cold.
- Keep the machine quiet: no builds, no renders, no background jobs, and enough
  free RAM. A run with free RAM under about **3 GB** was treated as void.
- Count windows over budget (seconds slower than a target), not only averages.
- Rendering faults vary from run to run too. One clean picture proves nothing.

## Lessons

### L1: Measure the noise before you measure a change

The same build, the same settings and the same scripted 5-minute walk gave
different mean frame times on every run.

- **MEASURED** Earlier in the project the noise between identical runs was
  assumed to be about 1.8 ms. Re-measured over many identical runs, the
  spread between equal runs was about **3.75 ms**. Most single-pair verdicts
  made before that were inside the noise.
- **MEASURED** Two sets of four identical base runs: means 44.33-45.56 ms
  (standard deviation 0.56 ms) and 41.26-44.27 ms (standard deviation 1.29 ms).
- **MEASURED** Three identical base runs on a later build: 42.41, 40.26 and
  41.10 ms. Another three: 41.13, 40.93 and 40.48 ms.
- **MEASURED** A switch that looked like -3.3 ms in one bracket did not repeat;
  the base itself had drifted by about 2.5 ms between the first and the last
  base run of that evening.

What this means for you: run your base several times **before** you test
anything, and write down the spread. That spread is the smallest change you
can see with single runs.

### L2: Judge 4 vs 4, on run means, with a test that knows its own limits

- **MEASURED** A change that shortened the submission thread's work by
  **2.1 ms** in 8 of 8 pairs moved the frame by only **-0.35 to -0.75 ms**
  (8 runs against 8): consistent, but too small to call against the noise.
- **MEASURED** Replacing a busy-wait by a real wait, 4 against 4: the mean of
  the pair differences was **+0.01 ms** with a standard deviation of
  **1.58 ms**. Two pairs better, two worse: neutral.
- **DERIVED** With an exact permutation test on run means, 3 vs 3 can never
  give p below 0.10, whatever the data; 4 vs 4 can reach p = 2/70 = 0.029.
  So 4 vs 4 is the smallest design that can ever pass p <= 0.05.
- Synthetic data, not a measurement: in the example in this repository (a
  built-in gain of 2.5 ms, run-to-run noise of about 1.3 ms) 4 vs 4 says
  "inside the noise" (p = 0.057) and 8 vs 8 says "faster" (p = 0.006). See
  [the snippet](../snippets/compare_runs.py) and the
  [README usage section](../README.md#usage).

Rules that held up:

1. Compare means of whole runs, not single seconds. After warm-up the content
   of the same second differs between runs (next lesson).
2. Interleave: base, test, base, test, ... so slow drift (thermals, background
   updates, memory fragmentation) hits both sides alike.
3. If the scene load differs between runs (the same walk drew 7,600 draws per
   frame in one run and 8,650 in another), also compare against a fit
   `frame = a + b x draws` over the base runs and look at the residuals.
   **MEASURED** Slopes on one workload were 2-5.5 ms per 1,000 draws.

### L3: The same second is not the same content

- **MEASURED** After the warm-up, the correlation between runs of the
  per-second frame time at the same time into the route was **0.03**. The same
  scripted input does not give the same frames: streaming, AI and timing differ.
- **MEASURED** The spread between route segments (0.8 ms standard deviation)
  was smaller than the run-to-run noise (1.4-1.8 ms on that build), so a table
  of "worst places on the route" after warm-up was noise.

Compare whole-run statistics. Do not compare "second 93 of run A" with
"second 93 of run B".

### L4: Warm-up and cold caches make the first minute a different benchmark

- **MEASURED** The first 30-60 s after reaching the scene ran at 48-55 ms
  against a steady 43 ms, with the same draws and the same bytes copied.
- **MEASURED** 54 of 55 seconds slower than 66 ms lay in the first 20-60 s,
  and 54 of them had draws waiting for a pipeline to compile; the correlation
  between frame time and pipeline wait in those seconds was **0.95**. After
  60 s only 6 of 1,096 seconds had a pipeline wait.
- **MEASURED** A run whose shader cache was cold (the shader translator had
  changed) spent its first minute at 1-5 frames per second with a glitched
  picture and 0.3-1 GB of free RAM.
- **MEASURED** Emptying only our own pipeline cache did not make a run cold:
  the driver's own shader cache still held the compiled code, and the run had
  no deep stalls ("0 compiled").

Rules: drop the first third of every run (or a fixed warm-up), and log a
"pipelines still being compiled" counter. Only count a run as warm when that
counter reaches 0 early and stays there. When you want a cold run, clear every
cache, the driver's included, and say so in the result.

### L5: The machine must be quiet

- **MEASURED** A video render on the same GPU overlapped one run: GPU time per
  frame went from about 70 ms to 240-330 ms. The run was thrown away.
- **MEASURED** A background script grew from 1.8 GB to 7.1 GB of private
  memory within one minute; in the same minute the workload's working set fell
  from 23.0 GB to 16.6 GB and free RAM sat at 0.6-1.0 GB. Free RAM went back to
  5.5 GB when the script ended.
- **MEASURED** A moment where available RAM fell from 6.6 GB to 0.6 GB produced
  a single 462 ms frame.
- **MEASURED** A test-suite build overlapped the first 2 minutes of a run; that
  run was not used as a base.

Rules that worked:

1. Never build while benchmarking. A small gate script made every build wait
   until no benchmark was running and a chain of runs had finished, and killed
   the build at once if the benchmark started.
2. Log free RAM every second. A run whose free RAM fell under about 3 GB
   during the measured part was treated as void and repeated.
3. Log the top processes by CPU and memory every 30 s, so you can find out
   afterwards what disturbed a run.

### L6: Windows over budget beat averages

- **MEASURED** The main statistics line was printed every 5 s but described
  only the last 1 s. So 80 % of all seconds were never judged. Deriving a frame
  time for every 1 s window gave about 2,050 windows instead of about 280 for
  the same runs.
- **MEASURED** A diagnostic switch stalled the submission thread for 28-32 ms
  once per second. On the mean, removing it gave about -1.2 ms a frame
  (2 vs 3 runs, inside the noise), but the seconds over 45.5 ms fell from 26,
  17 and 14 (three base runs) to 7 and 6 (two runs without it).
- **MEASURED** One change was neutral on the mean (-0.3 ms over 12 phases)
  but had 7 % of windows over 66 ms against 23 % without it.

Report both: the mean of the steady part, and the number of windows over a
budget you care about (for a 30 fps target, for example, seconds over 45.5 ms
and over 66 ms). Check what time span each logged number really covers.

### L7: Means add up, medians do not; per-thread sums are not wall time

- **DERIVED** Medians of parts do not add up to the median of the whole; means
  do. Use means when you build a budget out of parts.
- **MEASURED** Timers summed over 8 worker threads reached 230-270 ms "per
  frame" for a 41 ms frame. Such sums say how much CPU work exists; they must
  never be added to a frame budget.
- **MEASURED** One nested timer grew by +40.2 ms while the wall timer that
  contains it grew by only +34.2 ms: a double count in the timer code, worth
  about 0.9 ms (5 %) in normal runs. When a part grows more than its whole,
  suspect the timer before the code.

### L8: Diagnostics change what they measure

- **MEASURED** A per-draw census diagnostic cost about **33 ms** of frame
  time (83.4 ms against about 50 ms). Besides counting, it read every
  constant buffer at bind and hashed upload memory after each fill; see
  [chapter 04, L2](04-barriers-and-memory.md#l2-never-read-write-combined-memory-on-the-cpu).
- **MEASURED** A switch that split one timer into finer parts inflated the
  frame by about 3.5 ms.
- **MEASURED** System-wide traces and GPU profilers running during a run moved
  its numbers enough that those runs were not judged.

Rule: judging runs carry only cheap counters. Detailed splits run as separate
diagnostic runs, and their absolute numbers are not compared with judging runs.

### L9: Rendering faults vary per run, so one clean run proves nothing

- **MEASURED** Two runs with the identical build and settings: one had normal
  colours in an indoor scene, the other a near black-and-white, high-contrast
  version of the same scene.
- **MEASURED** A clothing material rendered black in 4 of 44 runs. It also
  appeared in plain base runs without any switch, which voided the evidence
  against the switch that had been blamed for it.
- **MEASURED** A fault that appeared while a switch was on stayed on screen
  after the switch was turned off again within the same run: state that
  persists. An in-run A/B (switching every 20 s) cannot separate such faults.
- **MEASURED** Neither the time to reach the scene nor the number of textures
  still waiting for their data predicted which runs showed the fault.

Rules:

1. Take screenshots at fixed points of every run, at the same moments.
2. Count a fault as "fixed" only when it is absent in several runs where the
   base shows it in several runs.
3. Judge picture faults with whole runs, not with in-run switching.
4. When a fault is in the base too, it cannot be evidence against a change.

## Checklist

- [ ] Base spread measured with at least 4 identical runs.
- [ ] Runs interleaved base/test, at least 4 per side; more when the gain you
      expect is under the noise.
- [ ] Warm-up dropped; "pipelines being compiled" counter at 0 in the measured part.
- [ ] No build, render, capture tool or heavy background job during the runs.
- [ ] Free RAM logged per second; runs under about 3 GB free repeated.
- [ ] Mean of the steady part and windows over budget reported.
- [ ] Scene load (draws per frame) compared; draw-adjusted residuals when it differs.
- [ ] Every result labelled: measured, derived or guessed.
- [ ] Screenshots at fixed points in every run; faults counted over runs.

## Not measured

- Single-frame times: every statistic here is a 1 s mean. Frame-to-frame
  pacing (stutter inside a second) was not judged.
- The cause of the slower warm-up beyond pipeline compiles (CPU contention
  with the compiler threads was assumed, not shown).
- How much of the run-to-run noise comes from the workload itself and how
  much from the machine (clock boost, memory placement, OS scheduling).
