---
name: one-pager
description: Make a one-page artifact that shows work to other people, in the project's own style. Trigger this if the user asks for a 'one-pager', 'one page', an 'artifact' or 'artefact' to show, share or present something, or a page to work through and decide from.
---

# One-pager

A teammate scans the page in a minute and can then say what the thing is and
why it's good. Pictures carry the page; words label them.

## 1. Collect

Have all of this before you write:

- **Pictures:** one per section, cropped to the part that matters. Use real
  screens with real data; draw or chart only what has no screen.
- **Numbers:** each one checked at its source.
- **A link** the reader can open and try, such as a preview.
- **The project's look:** design docs, tokens, fonts, logo, and the last page
  made for it (`list_artifacts`).

## 2. Write

The title says what the reader gets. Each section is a headline that states its
point and a picture, plus up to two short lines when they add something new.
Describe the thing as it is today, say each fact once, and stay under about 500
words in total.

BAD

> ❌ After two earlier versions, we moved reminders from a manual list to a
> daily job. 214 files changed. Built and tested, not live yet.

GOOD

> ✅ Late invoices chase themselves. You get one email when a client pays.

## 3. Cut

Read every line as the teammate. Drop these, or move them to your chat reply:

- **Status and process:** "not live yet", how you checked something, rough
  edges, merge steps.
- **People:** "For Sam, from Alex", "for Alex to review". Write "we".
- **The past:** earlier versions, rejected ideas, why the plan changed.
- **Effort:** files, commits, hours. Keep a number only if the reader would
  repeat it to someone.
- **Slogans:** "not X, but Y", and any line that sounds clever but says
  nothing.
- **Small print:** footnotes, subtitles, captions and dates that explain your
  method or repeat what the page already shows. Keep one only if it is specific
  and the reader would get something wrong without it, such as "Sample data".

If a claim is weak, fix it or remove it, and tell the user in chat.

## 4. Look

Render the page at phone and desktop width, in light and dark, and look at it.
Fix uneven captions, empty gaps, cut-off text and boxes inside boxes. Each
section should make sense from its headline and picture alone.

## 5. Publish

Publish a plain web page, not a Slides or Docs type. Follow the artifact
server's `guide` (`pages` and `design` topics), except where it says to keep
every fact and caveat: step 3 wins. Later changes go to the same link.

Reply with the link, one sentence on what the page shows, and anything you left
off that the user should know.

## When someone has to decide

End the page with "Still open": up to three questions, your pick first. If the
user will work from the page instead of showing it, make it a list to scan: for
each item, what changes, why, and your pick.
