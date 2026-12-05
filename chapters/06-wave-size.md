# 06. Wave size

Shaders written for 64-lane waves (wave64) running on hardware or a translation
that gives them 32-lane waves (wave32): what breaks, the ways to map one onto
the other, and what the mapping cost.

## In short

- Code that silently assumes 64 lanes breaks on 32: ballots and lane masks,
  lane indices over 31, per-wave shared-memory layouts, and "lockstep" code
  that skips barriers inside a wave.
- A translator has three choices for such a program: refuse it (the draw is
  dropped), run it in a form that is exact for 32 lanes, or run two original
  lanes in each host lane ("pair-in-lane").
- **Cost** of the mappings in the workload behind these notes: not measurable
  (under 0.14 ms a frame for one program; medians equal within noise).
- **Picture**: faults seen after a change of form were often run-to-run
  variation; the same settings gave right and wrong colours in different runs.
  Judge wave mappings over several runs.
- Lint your HLSL for wave-size assumptions:
  [hlsl-wave-size-lint](08-tools.md#hlsl-wave-size-lint).

## Lessons

### L1: Know what the hardware gives you

**KNOWN** (D3D12 and HLSL documentation):

- `D3D12_FEATURE_DATA_D3D12_OPTIONS1` reports `WaveLaneCountMin` and
  `WaveLaneCountMax`. Some GPUs run only 32-lane waves, some can run 32 or 64,
  some run smaller waves.
- `WaveGetLaneCount()` returns the lane count of the current wave at run time.
- Shader Model 6.6 adds `[WaveSize(N)]` for compute shaders; pipeline creation
  fails when the device cannot run that size. Shader Model 6.8 adds a range
  form, `[WaveSize(min, max, preferred)]`.
- `WaveActiveBallot` returns a `uint4` (128 bits), so a ballot is correct for
  any wave size up to 128 as long as the code reads all four parts.

```hlsl
// Wrong on 32-lane hardware: assumes lanes 32..63 exist.
uint4 b = WaveActiveBallot(hit);
uint64_t mask = (uint64_t(b.y) << 32) | b.x;   // b.y is always 0 on wave32
bool allHit = (mask == 0xFFFFFFFFFFFFFFFFull);  // never true on wave32

// Right: let the intrinsic decide; it covers exactly the active lanes.
bool allHit2 = WaveActiveAllTrue(hit);
```

### L2: What breaks when wave64 code runs on 32 lanes

- **Masks and ballots** stored in 64-bit integers, or "all 64 bits set" tests.
- **Lane indices**: `WaveReadLaneAt(x, 40)`, or reading lane `i + 32`.
- **Per-wave shared memory**: `groupshared` arrays indexed by
  `groupIndex / 64` give two 32-lane waves the same slot.
- **Lockstep assumptions**: code that skips `GroupMemoryBarrierWithGroupSync`
  because "the 64 threads of a wave run together". On 32 lanes the two halves
  race.
- **Prefix and reduce operations**: `WavePrefixSum` and `WaveActiveSum`
  silently cover 32 lanes, not 64.
- **Lanes past the dispatch count**: when a translated program knows its real
  thread count only after a group barrier, extra lanes may run.
  **MEASURED** 6 warnings of that kind in one run, for 2 programs.

### L3: Three ways to map a wave64 program onto wave32

1. **Refuse**: the pipeline is not built and its draws or dispatches are
   dropped. **MEASURED** At the start, 7 wave64 programs did not translate and
   their work was dropped.
2. **Exact 32-lane form**: rewrite the cross-lane operations so that the
   result is the same with 32-lane waves (for example with group-shared memory
   and barriers for the parts that need all 64 lanes).
3. **Pair-in-lane**: each host lane runs two of the original lanes, so a
   32-lane wave carries all 64. Registers per lane double, and every cross-lane
   operation combines the two halves inside the lane before crossing lanes.

- **MEASURED** With forms 2 and 3 in place, every one of those programs
  translated, with no device removal and no refused pipeline.
- **GUESS** Pair-in-lane costs occupancy (twice the registers per lane) and
  should be slower for register-heavy programs; it did not show here because
  these programs were a small part of the GPU frame.

### L4: Measure the cost; it was smaller than feared

- **MEASURED** One program in the exact 32-lane form: under 0.14 ms a frame.
- **MEASURED** A heavy shadow compute pass in pair-in-lane form against its
  other form, 2 runs each, frame medians: one form 51.9 and 49.9 ms, the other
  52.1 and 47.1 ms, inside the noise. No GPU program cost more than 0.7 ms a
  frame in that workload.
- **DERIVED** So the choice of form is a correctness question here, not a
  speed question.

### L5: Blame the form only after several runs

- **MEASURED** With identical settings (one program moved from pair-in-lane to
  the exact 32-lane form), one run showed correct skin on a character and the
  next run multicoloured noise on the same character: run-to-run variation,
  not the setting.
- **MEASURED** Pale, glowing eyes on characters appeared with that program in
  either form, so its form was not the cause.
- **MEASURED** A clothing material turned black in one run after a change of
  the form list. The same fault later showed in 4 of 44 runs, base runs without
  any change included, so that run was no evidence against the form.
- **MEASURED** A shadow fault (stair-step tiles) stayed the same in both forms,
  which ruled the wave mapping out as its cause.

Rules: choose the form per program, keep a list of exceptions, take screenshots
at fixed points in several runs per setting (chapter 01, L9), and use a form
switch as a cheap experiment to rule wave size in or out as the cause of a
visual fault.

## Checklist

- [ ] Query `WaveLaneCountMin` / `WaveLaneCountMax` and log them.
- [ ] Grep shaders for 64-bit masks, lane indices over 31, `/ 64`, and missing
      barriers between halves of a 64-lane "wave".
- [ ] Use `[WaveSize]` where a program really needs a size, and handle the
      pipeline-creation failure.
- [ ] Keep a per-program list of forms and exceptions; judge pictures over
      several runs.
- [ ] Measure the GPU cost of each form per program before choosing for speed.

## Not measured

- Occupancy and register counts of the pair-in-lane form on the GPU.
- Whether the remaining colour faults came from wave mapping or from other
  translation steps (only some were ruled out by switching forms).
