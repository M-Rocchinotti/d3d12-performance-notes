# 09. Memory and copies

The translation layer behind these notes kept a GPU copy of a large area of
memory that the application wrote with the CPU, and brought it up to date
before every submission that read it. This chapter is about what that mirror
cost in time, RAM, VRAM and bytes moved, which changes saved something, and
which did not. Chapter 04 has the first part of the story (page guards, MB per
frame, overlapping memory counts); this chapter goes on from there.

## In short

- About **85 MB per frame** were copied in about 16 ms. Only about 3 ms of that
  was moving bytes; most of the rest was **finding what had changed**.
- The volume was mostly granularity: one write note cost a whole 64 KB block,
  while only 13-16 MB of changed 4 KB pages per frame had to reach the GPU.
- Guarding cold memory with page protection and asking the OS only about hot
  memory cut the submission thread's work by about 2 ms in 8 of 8 pairs and
  the frame by only about 0.5 ms (kept).
- A page fault on a guarded block cost about 16 µs of the writing thread, so
  700 faults a frame are about 11 ms of application threads.
- Letting the GPU read the mirror straight from system memory, instead of
  copying it into VRAM, made the GPU 4-8 ms slower per frame. Keep hot buffers
  in VRAM; place them in pooled heaps by the tile.
- A scheme that compares nothing and reads nothing back is only correct if
  every CPU write is announced; when its upload memory ran out, a comparison
  implementation lost the device.
- Runs with under about 3 GB of free RAM are not comparable. A working-set
  floor changed nothing measurable.

## Lessons

### L1: Measure copies in ms per MB, and split finding from moving

The copy step on the submission thread was timed as one figure, with the bytes
it copied:

- **MEASURED** 84.7 MB per frame in 15.92 ms (mean of 139 one-second windows
  from 4 runs; run means 15.38-16.32 ms and 78-90 MB).
- **DERIVED** 15.92 / 84.7 = 0.188 ms per MB end to end (5.3 GB/s). A fit over
  the windows: `copy ms = 2.79 + 0.155 x MB`, R² 0.84. The slope (6.5 GB/s) is
  far below what a memory copy reaches, so most of the slope is not bytes.
- **MEASURED** Sub-timers: the plain memory copy took 13.49 ms summed over
  threads for 71.3 MiB.
- **DERIVED** 5.5 GB/s per thread and about 31 GB/s over the 5.6 threads that
  ran it, already at the floor of 2.4-3.4 ms for 85 MB that chapter 04 gives.
  Per 64 KB block, about 2.1 µs of the submission thread's wall time went to
  moving bytes and about 5.4 µs to finding them.
- **MEASURED** A comparison implementation of the same job copied 45.4 MB in
  7.86 ms (0.173 ms per MB). Its cost per MB was within 9 % of ours; the gap of
  8 ms was the volume.

The copy back (data the GPU wrote, fetched for the CPU) shows how a
"ms per MB" figure goes wrong when it divides by the wrong volume:

- **MEASURED** 5.81 ms a frame for 1.36 MB written back. But 10.3 MB were
  fetched from the GPU in 274 pieces, 2,562 pages of 4 KB compared and 1,287
  found changed.
- **DERIVED** 0.57 ms per fetched MB, not about 5 ms per written MB. Fit:
  `back ms = 0.18 + 0.548 x fetched MB`, R² 0.79. It ran on its own thread that
  the submission thread did not wait for, so it was not on the frame's path
  ([chapter 03, L6](03-cpu-gpu-sync.md#l6-work-on-another-thread-is-free-only-if-nobody-waits-for-it)).

Log three numbers for every copy path: MB moved, the unit of change found
(blocks or pages), and the time to find it, separately from the time to move it.

### L2: The volume is granularity; the size of the tracking unit decides it

- **MEASURED** Of 71.4 MiB refreshed per frame, 64.1 MiB came from memory
  tracked by 64 KB guard blocks and 7.2 MiB from memory tracked by the OS write
  watch in 4 KB pages. The guards noted 1,037 blocks a frame.
- **DERIVED** 64.07 MiB / 1,037 blocks = 63.2 KiB per noted block
  (correlation 0.994): every write note cost the whole 64 KB block, even when
  the application had changed a few bytes of it.
- **MEASURED** Of the bytes refreshed, 13-16 MB of changed 4 KB pages per frame
  were sent to the GPU, in 8,000-9,300 ranges.

One change moved a large heap (185 MB) from guarded views to private memory
under the OS write watch, so it was tracked in 4 KB pages instead of 64 KB
blocks:

- **MEASURED** Guard faults 750 to 440 a frame, fault-handler time 10.4 to
  4.8 ms (summed over threads), its lock wait 2.7 to 0.2 ms, guard-tracked MB
  64 to 34.
- **MEASURED** The submission thread's write-watch queries grew from 4.03 to
  8.01 ms a frame: the heap was now asked about there. Copies fell 1.2-3.5 ms,
  and 2-3 ms reappeared elsewhere on the same thread.
- **MEASURED** Frame: -2.10, -0.18, -0.20, -0.97 ms in 4 pairs (mean -0.86);
  no gain on top of the write-site fix in L4. Verdict: **neutral**, not kept.

A finer unit cuts bytes and faults, but it moves the cost of finding to
whichever thread asks. Check which thread pays before you count a saving.

### L3: Guard the cold, ask only about the hot

The OS write-watch query walks every page of the range it is asked about,
written or not.

- **MEASURED** The submission thread walked about 1,880 MB a frame in about
  225 queries (4.27 ms), 88 % of it in one 2.2 GB allocation, to find a few MB
  written.
- **MEASURED** A census run (counters only, no behaviour change): of the
  1,878 MB walked, 103 MB (5.5 %) lay in 64 KB blocks written in the last few
  frames ("hot"); 1.3 blocks a frame turned from cold to hot.
- **DERIVED** From a fitted cost of 1.18 µs per MB walked and 3.6 µs per query,
  the query time would fall from 3.69 to 1.52 ms if only hot blocks were
  asked about.

The design: a block not written for N frames is made read-only ("cold") and
needs no query, because its first write faults once and turns it hot again.
At the turn to cold, protect first and then query the block once more with a
reset, so a write between the last query and the protection is not lost.

- **MEASURED** With it, the walk fell from 1,878 to 352-362 MB a frame; 498 of
  535 MB of watched memory stayed cold; 0.2 fault openings a frame.
- **MEASURED** Preparing time on the submission thread -1.9 ms and its busy
  time -2.1 ms, lower in 8 of 8 pairs. Frame -0.35 to -0.75 ms (8 vs 8, not
  significant); about -0.5 ms over 12 vs 12. Verdict: **kept**.
- **DERIVED** The small frame gain is the loop of
  [chapter 02, L3](02-frame-loop-math.md#l3-two-frames-in-flight-make-a-loop-and-the-loop-halves-every-saving):
  the frame moved by 0.2-0.4 ms per ms of submission work.

The opposite and the extreme did not work:

- **DERIVED** Guarding the whole 2.2 GB allocation instead of watching it
  (from a census of the same runs): about 1 ms less on the submission thread,
  about 3.7 ms more fault time on application threads. Verdict: **dropped**.
- **MEASURED** Leaving blocks that fault every frame unguarded: a census found
  36 % of faults on blocks that also faulted the frame before, and leaving
  open the blocks that faulted 3 or 7 frames in a row would have added
  49-56 MB of copies a frame to about 65 MB. Not built ([chapter 04, L3](04-barriers-and-memory.md#l3-tracking-cpu-writes-with-page-guards-costs-faults-every-frame)).
- **MEASURED** A rule keyed to ranges the application had released: only
  3.9-4.6 % of the queried ranges and 0.4-1.7 % of the copied MB fell inside
  them. Verdict: **dropped** before a speed test.

Two smaller changes to the "did it change?" step:

- **MEASURED** Spreading the per-copy checks over helper threads once there
  were 32 or more: the submission thread's check time 1.02 to 0.16 ms a frame;
  steady frame 45.0 to 43.7 ms in one in-run A/B pair. Verdict: **kept**.
- **MEASURED** A list of dirty ranges for the GPU-side copies instead of a
  scan for them: that step went from 1.6-3.7 to 0.2-1.2 ms a frame in 12
  same-scene pairs; frame -1.0 ms in one in-run A/B, -0.5 ms in a release run,
  neutral in a second in-run A/B. Verdict: **kept** (not slower), no win claimed.

The [dirty-page-upload](https://github.com/M-Rocchinotti/dirty-page-upload)
crate in [chapter 08](08-tools.md#dirty-page-upload) is a small, standalone
version of "upload only changed pages" with this hot/cold policy.

### L4: A page fault costs the writing thread, not yours

- **MEASURED** 738 guard faults a frame cost 11.7 ms in the handler, summed
  over the application's threads (outside the copy timer). In another run,
  548.5 faults cost 8.92 ms; in a third, 505-520 faults cost 6.0 ms in the
  handler plus 3.85 ms waiting for its shared lock.
- **DERIVED** About 16 µs per fault including the handler, before lock waits
  (11.7 ms / 738, 8.92 ms / 548.5).
- **KNOWN** A fault on a protected page is a kernel round trip plus a
  protection change; each protection change on a shared mapping can cost
  more (TLB invalidation on other cores).

The cheapest fault is the one the application never takes. Two stores in the
application's per-frame code rewrote a flag byte every frame, mostly with the
value it already had, and each first store faulted on a guarded block. They
were changed at load time to read the byte first and store only when it
would change:

- **MEASURED** 4 runs: frame 40.6, 40.6, 39.7, 40.7 ms against bases of
  41.1-42.3 ms; submission thread busy 35.5-36.5 ms against 37.3-38.5 ms.
  Verdict: **kept**.

Count faults per frame by the code address that took them. A few sites can
cause most of the faults.

### L5: Do not let the GPU read hot data from system memory

**KNOWN** A GPU reads system memory over PCIe, with much less bandwidth and
much more latency than its own VRAM. The idea of skipping the copy by letting
shaders read the application's memory in place is tempting; it was measured
three times:

- **MEASURED** Reading the mirror in place where possible: only 20 regions
  (100 MB) qualified, 3,516 were turned down. GPU time +4-8 ms per frame in
  every draw-count bin; frame 58.0 against 50.6 ms. Private memory 31.8 against
  30.3 GB: no RAM saved either. Verdict: **dropped**.
- **MEASURED** A wider in-place mode with 81 regions (384 MB): frame 123-137 ms
  against 50-63 ms. Verdict: **dropped**.
- **MEASURED** Placing one 174 MB constants region in system memory for the
  GPU to read: from 66-70 ms to 160-300 ms a frame. With that buffer left in
  VRAM, the regression was gone. Verdict: **dropped**.

The reverse direction paid off:

- **MEASURED** Keeping the mirrored regions in VRAM as far as the budget
  allowed: the distinct system memory read by GPU lists fell from 314-755 MB
  to 0 MB; the GPU's list time from a median of 62.8 to 50.0 ms; light scenes
  +2.5 frames per second. Cost: VRAM at 13.5 of 14.5 GB of budget, and the
  lowest free RAM fell to 0.5 GB while loading. Verdict: **kept**.
- **MEASURED** With resizable BAR, the CPU wrote those regions directly into
  CPU-visible VRAM (4.0 GB moved off system memory): about 2.7 ms less at low
  draw counts, one run each. Verdict: **kept**.

Reads of write-combined memory are covered in
[chapter 04, L2](04-barriers-and-memory.md#l2-never-read-write-combined-memory-on-the-cpu).
Here the CPU side of every copy was a custom heap with
`D3D12_CPU_PAGE_PROPERTY_WRITE_BACK` (cached), and the GPU pulled the changed
ranges with `CopyBufferRegion`. Only fills went straight into upload memory,
and the regions in CPU-visible VRAM above were written there directly.

### L6: Pool VRAM and place by the tile

**KNOWN** `CreatePlacedResource` puts a resource at an offset in a heap you
created; one heap can hold many resources, and memory you do not place is
not used.

- **MEASURED** The GPU sides of the mirrored regions were placed tile by tile
  in pooled heaps, only where the region was used: 894 live regions held
  2,634 MB of tiles (3,664 MB if allocated whole) early in a run, and 995 held
  2,847 MB (4,180 MB whole) at its end; the pool heaps were 3,136 MB, and no
  tile request was refused.
- **DERIVED** 1.03-1.33 GB of VRAM saved against whole allocations (28-32 %).
  Verdict: **kept**.
- **MEASURED** Other VRAM held for nothing: 1.4 GB of host textures that
  nothing held any more, and 1.9 GB not used in 3,000 frames.

VRAM headroom decides how much of the mirror can stay out of system memory
(L5), so pooling is a speed lever too, not only a memory one.

### L7: Memoise descriptor tables and reuse slots, but count the hits first

Every draw needs descriptor tables. Building them was the largest part of
translating a draw.

- **MEASURED** Remembering a built table and reusing it when its inputs were
  the same: translation time summed over threads, median of the logged
  values, 301 against 321 ms (-6 %); frame -0.6 to -1.0 ms over 13 in-run
  phases. Verdict: **kept**.
- **MEASURED** A memo for freshly built tables rarely hit (1,000-1,300 tables
  kept against 13,700-15,400 built) and made translation 9 % slower. Verdict:
  **dropped**.
- **MEASURED** Building fresh tables in blocks with one bulk copy instead of
  one copy each: 4,284 of 15,633 tables took that path; translation 284.6
  against 288.05 ms summed (another parse of the same run: 302.6 against
  301.75). Verdict: **dropped** (neutral).

Dynamic slots for per-draw tables came from one ring in a shader-visible heap:

- **MEASURED** One lock per request, 349-418 ns per request at 14,800-21,150
  requests a frame; a check mode found 0 clashes and 0 missed releases.
  Verdict: **kept**.
- **DERIVED** 5.2-8.8 ms a frame summed over the translating threads, all
  behind one lock: the next target once the ring is correct.
- **MEASURED** Ring size 262,144 slots: 126,444 and 71,240 tables refused in
  two runs (fill 100 %). 458,752 slots: 0 refused, peak fill 39.7 %, also over
  a 20-minute run at a higher demand (29,642 tables asked a frame). The old
  default refused up to 529 tables a frame in heavy scenes. Verdict: **kept**
  at 458,752.

A refused table is a draw that is dropped or delayed. Log requests, refusals
and peak fill for every ring, and size it from the peak, not the mean.

### L8: Pipelines in memory: what it costs to keep them and to drop them

[Chapter 05](05-pipelines.md) covers when to compile. On the memory side:

- **MEASURED** The pipeline library file (1.05 GB) was mapped, read and let go:
  0 MB of it stayed in RAM, and 6.3 GB of mappings had been trimmed over one
  long run. The driver's own shader cache file showed as an 8 GB view with
  0.64 GB resident.
- **MEASURED** Saving the library only at exit instead of during play: 0 saves
  during play against 6; worst window 56.8 ms against 59.0-60.6 ms in the
  bases. Verdict: **kept** (neutral on the mean).
- **MEASURED** Compiling ahead together with that: a first version had a bug
  and put 82 % of windows over 66 ms; the fixed one measured -3.4 and -1.1 ms
  on old bases, then +1.1 ms in a 2-vs-2 test. Verdict: **neutral**, not kept.
- **GUESS** Dropping compiled pipeline objects from host memory to disk blobs
  pays when everything is compiled up front (a comparison implementation
  built about 90,500 pipelines and kept a 5.1 GB cache). With compile on
  first bind, about 4,300 pipelines were live, and a dropped pipeline that is
  needed again costs a load or a compile (100-1,700 ms from "asked" to
  "compiled" in [chapter 05, L2](05-pipelines.md#l2-compile-on-first-bind-means-stutter-and-the-stutter-clusters)).
  Not built.

### L9: Free RAM decides whether a run can be trusted

- **MEASURED** An unrelated 18.4 GB job on the same machine: runs with a median
  of 0.6-0.9 GB free RAM took 43.2-45.7 ms a frame, bases with 6.2-6.6 GB free
  took 38.4-39.7 ms. A change first judged about 5 ms slower under that
  pressure measured 38.6 and 40.2 against 38.6 and 38.4 ms with clean RAM.
- **MEASURED** The cold-guard change of L3 first looked worse (43.3 against
  41.9 ms) while free RAM fell from about 6 to about 4 GB over an evening.
  Judged again at 5.2-6.8 GB free, its submission work was lower in 8 of 8
  pairs.
- **MEASURED** A background script grew from 1.8 to 7.1 GB within a minute; in
  that minute the application's working set fell from 23.0 to 16.6 GB, with
  0.6-1.0 GB of RAM free.
- **MEASURED** A working-set floor (asking the OS to keep at least 20 GB of the
  process in RAM): frame median 0.0 ms over 12 in-run phases; windows over
  66 ms 1 against 3, too few to judge. In play the working set was 22-24 GB,
  above the floor, so the floor held nothing in. Verdict: **neutral**.
- **MEASURED** A forced working-set cap trimmed the working set from 23.7 to
  15.2 GB in 7 seconds; 1.8 frames a second and a longest frame of 547 ms,
  against 9.3 frames a second and 200 ms without the cap. Verdict:
  **dropped** outside small-memory tests.
- **MEASURED** Page-fault bursts at low free RAM were mostly soft: one burst of
  482,000 faults in a second came with only 17 MB/s of disk reads.

Rule: log free RAM (median and minimum) and page faults for every run, and
call a run void below about 3 GB free. This rule is the reason for the
[resource-watch](https://github.com/M-Rocchinotti/resource-watch) tool in
[chapter 08](08-tools.md#resource-watch).

### L10: "Nothing compared, nothing read back" needs every CPU write announced

A cheaper design writes the CPU's data straight into upload memory without
comparing it with the last copy, and never copies GPU writes back. It drops
both the compare and the copy back of L1. It is correct only if the layer
learns of **every** CPU write before the GPU work that reads it.

- **MEASURED** A comparison implementation that worked this way logged that it
  had no upload memory left and that a range had not gone up; 0.1 s later the
  device was removed (`DXGI_ERROR_DEVICE_REMOVED`). It crashed twice in one
  session.
- **GUESS** The range that did not go up left the GPU reading stale or missing
  data. The same happens silently, without a crash, when a write is never
  announced.

Before you adopt such a scheme: keep a debug check that compares the GPU copy
with its CPU source, and treat "no upload memory" as a reason to wait or to
fall back to a copy, never to skip the range. Here it was not built.

### L11: The ledger

| item | what changed | number | verdict | label |
|---|---|---|---|---|
| Guard the cold, ask only about the hot | query only hot blocks | busy -2.1 ms (8 of 8), frame about -0.5 ms | kept | **MEASURED** |
| Write-site fix | two per-frame stores check before writing | frame 39.7-40.7 against 41.1-42.3 ms | kept | **MEASURED** |
| Spread change checks over helpers | from 32 checks up | check time 1.02 to 0.16 ms | kept | **MEASURED** |
| Dirty list for GPU-side copies | list instead of scan | step 1.6-3.7 to 0.2-1.2 ms, frame -0.5 to -1.0 ms | kept (no win claimed) | **MEASURED** |
| Mirror in VRAM, resizable BAR | regions on the GPU, CPU writes into VRAM | list time 62.8 to 50.0 ms | kept | **MEASURED** |
| Pooled, placed VRAM by the tile | place only used tiles | 1.03-1.33 GB of VRAM saved | kept | **DERIVED** |
| Descriptor table memo | reuse a table with the same inputs | translation -6 %, frame -0.6 to -1.0 ms | kept | **MEASURED** |
| Slot ring, 458,752 slots | one ring, larger | refusals to 0 | kept | **MEASURED** |
| Save the pipeline library at exit | no saves during play | worst window 56.8 against 59.0-60.6 ms | kept (neutral mean) | **MEASURED** |
| Private heap, 4 KB tracking | heap out of the guards | faults 750 to 440, frame mean -0.86 ms | neutral | **MEASURED** |
| Compile pipelines ahead | with saving at exit | -3.4 / -1.1, then +1.1 ms | neutral | **MEASURED** |
| Working-set floor 20 GB | keep the process in RAM | frame median 0.0 ms | neutral | **MEASURED** |
| Guard the whole big allocation | no OS queries there | -1 ms on one thread, +3.7 ms on others | dropped | **DERIVED** |
| Rule for released ranges | refresh by release | at most 1.7 % of copied MB | dropped | **MEASURED** |
| GPU reads system memory in place | no copy | GPU +4-8 ms; frame up to 123-137 ms | dropped | **MEASURED** |
| Large constants region in system memory | no copy for 174 MB | frame 66-70 to 160-300 ms | dropped | **MEASURED** |
| Memo of fresh tables | memo per new table | translation +9 % | dropped | **MEASURED** |
| Bulk table copies | one copy per table | 284.6 against 288.05 ms summed | dropped | **MEASURED** |
| Forced working-set cap | trim to a cap | longest frame 547 against 200 ms | dropped | **MEASURED** |
| Nothing compared, nothing read back | no compare, no copy back | device removed when upload memory ran out | not built | **MEASURED** |

## Checklist

- [ ] Log MB moved, units of change found, and finding time apart from moving
      time, for every copy path and for the copy back.
- [ ] Divide copy-back time by the MB fetched, not by the MB written.
- [ ] Choose the tracking unit on purpose (4 KB or 64 KB) and log the bytes
      read per write note.
- [ ] Keep cold memory guarded and ask the OS only about hot memory; protect
      before the last query at the turn to cold.
- [ ] Log faults per frame, handler time and lock waits, by code address.
- [ ] Keep hot buffers in VRAM; never let shaders read large buffers from
      system memory.
- [ ] Place GPU memory in pooled heaps, only where it is used.
- [ ] Log requests, refusals and peak fill for every descriptor ring.
- [ ] Count memo hits before keeping a memo.
- [ ] Log free RAM (median and minimum) per run; void runs under about 3 GB.
- [ ] Before "nothing compared, nothing read back": a debug compare against
      the CPU source, and no skipped range when upload memory runs out.

## Not measured

- What the 20.7 MB of reads per frame from memory the application had asked
  to be write-combined cost the copy threads.
- RAM held by live pipeline objects, and the frame cost of dropping and
  recreating them.
- A fix that removes the per-slot work nobody reads in the slot ring (built,
  never judged).
- The frame effect of the cold-guard change once the second loop of chapter
  02 is no longer the bound.
- The VRAM a larger descriptor ring costs.
