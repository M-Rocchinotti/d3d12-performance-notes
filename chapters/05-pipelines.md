# 05. Pipelines

When to compile pipeline state objects, how to cache them, and why the
first minute of a run looks so different from the rest.

## In short

- Two strategies, two costs:
  **compile everything up front** = long first load, smooth play;
  **compile on first bind** = no wait at load, stutter while playing.
- A frame that waits for a pipeline produced almost every spike: 54 of 55
  seconds over 66 ms, all in the first minute.
- Cache on disk (`ID3D12PipelineLibrary` or cached blobs), and expect the cache
  to go stale with every driver update and every change of your shader
  compiler or its settings.
- The driver keeps its own shader cache with its own size limit. It can hide a
  cold cache in your tests, and it can be too small for a large pipeline set.

## Lessons

### L1: The pipeline set is large, the used set is small

- **MEASURED** The application created **88,643** pipelines while loading
  (counted from the cache files), from 19,134 shaders in 15,081 shader sets
  and 1,549 different graphics states. A play session drew with about
  **4,300** of them.
- **KNOWN** On a PC each pipeline needs a driver compile for the installed
  GPU, because the driver turns the shaders' intermediate code into machine
  code for that GPU (D3D12 documentation on pipeline state objects and
  caching).
- **MEASURED** A warm-up tool compiled 5.3-6.0 pipelines a second with
  16 processes on an otherwise idle machine.
- **DERIVED** At that rate the whole set would take 88,643 / 6.0 to
  88,643 / 5.3 seconds, about **4.1-4.6 hours**. Compiling everything at
  first start was not an option for this set with that compiler speed.
- **MEASURED** A comparison implementation of the same job compiled about **90,500** pipelines before play on its first
  start and kept a 5.1 GB cache. During play its present times were 21 ms at
  the median, 36-37 ms at the 95th and 42-47 ms at the 99th percentile
  (different route and settings, so not a speed comparison).

### L2: Compile on first bind means stutter, and the stutter clusters

- The layer's first design waited for a missing pipeline: up to 500 ms per
  frame, and up to 10 s for a full-screen pass (its wait limits).
- **MEASURED** 54 of 55 seconds slower than 66 ms lay in the first 20-60 s of
  a run; 54 of them had draws waiting for pipelines (100-1,700 ms from "asked"
  to "compiled"); correlation 0.95 between frame time and pipeline wait.
- **MEASURED** After the first 60 s only 6 of 1,096 seconds had a pipeline
  wait.

If you cannot compile everything up front, decide per pipeline class what a
frame does while the pipeline is missing:

| class | count | drawn in a session | if skipped for a few frames | choice |
|---|---|---|---|---|
| materials (vertex + pixel) | 54,148 | 704 | object missing, or present in one pass and not the next | skip the draw |
| materials (mesh + pixel) | 29,851 | 2,240 | the same | skip the draw |
| full-screen passes | 1,956 | 107 | black or unlit frame; a one-off table fill lost for the whole run | never skip; build during loading |
| compute | 2,734 | 1,330 | stale output for those frames; a one-off bake lost | skip, but build one-off passes during loading |

**MEASURED** Counts from the cache files of one session.

Substitutes are dangerous: a "sibling" pipeline with the same shaders but a
different blend, depth-write or stencil state draws wrong (an opaque blob for
glass, holes in depth). Only states that differ in cull mode or depth bias
were judged safe to substitute.

### L3: Compiler threads need priority, and saving must not block them

What the first design did, and what that cost:

- Compiler threads ran at the lowest priority on cores that were busy with
  translation work.
- **MEASURED** Time from "a draw asked for this pipeline" to "compiled":
  75th percentile 0.8 s, 90th percentile 5.6 s.
- Every compiler thread stored its pipeline in the library and saved the
  library after every pipeline; every 20 s one of them serialised the whole
  1.13 GB library while holding the library's lock, and the others stood
  behind it.

What was changed in the design: a few compiler threads at normal priority on
fast cores for pipelines a draw is waiting for, the rest at low priority for
work ahead; one background thread that saves the library rarely, and never
while a draw is waiting.

- **MEASURED** Compiling ahead plus saving the library only at exit: -3.4 ms
  and -1.1 ms against interpolated bases on an older build (single runs),
  then +1.1 ms in a 2-vs-2 test on a newer build. Not confirmed as a win.
- **MEASURED** An earlier version of the same idea had a bug and put 82 % of
  seconds over 66 ms. A rerun of the base right after it was fine, so the
  regression was real and not the machine.

### L4: Your cache goes stale more often than you think

- **KNOWN** `ID3D12Device1::CreatePipelineLibrary` refuses a library written
  by another driver or for another adapter (`D3D12_ERROR_DRIVER_VERSION_MISMATCH`,
  `D3D12_ERROR_ADAPTER_NOT_FOUND`). Plan for an empty library after every
  driver update.
- If your pipeline names hash the translated shader code and the root
  signature, every change of your shader compiler or of a setting that
  changes its output renames every pipeline.
- **MEASURED** One switch changed cache keys on every run: pipelines still
  being compiled stayed at a median of 1,320 and 906 per log line (0 normally),
  and 26 of 54 and 6 of 41 seconds were over 66 ms. It looked like a slowdown
  of the switch; it was a cache that never settled.
- **MEASURED** In the second run of that switch the shader cache hit 3,583
  times and missed 496 times (shaders the first run never reached); the library
  grew 3.66 to 3.79 to 3.85 GB over three runs.

A minimal library pattern (MIT, see `LICENSE`):

```cpp
// Keep `blob` alive as long as `library`: the library does not copy it.
Microsoft::WRL::ComPtr<ID3D12PipelineLibrary> library;
HRESULT hr = device1->CreatePipelineLibrary(blob.data(), blob.size(), IID_PPV_ARGS(&library));
if (hr == D3D12_ERROR_DRIVER_VERSION_MISMATCH || hr == D3D12_ERROR_ADAPTER_NOT_FOUND ||
    hr == E_INVALIDARG) {
    blob.clear();  // stale or corrupt: start empty
    hr = device1->CreatePipelineLibrary(nullptr, 0, IID_PPV_ARGS(&library));
}
if (FAILED(hr)) {
    library.Reset();  // e.g. DXGI_ERROR_UNSUPPORTED: compile without a cache
}

// `name` must identify the whole desc: StorePipeline refuses a name that is
// already in the library (E_INVALIDARG), and LoadGraphicsPipeline fails when
// the desc differs from the stored one. Put a hash of the desc in the name.
Microsoft::WRL::ComPtr<ID3D12PipelineState> pso;
if (!library || FAILED(library->LoadGraphicsPipeline(name, &desc, IID_PPV_ARGS(&pso)))) {
    // Not in the library: compile, then remember it.
    hr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
    if (FAILED(hr)) {
        return hr;  // the desc itself is bad; nothing to cache
    }
    if (library && SUCCEEDED(library->StorePipeline(name, pso.Get()))) {
        dirty = true;  // save later, on a background thread, not now
    }
}

// Later, rarely, off the hot path:
if (library && dirty) {
    std::vector<uint8_t> out(library->GetSerializedSize());
    if (SUCCEEDED(library->Serialize(out.data(), out.size()))) {
        // write `out` to disk, then dirty = false
    }
}
```

### L5: The driver's own shader cache hides cold runs and has a size limit

- **MEASURED** The driver's shader cache folder held 93 entries and 6.9 GB on
  disk. In memory it showed as an 8 GB mapped view, of which 0.64 GB was
  resident.
- **MEASURED** A run with the layer's own pipeline library emptied had no deep
  stalls: the driver still had the compiled code. That run was not a cold run.
- **KNOWN** Drivers limit the size of their shader cache, and some let the user
  set the limit in their control panel. A pipeline set whose compiled code is
  larger than that limit is evicted and recompiled.
- **GUESS** With a 5.1 GB cache for one application (L1), a small default
  driver cache limit would evict part of the set between sessions.

## Checklist

- [ ] Count your pipeline set and the set a session really uses.
- [ ] Decide per class: build at load, or skip while missing; never silently
      skip full-screen passes or one-off passes.
- [ ] Compiler threads for "a draw is waiting" at normal priority on fast cores.
- [ ] Save the cache rarely, on a background thread, never under a lock that
      compiler threads need.
- [ ] Treat driver updates and shader-compiler changes as "cache empty".
- [ ] For cold tests, clear the driver's shader cache too, and say so.
- [ ] Log "pipelines still being compiled" every second.

## Not measured

- The compile time of the whole set in the comparison implementation (only its
  pipeline count and cache size are known).
- How much of the warm-up slowdown (chapter 01) is CPU contention with compiler
  threads rather than waits for pipelines.
- The driver cache's actual eviction behaviour at its size limit.
