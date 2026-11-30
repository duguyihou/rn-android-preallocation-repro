# Android view preallocation depends on where the frame tick falls

A reproduction for React Native on Android with the New Architecture.

A view is preallocated only if the UI thread's frame callback runs between
the moment JS creates its shadow node and the commit. A render that finishes
inside one frame interval gets no preallocation: every view is created
inside the mount batch. A slower render of the same tree gets most of its
views created ahead of time, so its mount batch is several times shorter.

In other words, adding JavaScript work to a render makes its mount faster.

## What the app does

`App.tsx` mounts and unmounts one screen of 21 plain `View`s, 39 times, in
three phases of 13 mounts:

| Mounts | Phase | Render |
|---|---|---|
| 1–13 | fast | nothing added |
| 14–26 | slow | 0.3 ms of busy work in each cell's render, about 6 ms a screen |
| 27–39 | fast again | nothing added, to rule out a warm-up effect |

Nothing but the busy work differs between the phases. The app has no
dependencies beyond `react` and `react-native` 0.88.1.

## Running it

A release build on a device, with `adb` on the `PATH`:

```sh
npm install
cd android && ./gradlew :app:assembleRelease && cd ..
adb install -r android/app/build/outputs/apk/release/app-release.apk
```

Record a Perfetto trace of one launch (18 s; the app starts mounting 3 s
after launch and finishes about 11 s later):

```sh
mkdir -p traces
trace/record.sh traces/run-1.pftrace
```

Summarise it:

```sh
python3 -m venv .venv && .venv/bin/pip install perfetto
.venv/bin/python trace/analyze.py traces/run-1.pftrace
```

The trace can also be opened in <https://ui.perfetto.dev>: on the app's main
thread, look at each `IntBufferBatchMountItem::mountViews` slice that has an
`INSERT numInstructions=21` child, its `CREATE numInstructions=…` child, and
whether a `MountItemDispatcher::premountViews` slice comes just before it.

## Results

Galaxy S25 (SM-S931B), Android 17, 120 Hz, React Native 0.88.1, release
build, three launches. Medians over the 13 mounts of each phase:

| | fast | slow | fast again |
|---|---|---|---|
| JS thread time before the mount | 5.3–5.6 ms | 10.1–10.5 ms | 5.2–5.4 ms |
| Mounts preceded by `premountViews` | 0, 0, 0 of 13 | 13, 13, 12 of 13 | 0, 0, 0 of 13 |
| `CREATE` instructions in the mount batch | 21 | 5–7 | 21 |
| `mountViews` duration | 3.5–5.1 ms | 0.99–1.06 ms | 2.6–3.4 ms |

Output of `trace/analyze.py` for one launch. Each mount is the JS thread's
run time in ms, `P` if a premount ran, the `CREATE` count, and the batch's
duration in ms:

```
traces/run-1.pftrace: 39 screen mounts
  fast       | JS before mount, median  5.4 ms | premounted  0 of 13 | CREATE in batch, median 21.0 | mount batch, median 5.11 ms
    6-c21:7.8  5-c21:4.7  6-c21:4.3  5-c21:4.0  5-c21:5.0  6-c21:5.8  5-c21:5.1  5-c21:3.2  6-c21:5.7  5-c21:5.3  5-c21:3.4  6-c21:5.3  5-c21:5.1
  slow       | JS before mount, median 10.5 ms | premounted 13 of 13 | CREATE in batch, median  7.0 | mount batch, median 1.06 ms
    10Pc7:1.1  11Pc6:2.2  11Pc7:1.2  10Pc9:1.3  11Pc7:1.0  11Pc7:1.1  10Pc5:1.1  10Pc9:0.8  10Pc5:1.0  11Pc7:1.0  10Pc5:1.7  10Pc5:0.9  11Pc8:1.0
  fast again | JS before mount, median  5.2 ms | premounted  0 of 13 | CREATE in batch, median 21.0 | mount batch, median 2.64 ms
    5-c21:4.1  6-c21:2.1  5-c21:2.6  5-c21:4.8  6-c21:2.3  6-c21:2.1  3-c21:4.2  6-c21:1.9  5-c21:3.7  5-c21:3.9  5-c21:2.1  5-c21:3.7  5-c21:2.6
```

The one slow-phase mount that was not premounted (third launch) is the one
whose render took 8 ms instead of 10–11: it fitted between two frame ticks,
and its batch carried all 21 `CREATE`s.

### React Native 0.89.0-rc.3

The [`rn-0.89.0-rc.3`](https://github.com/duguyihou/rn-android-preallocation-repro/tree/rn-0.89.0-rc.3)
branch is the same app on 0.89.0-rc.3. Same phone, release build, three
launches:

| | fast | slow | fast again |
|---|---|---|---|
| JS thread time before the mount | 8.2–8.4 ms | 12.3–12.9 ms | 8.1–8.4 ms |
| Mounts preceded by `premountViews` | 0, 0, 0 of 13 | 12, 13, 13 of 13 | 1, 0, 0 of 13 |
| `CREATE` instructions in the mount batch | 21 | 7–8 | 21 |
| `mountViews` duration | 3.1–3.7 ms | 1.08–1.16 ms | 2.4–3.8 ms |

The JS thread time is everything the thread ran in the 60 ms before the
mount batch, which includes the unmount a frame earlier, so it is longer
than the render alone.

## A fix, and how it was checked

`patches/preallocate-between-frames.patch` makes the first view queued ask
the UI thread to drain the queue and run the pre-mount items straight away,
without waiting for the next frame callback. On this branch
(`fix-verification`) the app builds React Native 0.89.0-rc.3 from the
sources in `node_modules` (see `android/settings.gradle`), so the patch
takes effect:

```sh
npm install
(cd node_modules/react-native && patch -p1 < ../../patches/preallocate-between-frames.patch)
cd android && ./gradlew :app:assembleRelease -PreactNativeArchitectures=arm64-v8a
```

The source build needs CMake 3.30.5 in the Android SDK and, without the
SDK's command-line tools, fails looking for `sdkmanager`.

Same phone, release builds from source, three launches of each, taken
alternately. Medians over the 13 mounts of each phase:

| | without the patch | with the patch |
|---|---|---|
| Fast phases: mounts preceded by `premountViews` | 0–1 of 13 | 13 of 13 |
| Fast phases: `CREATE` instructions in the mount batch | 21 | 0 |
| Fast phases: `mountViews` duration | 2.3–3.5 ms | 0.56–0.80 ms |
| Slow phase: `mountViews` duration | 1.10–1.17 ms | 0.45–0.49 ms |
| JS thread time before the mount, fast phases | 7.4–8.2 ms | 7.7–8.4 ms |
| `premountViews` time before the mount | 0 ms fast, 1.4–1.9 ms slow | 3.3–5.0 ms |

The views are created ahead of the mount in every phase and the mount
batch is four to five times shorter. The time spent creating them is not
smaller: about 4.5 ms in `premountViews` against 3 ms inside the batch. In
one trace of each build with CPU frequency recorded, the pre-mount work
between frames ran at a median of 0.56 GHz, against 1.36 GHz for pre-mount
work inside a frame callback, which would account for it; this app is idle
between mounts.

On a 60 Hz display the frame interval is 16.7 ms, so `SPIN_MS` in `App.tsx`
may need raising (to about 0.8) before the slow phase spans a tick.

## Why

Read in React Native 0.88.1; the same code is in 0.89.0-rc.3:

1. `FabricMountingManager::maybePreallocateShadowNode` (JS thread) only
   pushes the node onto `preallocatedViewsQueue_`.
2. The queue is drained in one place, on the UI thread, once per frame:
   `FabricUIManager.DispatchUIFrameCallback.doFrameGuarded` calls
   `mBinding.drainPreallocateViewsQueue()`.
3. `FabricMountingManager::executeMount` emits a `CREATE` for every tag the
   drain has not yet registered.

If the commit comes before the next frame callback, the queue is still
full, every view gets a `CREATE`, and the queued preallocations are dropped
as duplicates on the next drain.
