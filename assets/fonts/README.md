# assets/fonts

Fonts are embedded into the page as data URIs by `components/styles.py`
(no web-font CDN, no network access at runtime). Faces are configured in
`config.FONT_FACES`; the first file found for each face is used.

## Type system (Phase 3.1)

| Role | Preferred | Bundled now | Used for |
|---|---|---|---|
| Display (`--font-display`) | Orbitron | **Tektur** 400/500 | Logo, screen titles, case & scene titles, endings |
| Interface (`--font-ui`) | Rajdhani | **Jura** 300/500 | Navigation, buttons, section headings, labels, chips |
| Body (`--font-body`) | Sora | **Outfit** 400/700 | Dialogue, narration, descriptions, paragraphs |
| Mono (`--font-mono`) | IBM Plex Mono | **IBM Plex Mono** 400/700 | Terminal text, IP addresses, timestamps, logs, evidence IDs |

Orbitron, Rajdhani and Sora were not available offline when Phase 3.1 was built.
The bundled fallbacks were chosen for the same character:

- **Tektur**: squared, technical display face, close to Orbitron's sci-fi geometry.
- **Jura**: squarish, slightly condensed technical sans, close to Rajdhani for UI labels.
- **Outfit**: geometric, open, highly readable sans, close to Sora for body text.

## Files and licences

| Files | Licence | Notes |
|---|---|---|
| `Tektur-Regular.woff`, `Tektur-Medium.woff` | OFL 1.1, `Tektur-OFL.txt` | Latin subset |
| `Jura-Light.woff`, `Jura-Medium.woff` | OFL 1.1, `Jura-OFL.txt` | Latin subset |
| `Outfit-Regular.woff`, `Outfit-Bold.woff` | OFL 1.1, `Outfit-OFL.txt` | Latin subset |
| `IBMPlexMono-Regular.woff`, `IBMPlexMono-Bold.woff` | OFL 1.1, `IBMPlexMono-OFL.txt` | Unmodified (reserved font name "Plex"), WOFF-wrapped |

Inter / Inter Display (Phase 2) were removed in Phase 3.1, because the new type system replaces them.

## Enabling the preferred fonts

1. Download Orbitron, Rajdhani and/or Sora (all SIL OFL 1.1) from their official sources.
2. Copy any of these files into this folder (`.woff2`, `.woff` or `.ttf`):
   - `Orbitron-Medium`, `Orbitron-Bold` or `Orbitron-VariableFont_wght`
   - `Rajdhani-Medium`, `Rajdhani-SemiBold`, `Rajdhani-Bold`
   - `Sora-Regular`, `Sora-SemiBold` or `Sora-VariableFont_wght`
3. Add their licence files next to them and restart Streamlit.

They take priority automatically. The Main Menu's *System diagnostics* panel lists which faces are embedded.
If a font is installed on your computer, the browser can also use it via `local()`.
