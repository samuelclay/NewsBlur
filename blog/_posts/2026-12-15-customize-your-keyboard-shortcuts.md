---
layout: post
title: "Customize your keyboard shortcuts, or bring them from Google Reader"
date: 2026-12-15 00:00:00 -0800
tags: ["web"]
image: /assets/keyboard-shortcuts-dialog.png
---

NewsBlur has always been built for the keyboard. Press `?` and you get the list of every shortcut. But it was only ever a list. If `s` wasn't where your fingers expected saving to be, or the thing you do fifty times a day had no key at all, there was nothing you could do about it. And plenty of you still have Google Reader's keys in your hands, all these years later.

Now every shortcut on the web can be changed. Click a key to replace it, give an action a second or third key, or pick a whole set of keys from the reader you came from.

<img src="/assets/keyboard-shortcuts-dialog.png" alt="The Keyboard shortcuts dialog on the NewsBlur preset. Shortcuts are listed in two columns under Reading & Moving and Story Actions, each with its keys on the right, and several new actions have an Assign key button" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Changing a key

Click any key and press the one you want instead. Click the `+` beside an action to give it another key, and the `×` on a key to take it away. Modifiers work, so `Shift`, `Ctrl`, `Option` and `Cmd` combinations are all fair game.

If the key you press already does something, NewsBlur tells you what, and you choose whether to move it or try another.

<img src="/assets/keyboard-shortcuts-conflict.png" alt="Adding a key to Save / unsave story. The f key was pressed, and a notice under the row reads f is already assigned to Full screen, with buttons to Reassign to Save / unsave story or Try another key" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

Every change is saved to your account as you make it, so your keys follow you to any browser you sign in on. Each change can be undone right after you make it, each action can go back to its preset, and a **Customized** tab shows only the ones you've changed.

### Two keys in a row

A shortcut can also be two keys pressed one after the other, like `g` then `s`. Switch the recorder to **2-key sequence** and press them in order.

<img src="/assets/keyboard-shortcuts-sequence.png" alt="Recording a 2-key sequence for Save / unsave story. The z key has been pressed and the recorder reads Now press 2nd key" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

When you press the first key of a sequence while reading, a small panel shows every key that can come next, so there's nothing to memorize.

<img src="/assets/keyboard-shortcuts-chord-hud.png" alt="The panel that appears after pressing g on the Google Reader preset, listing the second keys: h for Dashboard, a for Open Everything, s for Saved Stories, and eight more" style="width: 50%;margin: 24px auto;display: block;">

### Presets

The **Preset** button at the top of the dialog swaps the whole set of keys at once.

<img src="/assets/keyboard-shortcuts-presets.png" alt="The Preset menu open over the dialog, listing NewsBlur, Google Reader, Feedly, Inoreader, and Vim, each with a few of its keys and a one line description" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

- **NewsBlur** is the default, with the keys you already know.
- **Google Reader** brings back `g` then `a` for everything, `g` then `s` for saved stories, `g` then `h` for the dashboard, and `u` for the sidebar.
- **Feedly** and **Inoreader** follow those readers' keys as closely as NewsBlur's features allow.
- **Vim** has `gg` and `G` for the first and last story, `Ctrl+d` and `Ctrl+u` to scroll, `dd` to mark a story read, and `yy` to copy its link.

A preset is a starting point. Change any key afterward, and if you switch presets later, NewsBlur asks whether to keep the keys you changed.

### 35 new things to put on a key

While every shortcut was being moved into one place, I went looking for things that should have had one. There are now 78 actions, and 35 of them are new. Some come with a key on the NewsBlur preset:

- `1`, `2`, `3` and `4` switch to the Original, Feed, Text and Story views
- `[` and `]` go to the previous and next folder
- `w` opens the story in the Text view
- `d` cycles through the themes
- `,` opens Preferences
- `Shift+C` copies the story's link

The rest are marked **New** and wait for you to give them a key: jump to the first or last story, scroll within a story, copy a story's text, print it, switch straight to a layout, or open Saved Stories, Read Stories, or Infrequent Site Stories.

### Arrow keys and the space bar

What the arrow keys and the space bar do used to be set in Preferences. Those settings now live in the dialog's **Scrolling** tab, next to everything else about the keyboard.

<img src="/assets/keyboard-shortcuts-scrolling.png" alt="The Scrolling tab of the Keyboard shortcuts dialog, with drawn cards for what the left and right arrows, the up and down arrows, and the space bar do, and a slider for scroll distance" style="width: 100%;border: 1px solid rgba(0,0,0,0.1);margin: 24px auto;display: block;">

### Where to find it

Press `?` anywhere in the reader. The dialog is also under **Keyboard** in the manage menu (the gear in the bottom left), and on the Keyboard tab of Preferences.

<div style="display: flex;gap: 16px;justify-content: center;align-items: flex-start;margin: 24px auto;">
  <img src="/assets/keyboard-shortcuts-manage-menu.png" alt="The manage menu with Keyboard listed under Features & Tips" style="width: 26%;border: 1px solid rgba(0,0,0,0.1);margin: 0;">
  <img src="/assets/keyboard-shortcuts-preferences.png" alt="The Keyboard tab of Preferences, showing the active preset, what the arrow keys and space bar are set to, and an Open keyboard shortcuts button" style="width: 68%;border: 1px solid rgba(0,0,0,0.1);margin: 0;">
</div>

To move your keys somewhere else or keep a copy, **Import / Export** at the bottom of the dialog gives you the whole keymap as JSON.

### Availability

Anyone can open the dialog and read the list. Changing keys, switching presets, and the Scrolling settings are part of <a href="https://newsblur.com/?next=premium">NewsBlur Premium</a>, along with Premium Archive and Premium Pro.

Customizable shortcuts are live on the web now. If a preset is missing a key you remember from another reader, or there's something you do all day that still can't be put on a key, let me know on the <a href="https://forum.newsblur.com">NewsBlur forum</a>.
