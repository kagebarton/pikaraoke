# Overnight run (2026-12-30 to 12-31)

Record for the "overnight run" points in `../pipeline-rebuild.md`. An unattended run fixed library songs by
hand-timing, one at a time. This keeps what it says about the pipeline: the faults that came back in song after
song, and the methods that could be automated.

**Measured, not heard.** Ken has passed two songs from the run, Mirrors and My Boo, marked (passed) below. For
every other song the new times were read off the sound by a model or a picture, and may be wrong.

Sources, outside git: `~/pikaraoke-handmade/song-checks/WORKLIST.md` (every song, what changed, what is unsure)
and `LESSONS.md` beside it (hand-fixing tips, which stay there). Library code: schema 13, so after the 12-29
held-note fix. Scripts are in `probes/`; they print times and counts, never lyrics.

## Size

- A scan of 263 songs found none of its main faults in 133. Chinese and most Japanese songs were left out.
- 72 songs were re-timed: 1,257 of 26,001 words moved by 0.3 s or more.
- A line's first word moved 0.5 s or more later 119 times in 54 songs, and earlier 69 times in 29 songs.
- Mostly only the listed stretches were worked on, so these are floors, not rates for the library.

## Faults that came back

Songs are counted from the worklist entries. A song can be in several rows.

| Fault | Count | Songs |
|---|---|---|
| Two voices in one cue, timed one after the other, so one is squeezed or seconds off | 21 songs | My Boo (passed), Savages, Get Down, I'll Never Break Your Heart, Can't Stop the Feeling, Quit Playing Games, Because Of You, Takedown, For Good (2025), A Whole New World (2019, and ZAYN's), Under the Sea, I'll Cover You, What You Own, Gotta Go My Own Way, You're Welcome, Belle, Can I Have This Dance, Wouldn't Change a Thing, It's On, Into the Unknown |
| First word lit early, on the previous line's held note or the pause after it | 23 lines in 21 songs | see "Early first words" |
| A sung line or phrase with no lyric | 12 songs | Soda Pop, Girlfriend, I'm a Part of That, Defying Gravity (2003), Standing Next to You, A Whole New World (both), Can I Have This Dance, It's On, Belle, Quit Playing Games, Wouldn't Change a Thing |
| Lines of only "oh", "ah", "la" or "na" on the wrong notes | 10 songs | King of Anything, Price Tag, Into the Unknown, Boulevard Of Broken Dreams, Carol Brown, You Don't Love Me, Beauty and the Beast (2017), Thinking Of You, Graduation, Get Down |
| A line shown on top of its neighbour, and nothing shown where it is sung | 8 songs | Castle On The Hill, I Will Always Love You, Carol Brown, I Wanna Dance with Somebody, Takedown, Leave Before You Love Me, Here We Go, Beauty and the Beast (2017) |
| Film cue that lists both singers with the same words, shown twice | 5 songs | see "Doubled film cues" |
| Lyrics this recording does not sing | 5 songs | Flashlight, Graduation, I'll Never Break Your Heart, Dancing Through Life, Savages |
| The song's last word runs on over crowd, music or talk | 5 songs | Over The Moon, Take Me Or Leave Me, Prince Ali, Defying Gravity (2003), We're All In This Together |
| The later of two or three repeated words late | 2 songs | Baby One More Time, Can't Stop the Feeling |

In 16 songs a chorus or chant was the same recording more than once, so it was timed once and copied: Mirrors
(passed), My Boo (passed), Flashlight, Graduation, Get Down, I'll Never Break Your Heart, Can't Stop the
Feeling, Miss Independent, Quit Playing Games, Because Of You, Takedown, Leave Before You Love Me, Gotta Go My
Own Way, We're All In This Together, It's On, King of Anything.

## Early first words

Checked against the 12-29 held-note fix with `overnight_held.py`. The 23 lines were timed by the code with the
fix in it, and were still early. Times in seconds.

| Why the fix left the line | Lines | Songs |
|---|---|---|
| The line is one word (left alone, Ken 2026-12-28) | 9 | One Song Glory, Out Tonight (3:51), Everybody (2:40, 3:47), Foux du Fafa, I Will Always Love You, Shiksa Goddess, It's Gonna Be Me, Quit Playing Games |
| The line counts as after a pause (left alone, Ken 2026-12-28) | 5 | Smooth, Out Tonight (3:10), Fixer Upper, I'm A Slave 4 U, Can't Stop the Feeling |
| The heard time is under 0.1 s before word 2, or after it | 5 | The Other Side, Inconsolable, Smokin Out The Window, Here We Go, All I Have To Give |
| The heard time is over 0.8 s before word 2, and the lines overlap too far for a guess | 2 | Just The Way You Are, Part of Your World |
| Word 2 is itself a guess | 1 | Mirrors (passed) |
| The rule moves it when rerun on the finished file; not traced why the build did not | 1 | Rock Your Body |

- The app started these words 1.2 to 2.7 s early.
- The transcriber had the first word within 0.35 s of the hand time on 22 of the 23. That is not a general rate:
  the lines were listed because whisper and the CTC model both put the word later.
- Three more listed lines were not faults (Closer, What Is This Feeling, Do You Want to Build a Snowman), though both
  models said "later". In Closer they had matched the next round of a loop; in What Is This Feeling a held chord
  misled them.

## The heard words against the hand times

From `overnight_heard.py`: words the hand timing moved by 0.3 s or more, and where `transcribe_words` has them.
"Heard" is a word that could be paired with a heard one, in song order.

| Words moved | Number | Heard | Within 0.3 s | 0.5 s or more early | Nearer than the app |
|---|---|---|---|---|---|
| Run, 72 songs | 1,257 | 728 | 69% | 15% | 84% |
| ... just after a note of 1 s or more | 169 | 89 | 54% | 30% | 75% |
| ... the rest | 1,088 | 639 | 71% | 13% | 85% |
| Passed, 6 songs | 473 | 238 | 76% | 11% | 88% |
| ... just after a note of 1 s or more | 57 | 19 | 16% | 58% | 53% |
| ... the rest | 416 | 219 | 81% | 7% | 91% |

The six are Mirrors and My Boo, plus Bloodstream, SexyBack, For Good (2003) and Will I from other sessions.

- After a long note the heard time is usually early, by about 1 s in the passed songs. Only 19 words, though.
- It is often missing: about 4 in 10 moved words have no heard match.
- Only moved words are counted, so this says nothing about words the app already had right.
- Some hand times were set with the heard words in view, which flatters them.

A heard word can also be stretched back over a silence. That made the scan flag three good lines as about 4 to 11 s off
(Thinking Out Loud, Santa Fe, Your Idol).

## Doubled film cues

From `doubled_cues.py`. Film subtitles write "- X / - X" when both singers have the same words. The cleaner drops
the dashes and joins the lines, so the line holds the phrase twice and the second copy is squeezed or stretched.

| Song | Cues | Sung once | Sung twice |
|---|---|---|---|
| I Should Tell You | 27 | 25 | 2 |
| I'll Cover You | 23 | 23 | 0 |
| What You Own | 22 | 20 | 2 |
| Without You | 9 | 7 | 2 |

Take Me Or Leave Me has ten more such lines in an already cleaned sheet; the four at the end were fixed and the
rest left. Six other songs have ten cues nobody checked. The entry, with a candidate fix, is in
`open-issues/pipeline.md` on `Dev2027`.

## Methods that could be automated

None is built or tried in the app. All run on the CPU from the saved stem, except the transcriber's words, which
are already in the debug bundle.

| Method | Worked on | What it gave | Limits |
|---|---|---|---|
| Split the stem by stereo position: what both sides share, against left minus right | My Boo and Mirrors (passed), I'll Never Break Your Heart, Can't Stop the Feeling, Quit Playing Games, You're Welcome, Belle, Under the Sea, Who You Are | the lead, the group or both, clear enough to time | needs a wide group; see below |
| Find pasted passages by the same shift in every short piece (0.75-2 s) | Gotta Go My Own Way, We're All In This Together | proves a paste even where the whole match is only 0.1-0.3, because another voice is on top | a loop can match the wrong round |
| Match copies on left minus right | My Boo (passed) | 0.9, against 0.5 on the mono mix | needs a wide group |
| Combine the copies: average, or the median or quietest per frequency | Mirrors and My Boo (passed), Quit Playing Games, Because Of You, We're All In This Together, Takedown | what the copies share, with the ad-libs gone; aligner scores on the group rose from about 0.1 to 0.3-0.8 in one song | only for pasted passages |
| Subtract a clean copy from a later one | My Boo (passed), Graduation, Get Down, Gotta Go My Own Way, Because Of You | the voice on top, nearly alone | whisper could not read most of Graduation's ad-libs |
| Check repeats against an even grid | Mirrors (passed), Can't Stop the Feeling, Baby One More Time, Boulevard Of Broken Dreams, Carol Brown, Standing Next to You, King of Anything | which copy is off, and repeats with no lyric | says nothing about a line that does not repeat |
| Use the heard word where it clearly disagrees | table above | the nearer time in 84% of moved words | not after long notes |
| Flag lyrics after the sound stops | Dancing Through Life; Show Yourself (seen, not changed) | film dialogue left in the sheet | lines over silence inside a song were real shouts at the wrong time |
| YouTube's automatic captions as a second set of heard words | Can I Have This Dance | both singers' words where they overlap, 0.1-0.3 s late | one song |

**Stereo width** (`stereo_side.py`). The app mixes the stem to mono everywhere, and mono is already the two sides
added. So "what both sides share" has to be picked out per frequency; the plain middle channel changes nothing.
The run's split code was not kept.

| Song | Side against middle, median | Half-seconds with side within 10 dB |
|---|---|---|
| Can't Stop the Feeling | -4.8 dB | 75% |
| Mirrors | -6.9 dB | 69% |
| I'll Never Break Your Heart | -7.3 dB | 61% |
| Domino | -10.0 dB | 50% |
| My Boo | -10.7 dB | 45% |
| Bye Bye Bye | -12.2 dB | 43% |
| Into the Unknown | -16.3 dB | 9% |
| For Good (2003) | -12.7 dB | 6% |

A wide signal can also be reverb on the lead, so this shows where a split is possible, not that it works.

## What misled the run

- **Two models agreeing is not proof.** Three of the 26 "starts later" lines were fine.
- **The second alignment model scores near zero where voices overlap,** whether the timing is right or wrong.
- **Large scan errors need a check.** Of 22 songs flagged for one big spot, 17 had the fault, 2 had a different one
  beside it, and 3 were fine.
- **Whisper invents words on wordless singing.** Real words came back the same from clips cut at different places.
- **Long clips hide quiet lines.** Whisper skipped a line in a 15 s clip and heard it in a 7 s one.
