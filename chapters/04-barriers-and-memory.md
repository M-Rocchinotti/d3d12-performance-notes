# 04. Barriers and memory

Barriers, CPU-visible memory, tracking what the CPU wrote, and counting memory
without fooling yourself.

## In short

- Dropping about **550 full drains/UAV barriers per frame** did not lower GPU
  time and broke the picture. Barrier count was not what kept the GPU underfed.
- Never read write-combined (upload) memory on the CPU. A per-draw census
  diagnostic that, among other things, hashed upload memory after every fill
  cost about 33 ms of frame time.
- Tracking CPU writes with guard pages costs a fault per first write per page
  per frame: hundreds of faults a frame, and a shared lock behind them.
- **MB copied per frame** (and blocks touched) is a better metric than call
  counts. Most of the cost was finding what changed, not moving the bytes.
- Memory categories from different counters overlap. Never add them up.

## Lessons

### L1: Fewer barriers did not mean less GPU time, and it broke the picture

A census of the barrier groups the application issued per frame:

- **MEASURED** About 690-830 barriers asked per frame. Of the barrier groups,
  525 had no unordered-access (UAV) access and no global barrier, 162 had a
  global barrier, 355 sat between two dispatches of the same pipeline.
- **MEASURED** A switch that skipped the barriers it judged unneeded issued
  150-200 instead of 690-830 per frame (about **510-600 skipped**). GPU time per
  frame (frame time minus GPU idle) did not fall: 31.1 ms without, 32.2 ms with
  the switch in light scenes; 36.2 against 39.4 ms in heavy ones. Frame time in
  light scenes was 40.3 ms without and 43.1 ms with it.
- **MEASURED** The picture failed: a flat grey, washed-out, blurred frame in one
  scene while the switch was on. A later material fault in the same runs also
  appeared in base runs, so only that one picture counted against the switch.
- **MEASURED** In another test, the barriers counted for a shadow pass (23 per
  frame) cost nothing measurable.

D3D12 barriers are cheap to issue; the cost is the GPU drain they cause, and
only when the GPU would otherwise have overlapped work. If your GPU is idle
waiting for the CPU (chapter 03), removing drains cannot help. Validate any
barrier removal with the debug layer and GPU-based validation, and with
pictures from several runs.

### L2: Never read write-combined memory on the CPU

**KNOWN**: `D3D12_HEAP_TYPE_UPLOAD` memory (and custom heaps with
`D3D12_CPU_PAGE_PROPERTY_WRITE_COMBINE`) is write-combined: CPU writes are
buffered and fast when sequential, CPU reads bypass the cache and are very
slow. The D3D12 documentation warns against reading it.

- **MEASURED** A per-draw census diagnostic (the one in
  [chapter 01, L8](01-measuring.md#l8-diagnostics-change-what-they-measure))
  hashed upload memory after each fill on the submission thread, and read
  every constant buffer through the kernel at bind (about 22,000 a frame). It
  cost about **33 ms** of frame (83.4 ms against about 50 ms).
- **GUESS** Most of that came from the reads of write-combined memory; the two
  causes were not separated.
- **MEASURED** The layer's main copy path wrote into normal cached CPU memory
  (`WRITE_BACK` page property) and let the GPU copy from there. Of 44.4 MB of
  application memory read per frame by refreshes, 20.7 MB lay in memory the
  application had asked to be write-combined.

Rules: if you must decide whether data changed, read the source (cached)
side, never the upload copy. Keep the "did it change?" check on cached memory
and only write the upload heap.

### L3: Tracking CPU writes with page guards costs faults every frame

To know which parts of CPU-written memory the GPU needs fresh, the layer
protected pages and caught the first write to each, or asked the OS for the
pages written since the last call (`GetWriteWatch`, **KNOWN**).

- **MEASURED** 465 guard faults per frame in one census run; in another,
  the application's threads took 788-802 faults a frame, about 12 ms in the
  fault handler summed over threads, 1.48 ms of it waiting for one shared lock.
- **MEASURED** Taking the lock out of the common fault path halved the lock
  wait (36-41.5 ms summed over threads down to 20.7-21.7 ms, at 252-264 faults
  a frame).
- **MEASURED** Asking the OS which pages were written cost about 4-6 ms a frame
  on the submission thread; in a system trace, the write-watch query alone was
  3.91 ms of the frame.
- **MEASURED** 27 % of faults hit blocks that were written 3 frames in a row.
  Leaving those blocks unguarded would have removed under a third of the faults
  and nearly doubled the copying. Not done.
- **MEASURED** Guarding cold memory and only asking about hot memory cut the
  submission thread's work by 2.1 ms (8 of 8 pairs) but the frame by only
  0.35-0.75 ms (chapter 02, L3).

Lesson: write tracking has a fixed per-frame cost proportional to the number
of pages written, plus lock contention. Measure faults per frame and handler
time early; they grow with the scene.

### L4: Measure copy volume in MB per frame, not calls

- **MEASURED** The layer marked about **1,037 blocks of 64 KB** per frame as
  written and copied **85-91 MB per frame**. A comparison implementation of the
  same job reported 517 blocks and 45 MB.
- **MEASURED** Of 15.9 ms of copy time per frame: finding what was written
  6.6 ms, moving bytes 3.0 ms (about 31 GB/s, near the limit), loss from
  spreading work over threads 2.5 ms, not split 2.3 ms, a texture refresh
  counted in the wrong place 1.3 ms.
- **MEASURED** Another comparison: 16,207 pieces compared per frame against
  3,910, 1,195 fetched against 294 (69 MB against 11 MB).
- **DERIVED** Floor for moving 84.7 MB per frame on this machine: one thread
  7.1-8.5 ms, all threads 2.4-3.4 ms.
- **MEASURED** A switch that kept a set of "known clean" ranges to skip
  unchanged copies changed the frame by +0.1 / -0.3 ms: the set rarely found
  anything to keep; the real refreshes were about 720 copies (73 MB) a frame.

Log MB per frame and blocks per frame for every copy path. Call counts hide
both the size and the search cost, which was the larger part.

### L5: Memory categories overlap; never add them up

- **MEASURED** One memory map by owner: the application's own heaps and pools
  2.3 GB in memory, views of its physical pages 3.6 GB ("a page shown twice
  counts twice"), CPU sides of GPU windows 3.4 GB, write-combined staging and
  upload memory about 3.6 GB, process heaps 4.4 GB, mapped sections shared with
  the GPU 5.3 GB, the driver's shader cache file 0.6 GB.
- **MEASURED** Two memory tables from different runs did not add up to the same
  total. GPU windows are private 4 MB allocations **and** memory shared with
  the GPU, so they appear in two tables.
- **MEASURED** The process had 30.2 GB committed, 24.9 GB in RAM. The
  application itself was only about 5.9 GB of that; about 19 GB belonged to the
  layer, the graphics runtime and the driver.

Rules:

1. Add only parts of one partition from one counter at one moment.
2. Write down for each category whether it is committed, resident, shared,
   or mapped twice.
3. When totals from two sources disagree, report both; do not "fix" one.

## Checklist

- [ ] Log GPU idle per frame before trying barrier removal.
- [ ] Validate barrier changes with the debug layer, GPU-based validation and
      pictures from several runs.
- [ ] No CPU reads of upload or write-combined memory, diagnostics included.
- [ ] Log guard faults per frame, fault-handler time and lock waits.
- [ ] Log MB copied and blocks touched per frame for every copy path.
- [ ] Build memory budgets from one partition; label committed, resident,
      shared.

## Not measured

- How much of the 33 ms diagnostic cost came from write-combined reads versus
  the kernel reads at bind.
- The GPU time of each barrier group (only totals per frame were compared).
- Which owner held a constant 3.15 GB of pinned memory shared with the GPU.
