/**
 * VoicePlayer — the core hands-free training screen.
 *
 * react-native-video streams the HLS playlist; useVoiceCommands feeds parsed
 * commands; expo-keep-awake holds the screen on for the whole session.
 * All seek/rate math lives in the pure voice/commands module (AP-11).
 *
 * === useState vs useRef — the key React idea in this file ===
 * - useState: changing it RE-RENDERS the component. Use it for anything the
 *   user must SEE change (paused icon, speed indicator).
 * - useRef: a mutable box `{ current: ... }` that survives re-renders but does
 *   NOT trigger them when written. Use it for values that change constantly
 *   and don't need to redraw the UI.
 *
 * The playback position updates ~2×/second. If it lived in useState, the whole
 * component would re-render twice a second for no visual benefit — so it lives
 * in a ref, and we only read it at the moment a voice command needs it.
 */
import { useKeepAwake } from "expo-keep-awake";
import React, { useCallback, useRef, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import Video, { VideoRef } from "react-native-video";

import { recordHistory, resolvePlaybackUrl, VideoOut } from "../api/client";
import { formatTime } from "../format/time";
import { useVoiceCommands } from "../hooks/useVoiceCommands";
import { applyRate, applySeek, ParsedCommand } from "../voice/commands";

// When "rewind 10" follows a bare "rewind" within this window, it's the FINAL
// transcript of the same utterance (the interim fired early). We then re-plan
// the seek from the pre-seek position instead of stacking a second jump.
const SEEK_AMEND_WINDOW_MS = 2500;

/**
 * Video loudness, 0.0–1.0. Slightly under full volume so the coach's voice
 * doesn't swamp the microphone — the trade that replaced iOS voice processing
 * (which recognized speech well but ducked playback every time you spoke;
 * see useVoiceCommands.ts).
 *
 * TUNE THIS IN THE GYM — it is the one number balancing "I can hear the coach"
 * against "commands are recognized without shouting". Provisional per
 * playbook §4.5: lower it (0.7) if commands get missed, raise it (1.0) if the
 * video is too quiet and recognition is fine.
 */
const VIDEO_VOLUME = 0.85;

// The component's input ("props"): App.tsx passes the selected video in,
// plus a callback to leave the player ("exit" voice command / ADR-009).
interface Props {
  video: VideoOut;
  onExit: () => void;
}

export function VoicePlayer({ video, onExit }: Props) {
  // One line = the screen never sleeps while this component is on screen,
  // and the lock is automatically released when it unmounts (user goes back).
  useKeepAwake();

  // Ref to the <Video> element itself — needed to call imperative methods
  // like .seek() that aren't expressible as props.
  const playerRef = useRef<VideoRef>(null);
  const positionRef = useRef(0);   // current playback second (no re-render needed)
  const durationRef = useRef(0);   // total length, known after the video loads
  // Remembers the last voice seek so an amended amount ("rewind" → "rewind 10")
  // re-plans from the ORIGINAL position (see SEEK_AMEND_WINDOW_MS above).
  const lastSeekRef = useRef<{
    cmd: "rewind" | "forward"; base: number; at: number; explicit: boolean;
  } | null>(null);

  // State = things the on-screen HUD displays, so changes must re-render:
  const [paused, setPaused] = useState(false);
  const [rate, setRate] = useState(1.0);          // playback speed (1.0 = normal)
  const [lastCommand, setLastCommand] = useState<string | null>(null);
  // The on-screen counter. Position itself stays in positionRef (updated 4×/s
  // with no re-render); this state holds only the FORMATTED whole second and
  // is set only when that string changes — so the component re-renders at
  // most once per second instead of four times.
  const [elapsedLabel, setElapsedLabel] = useState("00:00");
  const [durationLabel, setDurationLabel] = useState("00:00");

  // Called by the voice hook every time a command is recognized.
  // useCallback keeps the same function identity across re-renders (a common
  // React optimization when passing callbacks to hooks/children).
  const onCommand = useCallback((parsed: ParsedCommand) => {
    const cmd = parsed.command;
    // HUD shows the amount too: "heard: rewind 10"
    setLastCommand(parsed.seconds != null ? `${cmd} ${parsed.seconds}` : cmd);
    switch (cmd) {
      case "play":
        setPaused(false);  // <Video paused={false}> resumes playback
        break;
      case "pause":
        setPaused(true);
        // Good moment to save progress — user likely stopped to drill.
        recordHistory(video.id, positionRef.current);
        break;
      case "rewind":
      case "forward": {
        const now = Date.now();
        const last = lastSeekRef.current;
        const explicit = parsed.seconds != null;
        let base = positionRef.current;
        // Amendment: the interim "rewind" already jumped −5; this explicit
        // "rewind 10" is the SAME utterance completed. Re-plan from where
        // playback was BEFORE the first jump → net result exactly −10.
        if (last && last.cmd === cmd && explicit && !last.explicit
            && now - last.at < SEEK_AMEND_WINDOW_MS) {
          base = last.base;
        }
        // The seek math and clamping live in the pure commands module.
        const target = applySeek(base, durationRef.current, cmd, parsed.seconds);
        playerRef.current?.seek(target);  // ?. = do nothing if player not ready
        lastSeekRef.current = { cmd, base, at: now, explicit };
        positionRef.current = target;
        break;
      }
      case "faster":
      case "slower":
        // setRate with a FUNCTION gets the current value safely, even if
        // two commands arrive between renders.
        setRate((r) => applyRate(r, cmd));
        break;
      case "normal":
        setRate(1.0);  // back to real-time, whatever the current rate is
        break;
      case "exit":
        // Save progress, then hand control back to App (which unmounts this
        // screen — that also stops recognition and releases keep-awake via
        // the hooks' cleanup functions).
        recordHistory(video.id, positionRef.current);
        onExit();
        break;
    }
  }, [video.id, onExit]);

  // Start continuous listening; every recognized command lands in onCommand.
  useVoiceCommands(onCommand);

  // Turn the backend's relative URL into a full http://... URL (or pass
  // through an absolute one — the future S3/CDN case, ADR-006).
  const source = resolvePlaybackUrl(video);
  if (!source) {
    // Defensive UI: App.tsx disables non-ready rows, but render something
    // sensible anyway if we ever land here with an unplayable video.
    return (
      <View style={styles.center}>
        <Text style={styles.hint}>“{video.title}” is not transcoded yet ({video.status}).</Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      {/* The player is controlled DECLARATIVELY: we don't call play()/pause(),
          we render it with paused={...} and rate={...}, and changing that
          state changes the playback. Seeking is the one imperative exception. */}
      <Video
        ref={playerRef}
        source={{ uri: source, type: "m3u8" }}   // type hints "this is HLS"
        style={StyleSheet.absoluteFill}          // fill the whole screen
        paused={paused}
        rate={rate}
        volume={VIDEO_VOLUME}                     // constant level, never ducked
        resizeMode="contain"                      // letterbox, never crop
        // iOS audio-session contract with useVoiceCommands (see its start()):
        // don't let the player reconfigure the shared session (it would evict
        // the mic capture), play nicely alongside other audio, and ignore the
        // hardware silent switch so drills are audible in the gym.
        disableAudioSessionManagement
        mixWithOthers="mix"
        ignoreSilentSwitch="ignore"
        progressUpdateInterval={250}              // tighter = more accurate seek base
        onProgress={(e) => {
          positionRef.current = e.currentTime;   // ref: seek math, no re-render
          // State only when the displayed second actually changes (see the
          // elapsedLabel declaration): 4 events/s → at most 1 render/s.
          const label = formatTime(e.currentTime);
          setElapsedLabel((prev) => (prev === label ? prev : label));
        }}
        onLoad={(e) => {
          durationRef.current = e.duration;
          setDurationLabel(formatTime(e.duration));
        }}
        onEnd={() => recordHistory(video.id, durationRef.current)}
      />
      {/* Small status overlay. pointerEvents="none" makes it "ghost" —
          touches pass straight through it to whatever is underneath. */}
      <View style={styles.hud} pointerEvents="none">
        <Text style={styles.hudText}>
          {paused ? "⏸" : "▶"} {rate.toFixed(2)}×
          {lastCommand ? `  ·  heard: ${lastCommand}` : "  ·  listening…"}
        </Text>
      </View>
      {/* Time counter, bottom center: read it, then say "rewind 10" etc.
          Large and high-contrast so it's legible mid-drill from a distance. */}
      <View style={styles.counter} pointerEvents="none">
        <Text style={styles.counterText}>
          {elapsedLabel}
          <Text style={styles.counterTotal}> / {durationLabel}</Text>
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#000" },
  center: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: "#000" },
  hint: { color: "#aaa", fontSize: 16 },
  hud: {
    position: "absolute", top: 24, right: 24,
    backgroundColor: "rgba(0,0,0,0.55)", borderRadius: 8,
    paddingHorizontal: 12, paddingVertical: 6,
  },
  hudText: { color: "#fff", fontSize: 14, fontVariant: ["tabular-nums"] },
  counter: {
    position: "absolute", bottom: 28, alignSelf: "center",
    backgroundColor: "rgba(0,0,0,0.6)", borderRadius: 10,
    paddingHorizontal: 16, paddingVertical: 8,
  },
  counterText: {
    color: "#fff", fontSize: 28, fontWeight: "600",
    // tabular-nums keeps digit widths equal so the counter doesn't jitter
    // as the numbers change — important when glancing at it mid-drill.
    fontVariant: ["tabular-nums"],
  },
  counterTotal: { color: "#9a9aa5", fontSize: 20, fontWeight: "400" },
});
