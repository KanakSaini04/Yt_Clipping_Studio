# Related B-Roll / Incident Images (Optional)

Drop custom `.jpg`, `.jpeg`, `.png`, or `.webp` images here named after the topic or incident (e.g., `gta6_vice_city.jpg`, `openai_meeting.png`).

`src/enrichment.py` checks this folder first by matching keywords from the clip transcript. If no local match is found and `enrichment.auto_fetch_images` is `true`, it tries to fetch a freely licensed related image from Wikimedia Commons and caches it under `work/<video_key>/broll/`.
