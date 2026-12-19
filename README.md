# Midway run companion

A step-by-step page to keep beside Dota 2's Midway of Madness (Dark Carnival, Act II). Pick your level and hero, then tap through the run: what to do in each fight, and in each shop the one item to buy next with its parts, each one ticked as you buy it, and a plan B (parts for your next items) when the shop does not offer it. Covers Windranger, Legion Commander, Snapfire, Marci and Kunkka.

- `index.html`: the page.
- `data.js`: the numbers, built by `build_data.py`. Do not edit by hand.
- `build_data.py`: pulls the public data files of midwaystats.com and merges `analyst.json`. The items are the site's own Most Picked and Best lists for each hero; their order comes from the purchase timelines of the hero's latest 80 winning runs (kept in `.cache/`). Run `python3 build_data.py`, then commit and push.
- `analyst.json`: numbers read by hand from the hero sheets in thewondercow's update video (19 December 2026).

Strategy rules come from thewondercow's two videos. Win rates come from midwaystats.com. Nothing here is official, and a patch can change it.
