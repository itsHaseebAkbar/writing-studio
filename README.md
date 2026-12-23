# Writing Studio

**[Download Windows x64 .exe](https://github.com/itsHaseebAkbar/writing-studio/releases/latest/download/Writing-Studio.exe)** · [Release notes and checksums](https://github.com/itsHaseebAkbar/writing-studio/releases)

**Plan, write and organize a series without sending your drafts to a cloud service.**

Writing Studio is a local Windows desktop app for long-form writing, documentary scripts, podcasts, and serialized projects. It keeps each project organized as **seasons → episodes**, with room for standalone drafts and ideas that are not ready for a project yet.

## What you can do

- **Plan production:** organize projects, seasons, and episodes; use the Production Desk to filter by stage or search by title, outline, tag, or file number.
- **Write in one editor:** draft the full script with rich formatting, plus separate outline, reference, production-note, and version tabs. Compare and restore named versions.
- **Work with evidence:** track references and verification notes. Optionally bring in citations and captures from Research Desk and Quick Capture with an explicitly shared local workspace.
- **Export and back up:** export Markdown, formatted HTML, outline, or narration-only text. Back up the library to JSON and restore it into an empty Writing Studio library.

## Quick start on Windows (64-bit)

1. Open [Releases](https://github.com/itsHaseebAkbar/writing-studio/releases) and download **Writing-Studio.exe** from the latest Windows release when available.
2. Put the executable in a folder where your account can write, and double-click it. The app bundles its runtime; no Python, VS Code, or installer is required.

For developers, clone or download the repository, install Python 3.13 with Tk, and run **py -3.13 -B app.pyw** from its root. There are no third-party pip dependencies for the source app. The source repository does not contain the bundled interpreter. To check Tk, run **py -3.13 -m tkinter**.

## Try it with a sample project

1. Open **Projects** and use the **+** menu to create *Neighborhood Field Notes*.
2. Add *Season 1*, then an episode named *The Price of a Bus Ride*.
3. Add a question to **Outline**, draft a few lines in **Script**, and add an example source under **References**.
4. Use **Document** to export your draft, or **Projects → Library → Download backup** to back up the entire local library.

These steps create your own sample data; no manuscripts or research files are included.

## Storage, backups and companion apps

The executable starts with an empty workspace and writes local JSON in **Writing Studio Data/writing-studio/** alongside the executable (or **%LOCALAPPDATA%/Writing Studio/writing-studio/** if that location is not writable). Source-mode runs use **storage/writing-studio/**. It autosaves edits and tries to flush pending writes before closing. Use **Storage folder** to find the active library. One Writing Studio instance can write to a given workspace at a time.

Use **Import backup** in an empty Writing Studio library to restore a backup. **Import Dark Files JSON** can add supported exported archives without reading browser data or replacing existing projects. The app does not sync across devices or offer live collaboration.

To exchange research and captures, open Writing Studio, Research Desk, and Quick Capture with the same explicit storage root. They use its **writing-studio/** subdirectory. For example:

    Writing-Studio.exe --workspace "C:\My Projects\Shared Research"

Replace **Writing-Studio.exe** with **py -3.13 -B app.pyw** when developing from source.

Choose a private data directory, not a repository root. Without this option, each app keeps its own local workspace. Companion apps are optional and their user interfaces are not bundled here.

## Project layout and issues

- **app.pyw:** direct desktop entry point.
- **writing_studio/**: editor, workflow, JSON storage and internal support for shared reference/capture records.
- **assets/**: app icon, fonts, and font licenses.
- **tests/**: isolated local tests with synthetic fixtures.

Run **py -3.13 -B -m unittest discover -s tests** on Windows with a working Tk environment. For bug reports, include Windows and Python versions, reproduction steps, expected behavior, and the error message. A small synthetic project is more useful than a real manuscript. Please do not attach private drafts, backups, or research records to public issues. For changes, open an issue first if the proposed change affects data storage, backup formats, or shared workspaces.


## License

Original application code and documentation are available under the [MIT No Attribution License (MIT-0)](LICENSE). Anyone may use, copy, modify, distribute, or sell the original code without asking permission or providing attribution. Created by Haseeb Akbar.

Bundled fonts remain under their own licenses; see [assets/fonts](assets/fonts).

### Rebuild the executable (developers only)

Use a dedicated Windows x64 Python 3.13 environment with Tk. Run:

```powershell
py -3.13 -m pip install --require-hashes --only-binary=:all: -r requirements-build.txt
py -3.13 -B build_windows.py
```

The build produces `dist/Writing-Studio.exe`, a SHA-256 file and third-party notices. The tag-triggered release workflow tests the source and the exact executable before publishing. The executable is unsigned; check the publisher, release checksum and your security software before opening.
