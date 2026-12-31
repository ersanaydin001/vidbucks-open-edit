---
name: vidbucks-video-review
description: The last look at a finished film - scan it, look at every shot, read the narration, fix the clear faults once and report the rest with timecodes. Runs by itself after EVERY finished film, before it is delivered; also when the user says "analyse my video", "videomu analiz et", "neyi düzelteyim", "what should I fix" or "compare v1 and v2".
---

# vidbucks-video-review

Run this on every finished film before you tell the user it is ready. Do not wait to be asked, and do not ask whether to run it.
Not for previews, single parts or samples.

## 1. Scan
From the repo root: `python core/tools/video_review.py <film.mp4> --timing <timing.json>` (no timing.json: `--speech --lang <code>`).
A La Caza film is scanned by the template's assembly step itself: read the `<film>.review/` folder it printed, do not run it twice.
About 3 minutes for a 15-minute film; run it in the background and wait for it. If it cannot run, say so in the delivery message: a scan
that did not run is never reported as passed.

## 2. Look and read
Open ALL of these in `<film>.review/`: `report.txt`, `first30.jpg`, every `shots_*.jpg`, `repeats.jpg`, `words.txt`. Then 4-6 full-size frames with text.

| Topic | Question |
|---|---|
| Hook | In the first 5 s, do picture and words tell the same thing? Is the subject's face or the event visible? An open question within 30 s? |
| Story | When is the opening question answered? Is it forgotten for more than 3-4 minutes in between? |
| Picture | The same camera shot again and again (count on the sheets, the tool misses many), a wrong species / place / period, blur or blocks |
| Rhythm | Long shots in which nothing changes; minutes where the cuts thin out |
| Text | Readable on a phone? Overlap, cut off, a lone word that means nothing, spelling |
| Sound | Loudness on target; does the music change at the climax? |
| Ending | Is the question answered? Is the closing complete? |

## 3. Fix once, then deliver
- **Fix yourself, at most ONE round:** every FAIL, and clear faults: a wrong species, cut or overlapping text, a spelling mistake, a clip used more
  than 3 times or twice within 60 s when unused footage is there. Re-render only what changed, assemble, scan again.
- **Propose, do not do:** new or changed narration, another hook, another structure, new footage the user must download, music. These are the user's.
- A working film is never replaced: a fixed version gets the next name (`_v2`), the old file stays.
- What is still open after the one round is listed, never hidden.

## 4. Report with the film (the user's language, short)
1. Two sentences: what works, what the main weakness is.
2. **Fixed after the scan:** timecode + what changed (or "nothing needed fixing").
3. **At most 3 proposals**, biggest effect first: timecode, problem, concrete solution; new lines in the film's language. Ask which ones to apply.
4. One line of numbers: length, mean shot, loudness, repeats.
5. What you could not judge: you cannot hear the voice or the music.

## Honest by default
- Report only what you saw on a frame or read in the text. A long drawn scene that keeps changing and a symbol that returns on purpose are not faults.
- An odd word in a Whisper transcript is usually a hearing error: compare it with the caption before calling it a mispronunciation.
- No forecast of views.

## Comparing two versions
Scan both. A table of the earlier fixes (done / partly / not done), then new faults in the later version and the one thing still worth doing.
