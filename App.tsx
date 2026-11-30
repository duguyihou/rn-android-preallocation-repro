/**
 * Reproduction: on Android (Fabric), views are preallocated only when a UI
 * frame tick falls between the creation of their shadow nodes and the
 * commit. A render shorter than one frame interval gets no preallocation.
 *
 * The app mounts and unmounts one screen of 21 plain Views, 39 times, in
 * three phases of 13 mounts:
 *
 *   mounts  1-13  fast render (nothing added)
 *   mounts 14-26  slow render (SPIN_MS of busy work in each cell's render)
 *   mounts 27-39  fast render again, to rule out a warm-up effect
 *
 * Nothing but the busy work differs between the phases. See README.md for
 * how to record a trace and what to look for in it.
 */

import { useEffect, useState } from 'react';
import { View } from 'react-native';

const CELLS = 21;
const MOUNTS_PER_PHASE = 13;
const PHASES = 3;

// Busy work per cell in the slow phase: about 6 ms for the screen, enough
// for the render to span a frame tick at 120 Hz (8.3 ms) and at 60 Hz
// (16.7 ms) on most phones. Raise it if the slow phase is not premounted.
const SPIN_MS = 0.3;

// Lets the app's launch settle before the first mount, so the trace's
// first seconds can be ignored.
const START_DELAY_MS = 3000;
const BETWEEN_MOUNTS_MS = 250;

declare const performance: { now(): number };

function Cell({ spinMs }: { spinMs: number }) {
  if (spinMs > 0) {
    const until = performance.now() + spinMs;
    while (performance.now() < until);
  }
  return <View style={{ width: 120, height: 120, backgroundColor: '#3a7' }} />;
}

export default function App() {
  // `cycle` counts completed mounts; -1 until the start delay has passed.
  const [cycle, setCycle] = useState(-1);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    if (cycle >= MOUNTS_PER_PHASE * PHASES - 1) {
      return;
    }
    const timer = setTimeout(
      () => {
        // Unmount in one commit, mount the next screen in a later one, so
        // each screen mount is a batch of its own.
        setMounted(false);
        requestAnimationFrame(() => {
          setCycle(c => c + 1);
          setMounted(true);
        });
      },
      cycle < 0 ? START_DELAY_MS : BETWEEN_MOUNTS_MS,
    );
    return () => clearTimeout(timer);
  }, [cycle]);

  if (!mounted) {
    return <View style={{ flex: 1 }} />;
  }

  const slowPhase = Math.floor(cycle / MOUNTS_PER_PHASE) === 1;
  return (
    <View
      key={cycle}
      style={{ flex: 1, flexDirection: 'row', flexWrap: 'wrap' }}
    >
      {Array.from({ length: CELLS }, (_, i) => (
        <Cell key={i} spinMs={slowPhase ? SPIN_MS : 0} />
      ))}
    </View>
  );
}
