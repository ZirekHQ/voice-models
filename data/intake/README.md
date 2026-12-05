# Recording intake

Run the check on every batch a speaker hands in, before they record more:

```sh
pip install -r data/intake/requirements.txt
python data/intake/check_recordings.py <batch folder>
```

It prints one line per problem and exits with a failure if it rejects a file,
or the batch lacks recordings or a room tone file. It looks at everything in
the folder except hidden files and `.txt` notes. It rejects:

- anything but mono 48 kHz WAV, 16 or 24 bit, including folders
- clipping, or a peak below -18 dBFS
- under 0.3 s of silence before or after the speech
- digital silence (10 ms or more of exact zeros)
- silence quieter than -75 dBFS, a sign of a noise gate or processing
- a noisy room (silence above -50 dBFS)
- a click, breath or other sound under 0.1 s, more than 0.15 s from the speech
- room tone files (`room_*.wav`) that are clipped, shorter than 10 s or above
  -50 dBFS for more than 5% of the time

The -75 and -50 dBFS limits are provisional. Calibrate them on untouched
originals and the first pilot.

The check does not hear the speech itself:

- It cannot judge how a vowel onset sounds.
- It misses a click within 0.15 s of the speech.
- It treats anything less than 25 dB above the room as silence, so a very soft
  first or last consonant counts as part of the silence around it.
- A sound of 0.1 s or longer apart from the speech, such as a long breath,
  counts as speech.

A native speaker still listens to the pilot.

Tests: `python -m pytest data/intake`.
