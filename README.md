# India in numbers: the daily poster

One Reel a day at 19:00 India time, posted from GitHub (the laptop can be off), the way Five Minute AI posts.

- `queue.json`: the Reels, in order, each with its caption. Built by `faceless-ig/scripts/india_live.py`, which only
  adds a Reel Pavan signed and whose checks pass on today's files. No dates: each evening the next `ready` one goes,
  so a missed day shifts the line and never causes a burst.
- `post.py`: posts at most one Reel per India day. Before posting it looks for the caption on the page, so a Reel is
  never posted twice. It refuses a video whose size differs from the checked file, and never posts without Meta's AI label.
- `.github/workflows/post.yml`: tries every half hour from 19:05 to 22:35; only the first success posts.
- `.github/workflows/media.yml`: puts the unposted videos (from the release `media`) on Pages, where Meta fetches them.
- Trouble (a failed post, under 5 Reels left) opens an issue "India in numbers needs you", closed when it clears.

Off switch: `"live": false` in `config.json`. Secret: `INSTAGRAM_TOKEN`. Skip a Reel: set its status to `hold`.
