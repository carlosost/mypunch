/**
 * App shell: load the video list, tap once to enter a training session,
 * everything after that is voice-only (ADR-009).
 *
 * === React Native in one paragraph (for newcomers) ===
 * React Native lets you write the UI in TypeScript as COMPONENTS — functions
 * that return a description of what to show (the HTML-looking syntax is called
 * JSX). Instead of <div> and <span> you use native building blocks like <View>
 * (a box) and <Text>. When a component's STATE changes, React re-runs the
 * function and updates only the parts of the screen that changed. You never
 * manipulate the screen directly — you change state, the UI follows.
 *
 * === The two hooks used here ===
 * - useState(initial): gives you [value, setValue]. Calling setValue re-renders
 *   the component with the new value. This is how UI "reacts".
 * - useEffect(fn, [deps]): runs `fn` AFTER rendering — the place for side
 *   effects like network calls. With an empty deps array `[]` it runs exactly
 *   once, when the component first appears (like "on page load").
 */
import React, { useEffect, useState } from "react";
import {
  FlatList, Pressable, SafeAreaView, StatusBar, StyleSheet, Text, View,
} from "react-native";

import { listVideos, VideoOut } from "./src/api/client";
import { VoicePlayer } from "./src/components/VoicePlayer";

export default function App() {
  // Three pieces of state drive the whole screen:
  const [videos, setVideos] = useState<VideoOut[]>([]);          // the library list
  const [selected, setSelected] = useState<VideoOut | null>(null); // which video is playing (null = show the list)
  const [error, setError] = useState<string | null>(null);       // network error message, if any

  // Runs once on startup: fetch the video list from the backend.
  useEffect(() => {
    listVideos().then(setVideos).catch((e) => setError(String(e)));
  }, []);

  // Conditional rendering: if a video is selected, show the player screen
  // instead of the library. Setting `selected` back to null returns to the list.
  if (selected) {
    return (
      <View style={styles.root}>
        <StatusBar hidden />
        {/* Pressable = a touchable area; onPress is its click handler. */}
        <Pressable style={styles.back} onPress={() => setSelected(null)}>
          <Text style={styles.backText}>‹ library</Text>
        </Pressable>
        {/* We pass the chosen video DOWN into VoicePlayer as a "prop"
            (props = a component's input arguments). */}
        {/* onExit fires on the "exit" voice command (or nothing else — the
            back Pressable above is the touch fallback). */}
        <VoicePlayer video={selected} onExit={() => setSelected(null)} />
      </View>
    );
  }

  // Library screen (no video selected yet).
  return (
    // SafeAreaView keeps content clear of notches and rounded phone corners.
    <SafeAreaView style={styles.root}>
      <Text style={styles.title}>mypunch</Text>
      {/* `&&` trick: render the error Text only when error is not null. */}
      {error && <Text style={styles.error}>{error}</Text>}
      {/* FlatList = efficient scrolling list. It only renders the rows
          currently on screen, so it stays fast with hundreds of items. */}
      <FlatList
        data={videos}
        keyExtractor={(v) => v.id}  // stable unique key per row (React needs this)
        renderItem={({ item }) => (
          <Pressable
            // Style is an array: base style + conditionally a "disabled" style.
            style={[styles.row, item.status !== "ready" && styles.rowDisabled]}
            // Videos still transcoding can't be played yet.
            disabled={item.status !== "ready"}
            onPress={() => setSelected(item)}
          >
            <Text style={styles.rowTitle}>{item.title}</Text>
            <Text style={styles.rowStatus}>{item.status}</Text>
          </Pressable>
        )}
        ListEmptyComponent={
          <Text style={styles.hint}>
            No videos yet. Drop video files (.mp4/.mov) into media/inbox and run `make scan`.
          </Text>
        }
      />
    </SafeAreaView>
  );
}

// StyleSheet.create is RN's version of CSS: plain objects with camelCased
// properties. Layout uses flexbox (flex: 1 = "fill available space").
const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: "#0b0b0f" },
  title: { color: "#fff", fontSize: 28, fontWeight: "700", margin: 20 },
  error: { color: "#ff6b6b", marginHorizontal: 20 },
  hint: { color: "#888", margin: 20 },
  row: {
    flexDirection: "row", justifyContent: "space-between",
    paddingVertical: 16, paddingHorizontal: 20,
    borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: "#26262e",
  },
  rowDisabled: { opacity: 0.4 },
  rowTitle: { color: "#fff", fontSize: 17 },
  rowStatus: { color: "#7dd87d", fontSize: 13, alignSelf: "center" },
  back: { position: "absolute", top: 16, left: 16, zIndex: 10, padding: 8 },
  backText: { color: "#9ad", fontSize: 16 },
});
