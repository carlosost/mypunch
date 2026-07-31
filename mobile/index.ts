/**
 * The app's true entry point (package.json "main" points here).
 * registerRootComponent tells React Native: "App is the top-level component —
 * render it when the app launches." Everything else grows from App.tsx.
 */
import { registerRootComponent } from "expo";
import App from "./App";

registerRootComponent(App);
