# Background Music / Sound Beds (Optional)

Drop royalty-free audio files (`.mp3`, `.wav`, `.m4a`, or `.ogg`) here named by emotion:

- `shock.mp3` — dramatic rise / tension hit
- `intense.mp3` — suspense / dark pulse
- `funny.mp3` — light quirky beat
- `sad.mp3` — soft emotional piano/pad
- `inspirational.mp3` — uplifting ambient bed
- `calm.mp3` — subtle lo-fi / studio pad
- `default.mp3` — fallback used when no exact emotion file exists

When present, `src/renderer.py` automatically mixes the track softly beneath the voice (`enrichment.bgm_volume` in `config.json`) with smooth fade-in/fade-out and final `-14 LUFS` normalization.
