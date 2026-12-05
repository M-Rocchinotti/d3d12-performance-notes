# 03. CPU-GPU sync

Fences, waits, latency tools and GPU idle time: what each told us, and which
"obvious" fixes were frame-neutral because the bound was somewhere else.

## In short

- A wait on a fence that **spins** burned about **22 ms of CPU per frame** on
  one thread. Turning it into a real wait freed that core but did not change
  the frame (+0.01 ms, 4 vs 4): the frame was bound by **when the fence was
  set**, not by how it was waited for.
- Your own wait counters can miss the most important wait. This one read the
  fence value through its address and was invisible to every counter.
- Latency tools of the "sleep before the frame starts" kind (vendor low-latency modes) did
  nothing measurable when the bound was a CPU submission thread.
- GPU idle time per frame tells you whether GPU-side savings (upscaling, lower
  resolution, cheaper shaders) can move the frame. With 12-16 ms of GPU idle a
  frame, they cannot.

## Lessons

### L1: Know every way a thread can wait on a fence

D3D12 gives the CPU three ways to wait for a fence value (**KNOWN**, D3D12
documentation):

```cpp
// 1. Poll: cheap per call, but a loop of polls is a spin.
if (fence->GetCompletedValue() < target) { /* not yet */ }

// 2. Event: the thread sleeps until the GPU (or a Signal) reaches the value.
HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
fence->SetEventOnCompletion(target, event);
WaitForSingleObject(event, INFINITE);

// 3. Blocking without an event: SetEventOnCompletion with a null event
//    blocks the calling thread until the value is reached.
fence->SetEventOnCompletion(target, nullptr);
```

A fourth way is outside the API: read the 64-bit value from memory in a loop.
That is what the application behind these notes did at the end of each frame.

- **MEASURED** The application's frame-end wait called a sleep-for-zero
  function **100,154 times a frame** and spent about **22 ms per frame** on a
  processor, 51 % of the frame, on one thread. The loop used pause  instructions and zero-length sleeps instead of a blocking wait, so it spun.
- **MEASURED** The layer's own counters for fence waits showed 0.00 ms and
  4 polls a frame. A sampling profiler on running threads found the loop.

Lesson: count waits at the place where time is actually lost. A sampling
profiler over all threads, not only the threads you expect to wait, is the
quickest way to find a wait your counters cannot see.

### L2: A real wait freed 22 ms of CPU and was frame-neutral

- **MEASURED** The loop was replaced by a real wait that sleeps on the fence
  value's address and is woken when the layer sets the fence. Spin time fell
  from 22 ms to **0.03 ms** a frame; the thread slept 17.4 ms a frame instead.
- **MEASURED** Frame time, 4 vs 4: mean pair difference **+0.01 ms**
  (standard deviation 1.58 ms). Neutral.
- **DERIVED** Why: the frame loop (chapter 02) closes through the moment the
  fence is **set**. The fence was set late (about 10.5 ms after the frame's
  present was submitted) because it waited until the frame's GPU work had run
  and its results had been copied back. How the application waited did not
  matter.

A spinning thread is still worth fixing: it frees a fast core that other work
can use once the CPU becomes the bound. But do not expect frame time from it,
and judge it on CPU time, not on frame time.

### L3: Set fences as early as is safe

- **DERIVED** In the loop `2 x frame = A + D + T + W`, D is the delay between
  the present and the fence. Every ms of D is worth about 0.5 ms of frame.
- **GUESS** Setting the frame-end fence when the GPU has finished the frame's
  last submission, instead of after a later CPU copy-back of its results,
  would cut most of D. The risk is the application reading or reusing memory
  that the copy-back has not reached yet.
- **MEASURED** A first attempt to find "the frame fence" by rule ("the fence
  signalled once per present") failed: the fence the application waited on
  every frame was signalled 12 times a frame.

When you implement fences on behalf of a client, record per fence: when the client
signalled it, when your queue reached that signal, and when you set it.
Those three stamps tell you where D comes from.

### L4: Latency tools do not help when the bound is a CPU submission thread

- **MEASURED** Four configurations, 2-3 runs each, frame means: base 40.85 ms;
  latency sleep off (boost kept) 40.36 ms; latency tool fully off 40.05 ms;
  sleep off plus 2 presents allowed in flight 39.86 ms. All inside the 3.75 ms
  noise: no effect.
- **DERIVED** Upper bound for the tool's sleep: it can only hide inside the
  "not running, not in a wrapped wait" time of the thread that calls it, which
  was 0.2-0.6 ms a frame on the presenting thread and 1.6-1.7 ms on the frame
  thread.

Latency tools shorten the queue between CPU and GPU. If the GPU is already
idle 12-16 ms a frame waiting for the CPU, there is no queue to shorten.

### L5: GPU idle time per frame tells you whether upscaling would help

- **MEASURED** GPU busy 27.2 ms, GPU idle 16.5 ms a frame; 12.8 ms of the idle
  time fell while the submission thread was still working (the GPU had nothing
  queued).
- **DERIVED** In the frame model, GPU work -5 ms gave **0.0 ms** of frame, and
  GPU work -10 ms also gave 0.0 ms.
- **MEASURED** A GPU profiler capture showed the graphics engine active about
  95 % of the time but the shader units only about 30 % in use.
- **GUESS** The GPU was held up by dependencies and small batches, not by
  shader throughput, so cheaper shaders would have saved little even there.

Rule: before trying upscaling, lower resolution or cheaper shaders for frame
time, log "GPU idle per frame" (time with nothing of yours queued). If that is
more than a few ms, the GPU is not the bound and those changes will not move
the frame; they may still save power and heat.

### L6: Work on another thread is free only if nobody waits for it

- **MEASURED** The copy-back of GPU results ran 5.9-9.1 ms a frame on its own
  thread; the submission thread waited 0.0-0.01 ms for it.
- **DERIVED** Simulated: copy-back time to zero gave 0.0 ms of frame.
- **MEASURED** But the same copy-back sat inside the fence delay D (L3), so it
  did cost frame time through the second loop: not by being slow, but by
  delaying a fence.

"Nobody waits for it" has to hold for every consumer, including a fence the
client polls.

## Checklist

- [ ] List every way a thread can wait (events, fence events, polls, reads of
      a value's address, OS sleeps, locks) and count each one.
- [ ] Sample all threads, not only the ones you expect to wait.
- [ ] Log GPU idle per frame; judge GPU-side ideas only when it is near zero.
- [ ] For each fence: stamp signal submitted, signal reached, value set.
- [ ] Judge a spin-to-wait change on CPU time freed, not on frame time.

## Not measured

- The exact delay from the application's signal to the fence being set, per
  fence (stamps were built; only part of the runs were judged).
- What an earlier fence would do to correctness: no run set the frame-end
  fence before the copy-back.
- How long the latency tool's sleep really was; only an upper bound exists.
