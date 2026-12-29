# Architecture

One file, `gait.py`, so it can be read before it is run. It flows one way:

1. `config_dirs`, `find_transcripts`, `file_sources`: choose folders, walk them without
   following links, stream lines.
2. `parse`: de-duplicated requests, tool calls and results for one date window. Arguments and
   results are reduced to in-memory hashes and lengths; text is dropped.
3. `measure`: plain counts. `quality`: how far to trust them.
4. `diagnose`: the rules. `report` and `comparison`: fixed text plus numbers.
5. `arguments`, `run`, `main`: the command line.

`--compare` parses once per window. There is no cache and no stored state.

Codex has its own `codex_dirs` and `parse_codex`, which return the same dictionaries as `parse`, so
everything after parsing is shared. There is no plugin system; a third tool would do the same.
