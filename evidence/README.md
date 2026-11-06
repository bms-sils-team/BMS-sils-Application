# Evidence snapshots

The platform writes its results (run folders, suites, identification outputs, reports) to `runs/`
and `reports/`. Those folders are git-ignored: they are large, they change with every run, and every
file in them can be regenerated from the code, the requirement sets and the public data with the
commands in the root `README.md`. A fresh clone therefore contains no results at all.

An evidence snapshot is a dated folder here that keeps a frozen copy of the outputs that show what
the project had verified at that date, so that a teammate can read and check them without MATLAB or
the data. Rules:

- Files are copied byte for byte, never regenerated or edited in place. `MANIFEST.sha256` in the
  snapshot lists the SHA-256 of every other file (the text format of `sha256sum --text`: hash, two
  spaces, path), `SOURCES.tsv` where each file came from, and the snapshot's `README.md` says for
  every item what it shows, which command or test produced it and when, its key numbers and how to
  regenerate it.
- Every snapshot folder carries a `.gitattributes` with the line `* -text`, so that git stores its
  files byte for byte. Without it the repository default of the root `.gitattributes`
  (`* text=auto eol=lf`) would convert line endings in the copies, and the manifest would no longer
  verify in a clone.
- A snapshot is frozen once committed: it is never edited, extended or deleted afterwards. A later
  state of the project gets a new folder with a new date.
- Because snapshots are never deleted, each one stays in the history for good. A later snapshot
  copies only the outputs that changed since the snapshot before it and refers to that earlier
  folder for the rest; the snapshot's `README.md` states how many bytes its copies hold.
- Raw public measurement data is never copied here (it stays outside the repository; see
  `tools/get_data.py`).
- No code reads these folders; the platform keeps working from `runs/`.

Check a snapshot from inside its folder with `sha256sum -c --quiet MANIFEST.sha256` (Git Bash).

## Snapshots

| folder | taken | content |
|---|---|---|
| [`2026-11-06/`](2026-11-06/README.md) | 2026-11-06, before the commit of the model-v2 round | identification study S0..S6 and its earlier states, cell spread and plant files; final closed-loop suite (14 runs), coverage union and demo report, and the S6 closed-loop check; plant model checks; capability check (33 capabilities, 26 gaps); data-tool verification; review and fix records of the round; logs of the final MATLAB test pass |
