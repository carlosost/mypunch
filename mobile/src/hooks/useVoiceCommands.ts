/**
 * Continuous speech recognition → Command stream (ADR-009).
 *
 * === What a "custom hook" is (for newcomers) ===
 * A hook is just a function whose name starts with `use` and which may call
 * other hooks. It lets you package up stateful behavior ("listen to the mic
 * forever and call me when a command is heard") so a component can adopt it
 * in one line: `useVoiceCommands(onCommand)`. The component stays clean;
 * all the recognition plumbing lives here.
 *
 * What this hook does:
 * - expo-speech-recognition in continuous mode with interim results
 * - auto-restart on end/error (mobile OSes kill long-lived sessions)
 * - dedupe via makeDedupeGate so interim+final of one utterance fire once
 *
 * Requires an Expo dev build (`npx expo run:ios|android`) — not Expo Go,
 * because speech recognition uses native code Expo Go doesn't ship with.
 */
import { useEffect, useRef } from "react";
import {
  ExpoSpeechRecognitionModule,
  useSpeechRecognitionEvent,
} from "expo-speech-recognition";

import {
  COMMAND_VOCABULARY, commandKey, makeDedupeGate, ParsedCommand, parseCommand,
} from "../voice/commands";

const RESTART_DELAY_MS = 300;

export function useVoiceCommands(onCommand: (cmd: ParsedCommand) => void) {
  // Refs (not state!) because none of these should cause re-renders:
  const gateRef = useRef(makeDedupeGate()); // remembers the last command+time
  const activeRef = useRef(false);          // "should we keep restarting?"
  // Always call the LATEST onCommand the component gave us. Without this ref,
  // the event listener below could hold a stale copy of the callback from an
  // earlier render — a classic React closure bug.
  const onCommandRef = useRef(onCommand);
  onCommandRef.current = onCommand;

  const start = () => {
    ExpoSpeechRecognitionModule.start({
      lang: "en-US",
      interimResults: true,   // get partial guesses ASAP — don't wait for the final result
      continuous: true,       // keep listening across pauses in speech
      requiresOnDeviceRecognition: false,
      addsPunctuation: false, // "pause." would still match, but keep it simple
      // Bias recognition toward our command words — short utterances like
      // "pause" otherwise lose to background speech (the coach's voice).
      contextualStrings: COMMAND_VOCABULARY,
      // OFF deliberately. When true, iOS applies echo cancellation — which
      // helps the mic ignore the coach's voice — but it switches the audio
      // session to voiceChat mode, and the SPEAKER DUCKS (video audio drops
      // or cuts out) every time you talk. Tested in the gym: the dropouts
      // were worse than the problem they solved.
      // The replacement for "I have to shout": contextualStrings above, plus
      // a slightly reduced video volume (VIDEO_VOLUME in VoicePlayer.tsx) —
      // a constant, predictable level instead of the OS yanking it up and
      // down mid-drill.
      // Flip to true only if recognition becomes unusable; expect ducking.
      iosVoiceProcessingEnabled: false,
      // iOS: video playback and mic capture share ONE audio session. Without
      // "mixWithOthers", whichever side configures the session last wins and
      // the other gets kicked (symptom: "audio-capture" errors when the video
      // starts). playAndRecord + mixWithOthers lets both run at once.
      // See also disableAudioSessionManagement on the <Video> component —
      // both sides of this contract live together.
      // mode MUST stay "measurement" — it is this library's tested default.
      // Overriding it to "default" produced a native crash at engine setup
      // ("Input HW format is invalid": mic HW format reads 0 Hz at connect
      // time). Trade-off: measurement mode can lower speaker volume slightly.
      // "allowBluetooth" is deliberately absent: Bluetooth input routes
      // (AirPods) are a known trigger for the same crash, and training uses
      // the phone speaker.
      iosCategory: {
        category: "playAndRecord",
        categoryOptions: ["defaultToSpeaker", "mixWithOthers"],
        mode: "measurement",
      },
    });
  };

  // Fires every time the recognizer produces text (possibly several times per
  // sentence as its guess improves).
  useSpeechRecognitionEvent("result", (event) => {
    // Take the newest transcript segment and try to find a command in it.
    const transcript = event.results?.[event.results.length - 1]?.transcript ?? "";
    const parsed = parseCommand(transcript);
    // The gate blocks the duplicate that arrives when the same utterance is
    // reported twice (interim guess + final confirmation). The key includes
    // the spoken amount, so "rewind" then "rewind 10" (interim → final of one
    // utterance) DOES pass — the player treats it as an amendment.
    if (parsed && gateRef.current(commandKey(parsed), Date.now())) {
      onCommandRef.current(parsed);
    }
  });

  // The OS ends long sessions on its own schedule; restart to stay hands-free
  // (ADR-009). The small delay avoids a tight start/stop loop.
  useSpeechRecognitionEvent("end", () => {
    if (activeRef.current) setTimeout(start, RESTART_DELAY_MS);
  });
  useSpeechRecognitionEvent("error", (event) => {
    // "no-speech" is routine silence in a gym; anything else is worth a log.
    if (event.error !== "no-speech") {
      console.warn(`speech recognition error: ${event.error}`);
    }
    // no restart here — every error is followed by an "end" event, and the
    // "end" handler above does the restarting (single restart path)
  });

  // Lifecycle: runs once when the component using this hook appears.
  useEffect(() => {
    activeRef.current = true;
    (async () => {
      // iOS/Android require explicit user permission for the microphone.
      const perms = await ExpoSpeechRecognitionModule.requestPermissionsAsync();
      if (perms.granted) start();
      else console.warn("microphone/speech permission denied — voice control disabled");
    })();
    // The function RETURNED from useEffect is the cleanup: React calls it when
    // the component unmounts (user leaves the player screen). We flip the flag
    // FIRST so the "end" event that follows stop() doesn't restart listening.
    return () => {
      activeRef.current = false;
      ExpoSpeechRecognitionModule.stop();
    };
  }, []);
}
