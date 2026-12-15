# Templates for branch integration

Copy these files into the site/task locations named in `policy_development/docs/extending.md` and replace every
placeholder.  They are examples only; the catalog does not load files from this directory.

- `extension.example.json`: an `astra_station_extension_v1` branch index.  Place it in a directory listed by the site
  file's `extension_dirs`; its `tools` entries resolve relative to the manifest's own directory.
- `tool.example.json`: an `astra_station_tool_v1` method manifest.  Place it in `tools_dir`, `extra_tools_dirs` or an
  extension's `tools` directory, with its adapter next to it (or anywhere, named by `adapter.argv`).

Rules that keep the trunk extendable:

- keep branch-specific code out of the core packages; the task directory and the extension tools own it;
- put files the adapter executes in `pin_files` (or in the adapter's own hashed directory) so campaigns pin them;
- list the interfaces the tool supports using their owner's names or glob patterns (for example `piper_*`);
- state the dataset format and candidate metadata in the tool's receipt (`created.datasets[].format`,
  `created.candidates[].format` and `metadata`);
- never weaken the station, sealed evaluation, handoff or real-safety rules to make a branch easier to integrate.
