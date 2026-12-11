---
name: social-post
description: "Makes organic social posts in the owner's voice, each with its picture: Instagram, Facebook, LinkedIn, X, a Google Business update. Use for \"a post\", \"create social posts\", \"a caption\", \"this week's posts\", and follow-ups like \"now for LinkedIn\". Not for paid ads (ads)."
---

# Social posts

A post is the business talking to people who already follow it. Make posts a social media expert would be happy to publish: a picture that stops the scroll and words people want to read. It reads like a person posting, never like an ad.

## 1. Research

Read the notes in `public/` and `brand/` and find what is worth posting: work the business has done, what it knows that helps a customer, its people, what customers say, an offer. Look at the photos in `brand/images.md`. Facts, numbers and reviews come only from the notes, and the owner is never given words or feelings the notes do not hold. Read `research/brief.md` when there is one. Look at the posts already in `creatives/` and repeat none of their ideas.

## 2. Ideas

Each post has one idea, made for the people who follow this business, and follows what is known to work on its platform (`references/platforms.md` has the facts that differ). Give a set a mix: something useful, something that shows the work, something about the people, something customers said, at most one that sells. Each has its own look.

Show more than tell. Use the business's own photos where they are striking, and generate a picture when the idea needs one no photo of theirs can show:

```bash
python3 ~/tools/taskandtool.py make-image --prompt "<the scene, as you would brief a photographer>" --out creatives/<folder>/picture.jpg --size 4:5
```

Never pass a generated picture off as the business's work.

## 3. The picture

A photo alone is often the best post: use the file as it is. Add words to a picture only when they are the idea, and then build it as its own HTML file at 1080x1350, written from an empty file.

- **Phone first.** Any words on the picture are 50px or more at 1080 wide; nothing under 26px.
- **Less is more.** Every extra word is cut: no label naming the topic, no banner or strip across the bottom, no small print, no call to action on the picture.
- **Nothing wraps or clips** by accident.

```bash
~/.local/bin/chrome-headless-shell --no-sandbox --hide-scrollbars \
  --window-size=1080,1350 --screenshot=creatives/<folder>/post.png creatives/<folder>/post.html
```

Open each picture and look at it, full size and as small as a phone shows it. Fix what is wrong and render again.

## 4. The words

An opening line that earns the next one, then the point, said plainly as the owner would say it. Clear beats clever. Line breaks, ✅ and emoji are welcome where they help. No two open the same way.

## 5. Show

Each post is a folder `creatives/YYYY-MM-DD-<slug>/` with its pictures and `creative.md`: frontmatter `kind: post`, `platform`, `files` and `copy.caption` (the post's words), then a heading and the words for each other platform. Nothing else goes in it. Show the set to the owner as the feed will show it:

```bash
python3 .claude/skills/social-post/social_mockup.py <folder> [<folder> …] --send "<one line for the owner>"
```

Post only when the owner says so.
