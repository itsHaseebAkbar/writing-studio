# Writing Studio

**Plan, write and organize a series without sending your drafts to a cloud service.**

Writing Studio is a local Windows desktop app for long-form writing, documentary scripts, podcasts, and serialized projects. It keeps each project organized as **seasons → episodes**, with room for standalone drafts and ideas that are not ready for a project yet.

## What you can do

- **Plan production:** organize projects, seasons, and episodes; use the Production Desk to filter by stage or search by title, outline, tag, or file number.
- **Write in one editor:** draft the full script with rich formatting, plus separate outline, reference, production-note, and version tabs. Compare and restore named versions.
- **Work with evidence:** track references and verification notes. Optionally bring in citations and captures from Research Desk and Quick Capture with an explicitly shared local workspace.
- **Export and back up:** export Markdown, formatted HTML, outline, or narration-only text. Back up the library to JSON and restore it into an empty Writing Studio library.

## Quick start on Windows

1. Clone this repository or choose **Code → Download ZIP** on GitHub and extract it.
2. Install **Python 3.13 with Tk** if it is not already installed. There are no pip dependencies.
3. Open a terminal in the extracted project folder and run:

       py -3.13 -m tkinter
       py -3.13 -B app.pyw

   The first command is an optional Tk check; close its test window before opening Writing Studio. If your system uses **python** instead of the Windows Python launcher, use **python -B app.pyw** with the appropriate Python installed.

The **Writing Studio.cmd** launcher is also available if a local portable runtime has been placed under **runtime/python/**. That runtime is not included in this source repository. Writing Studio does not need the H OS launcher.

## Try it with a sample project

1. Open **Projects** and use the **+** menu to create *Neighborhood Field Notes*.
2. Add *Season 1*, then an episode named *The Price of a Bus Ride*.
3. Add a question to **Outline**, draft a few lines in **Script**, and add an example source under **References**.
4. Use **Document** to export your draft, or **Projects → Library → Download backup** to back up the entire local library.

These steps create your own sample data; no manuscripts or research files are included.

## Storage, backups and companion apps

The app starts with an empty workspace and writes local JSON under **storage/writing-studio/**. It autosaves edits and tries to flush pending writes before closing. Use **Storage folder** to find the active library. One Writing Studio instance can write to a given workspace at a time.

Use **Import backup** in an empty Writing Studio library to restore a backup. **Import Dark Files JSON** can add supported exported archives without reading browser data or replacing existing projects. The app does not sync across devices or offer live collaboration.

To exchange research and captures, open Writing Studio, Research Desk, and Quick Capture with the same explicit storage root. They use its **writing-studio/** subdirectory. For example:

    py -3.13 -B app.pyw --workspace "C:\My Projects\Shared Research"

Choose a private data directory, not a repository root. Without this option, each app keeps its own local workspace. Companion apps are optional and their user interfaces are not bundled here.

## Project layout and issues

- **app.pyw:** standalone entry point.
- **apps/writing/**: editor, workflow, and local storage.
- **apps/capture/store.py** and **apps/research/store.py**: compatibility for shared references and backups.
- **hos/** and **assets/fonts/**: desktop UI helpers, fonts, and accompanying font licenses.
- **tests/**: local tests with synthetic fixtures.

Run **py -3.13 -B -m unittest discover -s tests** on Windows with a working Tk environment. For bug reports, include Windows and Python versions, reproduction steps, expected behavior, and the error message. A small synthetic project is more useful than a real manuscript. Please do not attach private drafts, backups, or research records to public issues. For changes, open an issue first if the proposed change affects data storage, backup formats, or shared workspaces.


## License and credit

Original concept by **Haseeb Akbar**. The original application code is licensed under the [MIT License](LICENSE): keep the copyright and permission notices with copies or substantial portions. A link back to this project is appreciated, not required. Third-party fonts retain the separate notices in **assets/fonts/**.
