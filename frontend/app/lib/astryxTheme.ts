import { defineTheme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral";

/**
 * Astryx neutral theme with the signal canvas tokens (see :root in globals.css).
 * Only the colors and font that Astryx components read are overridden. The theme is applied to
 * the Playground mode selector only, so it does not restyle the rest of the app.
 */
export const labTheme = defineTheme({
  name: "afterlife-lab",
  extends: neutralTheme,
  tokens: {
    "--color-background-body": "#182f2b",
    "--color-background-surface": "#e3ebe4",
    "--color-background-card": "#e3ebe4",
    "--color-background-muted": "#f5f7ef",
    "--color-accent": "#18584d",
    "--color-accent-muted": "#cfdfd3",
    "--color-on-accent": "#fbfcf6",
    "--color-text-primary": "#182f2b",
    "--color-text-secondary": "#3e5850",
    "--color-text-accent": "#18584d",
    "--color-icon-accent": "#18584d",
    "--color-border": "#688177",
    "--color-border-emphasized": "#688177",
    "--font-family-body": "system-ui, sans-serif",
  },
});
