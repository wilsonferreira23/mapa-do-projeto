# Project map

[Português](README.md)

A visual map of your app, next to your conversation with Claude. It shows the screens, the areas, what runs behind them and what each request changed. It was made for people who build with AI and do not read code.

[See a sample map](https://wilsonferreira23.github.io/mapa-do-projeto/) (in Portuguese)

## Install

You need an up-to-date Claude Code (`claude update`), git and Python 3. For the pictures of the screens, you also need Chrome, Chromium, Edge or Brave. It was only tested on a Mac.

Open the Terminal and run the two commands, one at a time:

1. Tell Claude Code where the plugin is:

   ```
   claude plugin marketplace add wilsonferreira23/mapa-do-projeto
   ```

2. Install it:

   ```
   claude plugin install mapa@mapa-do-projeto
   ```

Then open a new conversation.

## Use

In your project's conversation, write:

> map my project

Claude opens the map, names the areas, takes the pictures of the screens and tells you what it found. In the Claude app, the map opens next to the conversation. In the Terminal, you get a link.

After that, the map follows the project by itself. "What changed" keeps your requests, with the before and after of the screens when there are pictures.

## Security alerts

The map warns you when it finds a secret key written in the code, or a table that the project's rules leave open to people who should not have it. It does not see every problem. No alert does not mean the app is safe.

## What it keeps, and where

Everything stays on your computer, in the `.mapa-do-projeto` folder, inside your user folder. For each project you mapped:

- the names and sentences of the map;
- a summary of what was read in the code;
- the current picture of each screen and the one before it;
- the last 60 requests: the beginning of what you wrote, the beginning of the answer and the names of the files that changed. Anything that looks like a password or a key is replaced with `•••`, but this filter can fail.

Nothing is kept for a project without a map.

## What it never does

- It writes nothing inside your project.
- It installs nothing.
- It does not open `.env` files, where passwords usually are.
- It does not show the map on the internet. The page only opens on your computer and turns itself off after 1 hour without use.
- It does not use your app's real data in the pictures. The people and texts you see are made up.

Two things to know. To choose the names, Claude reads a summary of the project, as in any conversation with it. And, when taking the pictures, the hidden browser only goes to the internet to get the Google Fonts lettering.

## What it does not cover yet

- Apps made with Next and native phone apps: the screens appear as drawings, not pictures.
- A project with no built version and without its dependencies installed: it also gets drawings.
- Who can see or change each table comes from the project's migration files. The live database is not checked.
- The before and after appears when the map is open and the app builds on this computer, for at most 8 screens per request. Each screen keeps only its last change.
- If two conversations change the same project at the same time, the changes from one may appear in the other's request.

## Delete everything

1. Remove the plugin:

   ```
   claude plugin uninstall mapa@mapa-do-projeto
   claude plugin marketplace remove mapa-do-projeto
   ```

2. Delete the `.mapa-do-projeto` folder, inside your user folder. It is hidden: in Finder, press Command, Shift and period to see it.

Your project stays as it was.

The map is set in [Plus Jakarta Sans](https://github.com/tokotype/PlusJakartaSans), under the [SIL Open Font License 1.1](https://scripts.sil.org/OFL).
