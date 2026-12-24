# PiKaraoke

Turn almost any music video into karaoke. Pick a song on your phone; PiKaraoke downloads it, removes the lead vocal, and times the lyrics word by word on your TV.

![A song on the TV: the lyrics fill in as they are sung, with the singer, key and next song in the corner](images/tv-singing.jpg)

## What it does

- **Makes the karaoke version itself.** The lead vocal is separated from the music on your GPU, and the lyrics are found online and matched to the singing.
- **Every phone is a remote.** Guests scan the QR code on the TV to search, queue and sing. There is no app to install.
- **Fits the singer.** Change the key, or bring back some of the original vocal as a guide, while the song plays.
- **Keeps the party moving.** Songs hold their place in the queue while they are being prepared, and the TV calls the next singer.
- **Sings in Chinese too.** Mandarin and Cantonese songs are timed character by character.
- **Lets you fix the lyrics.** Choose another source, paste your own, or edit the words from your phone.

| Search | Queue | Sing |
| :---: | :---: | :---: |
| <img src="images/phone-search.jpg" width="250" alt="Phone search page with YouTube results"> | <img src="images/phone-queue.png" width="250" alt="Phone queue page showing who sings next"> | <img src="images/phone-now-playing.png" width="250" alt="Phone remote with vocal, key and lyrics controls"> |

![The TV between songs: the next singer, a countdown and the rest of the queue](images/tv-up-next.png)

## Run it

This is a personal project, built for one home setup and shared as is, without support. It is developed on Ubuntu 24.04 with a 6 GB NVIDIA RTX 2060.

You need:

- An NVIDIA GPU with a recent driver
- [uv](https://docs.astral.sh/uv/), and [Deno](https://deno.com/) or Node.js for YouTube downloads
- FFmpeg, and libmpv 0.41 or newer (Ubuntu 24.04's own libmpv is too old)

```sh
sudo add-apt-repository ppa:ubuntuhandbook1/mpv
sudo apt install ffmpeg libmpv2

git clone https://github.com/kagebarton/pikaraoke.git
cd pikaraoke
uv run pikaraoke
```

The first song takes longer, while several gigabytes of models download. To find lyrics on Genius, add a free [Genius API token](https://genius.com/api-clients) on the Info page; without one, PiKaraoke relies on the video's captions and other sources.

## Credits

PiKaraoke began as a fork of [vicwomg/pikaraoke](https://github.com/vicwomg/pikaraoke) by Vic Wong. For a Raspberry Pi, or a computer without an NVIDIA GPU, use the original. Licensed under the [GPL v3](LICENSE).
