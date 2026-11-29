---
this_file: docs/faq.md
title: Troubleshooting
nav_order: 5
---

# Troubleshooting

## Chrome reports a scan error

Check that your signed-in Suno tab is open. Retry the scan after a transient error. Suno can change the services its library page uses.

## A local file shows as unmatched

Sunatra uses the Suno clip UUID to identify audio. Check the filename and existing tags, and make sure the selected folder contains the file. The same title can belong to different songs. If the filename and tags disagree about the clip ID, resolve the conflict before applying tags.

## A song I opened on Suno is still missing

Finish the download on Suno, move the completed file into the scanned folder, export a fresh local index from the desktop app, and load that index in Chrome.

## A panel download fails

Read the reason under the song. **No active Suno session** means the Library tab's sign-in expired: reload the signed-in tab and retry. **No downloadable audio file** means Suno exposes no media for that clip yet. **Saving failed** usually means Downloads is full or the chosen folder is not allowed. Songs that failed stay ticked, so pressing **Download** again retries only them. Closing the Library tab mid-batch fails the songs still waiting.
