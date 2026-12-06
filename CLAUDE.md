# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Primer3Plus is a web interface for [Primer3](https://github.com/primer3-org/primer3), which designs PCR primers. It has two independent parts that talk over HTTP:

- `server/server.py`: a Flask API in a single file. It writes each request to disk and runs command-line tools on it, mainly `primer3_core` and `amplicon3_core` built from the Primer3 repository linked above.
- `client/`: a static website with several pages, written in plain JavaScript without a framework and bundled with Parcel 2.

## Commands

Primer3 (build once). The server runs with Primer3 from https://github.com/primer3-org/primer3. Only the coming release 3.0 is supported: the server reads its exit codes (`p3_exit_codes.h`), and the client sends empty values that Primer3 2.6.1 rejects. Running `make` in its `src/` folder builds both `primer3_core` and `amplicon3_core`:

```bash
git clone https://github.com/primer3-org/primer3.git
cd primer3/src && make
```

Server (terminal 1, from the repo root). It needs Python 3 with Flask and flask-cors. The README installs them with `sudo apt install python3 python3-flask python3-flask-cors npm`.

```bash
export PATH=$PATH:/path/to/primer3/src   # the Primer3 build from above
python3 server/server.py                 # serves http://127.0.0.1:3300/api/v1 in Flask debug mode
```

The development server listens on 127.0.0.1 only. `P3P_HOST=0.0.0.0` makes it reachable from the network and turns the debugger off. `P3P_DEBUG=1` or `P3P_DEBUG=0` turns the debugger on or off in either case.

The server looks for three programs on `PATH`:

- `primer3_core` from Primer3: main page
- `amplicon3_core` from Primer3: Amplicon3Plus page
- `hybrid-ss-min` from UNAFold, which is not part of Primer3: Primer3Prefold page

A missing program only breaks the page that uses it.

Client (terminal 2):

```bash
cd client
npm install
npm run dev     # Parcel dev server on http://localhost:1234, reads .env.development
npm run build   # writes client/dist; needs client/.env.production (gitignored)
```

The client needs Node 20 or later (rimraf 6; Parcel itself needs 16). The scripts import axios and JSZip from npm, so the pages in `client/src` only run through Parcel, not opened as files or from a plain web server.

There are no automated tests, linters or CI. Two aids for manual testing:

- `test-form.html` sends a GET to `http://localhost:3300/api/v1/upload` on the local server. The public servers are commented out; switch to them only on purpose.
- `data/1f/` holds tracked Genome Browser fixtures; the rest of `data/` is gitignored. With both servers running, open `http://localhost:1234/index.html?UUID=1ffef36d-b802-448b-aebe-737c4c7eff10` (FSTL1, minus strand) or the same URL ending in `...eff11` (BIRC5, plus strand). The matching `*_link.txt` file lists the sequence each Genome Browser button should load.

To test the server without a browser, import it and use Flask's test client:

- Point the data and log folders at a temporary directory, as in the example below.
- Stop Python from writing `server/__pycache__/` (`sys.dont_write_bytecode = True`, `python3 -B`). It is gitignored, but tests should not leave it behind.
- The external programs are looked up on `PATH` for every request, so small stub scripts with the same names can stand in for them.
- `/statistics` summarizes the log of `LOG_FOLDER` at most every `LOG_SUM_INTERVAL` seconds per process. Set `server.lastLogSum = 0.0` to force a new summary.

```python
import os, sys, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, "server")                     # run from the repository root
import server

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "log"))
server.app.config.update(UPLOAD_FOLDER=os.path.join(tmp, "data"),
                         LOG_FOLDER=os.path.join(tmp, "log"),
                         PROPAGATE_EXCEPTIONS=True)    # raise errors instead of answering HTTP 500
client = server.app.test_client()
reply = client.post("/api/v1/runprimer3", data={"P3_INPUT_FILE": "SEQUENCE_TEMPLATE=ACGT…\n=\n"})
```

JavaScript functions that don't touch the page can be run with Node. Copied into an `.mjs` file, they run in strict mode, as in the browser.

## Architecture

### Primer3 tags are the data model

All data travels as Primer3 Boulder-IO text, one `TAG=VALUE` per line. This covers form state, saved files, requests to the server and its responses.

- **Each form element's `id` is a Primer3 tag name**, for example `<input id="PRIMER_MAX_TM">`.
  - `getHtmlTagValue` and `setHtmlTagValue` in `primer3plus.js` read and write textareas, selects, checkboxes (`"0"`/`"1"`) and text or hidden inputs. `getHtmlTagValue` returns `null` for a tag without element; `saveGetTag()` returns the default value from `def` instead.
  - They tell inputs apart by the property `element.type`, never by the attribute: Parcel's HTML minifier removes `type="text"` as the default value, and `getAttribute("type")` is then `null`. The same holds for the copies in `primer3manager.js`.
  - `linkHelpTags()` turns each `<a id="TAG_HELP">` into a link to `primer3plusHelp.html#TAG`, but only if `TAG` is in `def`. A label that names no tag, such as the row labels of the weight tables, is plain text.
- **`server/settings_files/default_settings.json` defines which tags exist.**
  - Its `def` entry maps each tag to `[default, type]`. Every page fetches the file at startup and loops over `def` to fill, save and load the form.
  - A tag missing from `def` is not saved, and loading it shows "unable to load".
  - Tags that are in `def` on purpose but have no form element are listed in `ignore_tags` in `primer3plus.js`.
  - The same file also holds `replace` (old tag name → new name), the only list of old names: the page keeps it in `repOld`, and "Convert Old Tags" on the compare page (`runConvertFile()`) uses it. `loadP3File()` does not rename: an old tag gives "unable to load". It also holds the lists `server_setting_files` and `misspriming_lib_files` (spelled with a double "s"), which fill the settings-file and mispriming-library dropdowns. A new file in `server/settings_files/` or `server/mispriming_lib/` only appears once it is listed there.
- **`default_settings.json` is generated** by `create_tag_files_and_docs.pl` in [primer3docs](https://github.com/primer3-org/primer3docs) (see `server/settings_files/README.md`). Make lasting changes there and only copy them here.
- **A tag's prefix decides where it goes:**
  - `SEQUENCE_*` tags go into sequence files. `PRIMER_*` and `P3P_*` tags go into settings files.
  - `P3P_*` tags exist only in Primer3Plus and are never sent to Primer3. `createSaveFileString("primer3")` removes them. The server runs `primer3_core --strict_tags`, so any unknown tag makes the run fail. Give every new UI-only tag the `P3P_` prefix.
  - `P3_*` tags hold file metadata such as `P3_FILE_TYPE` and `P3_FILE_ID` and are never bound to the form.
  - `P3P_TMP_*` tags are in `def` but never written to files: `createSaveFileString()` skips the prefix, and `loadP3File()` empties them when it loads a settings or complete file. They only fill other tags. Product Size Min/Max become `PRIMER_PRODUCT_SIZE_RANGE` (`productSizeMinMaxRange()`, only when Opt > 0).
  - `P3P_GB_*` tags go only into complete files (`createSaveFileString("all")`). Loading a settings file skips them, since older settings files may hold those of another sequence.
- **One `=` per line.** `splitBoulderLine()` splits a line at the first `=` and turns every further `=` into `_`. `loadP3File()` and `loadCompareFile()` use it, `createSaveFileString()` writes one `=` per line, and `/upload` does the same with `cleanBoulderText()`. The parsers of server replies still split at the first `=`.
- **Loading resets the form.**
  - A server settings file (`loadSetFileFromServer()`) and a complete file (`P3_FILE_TYPE=all`) first reset every tag to its default with `setHTMLParameters(defSet)`, the sequence included. A server settings file therefore only needs the tags it changes, and a complete file restores the saved state exactly.
  - After `setHTMLParameters()` call `showTaskSelection()` and `showGenomeBrowserState()`: the defaults change the task and end a genome browser session, and the page must show that. "Load Example" and "Load Amplicon" do so.
  - A sequence file (FASTA, GenBank, EMBL, text, Primer3Plus sequence file, Primer3 file with `SEQUENCE_TEMPLATE`) resets the tags in `SEQUENCE_POSITION_TAGS`: first base index, regions, junctions, pair-OK list, force positions, start codon position and quality values. Primers, oligo and overhangs stay.
- **Primer3's output begins with a copy of its input record**, including lines it rejected, followed by the results. The client reads values such as `SEQUENCE_TEMPLATE` from this copy. Any code that parses the output also sees the lines the user sent.
- **Adding a Primer3 tag** touches these places (commit 84915a4 is an example):
  - Primer3 itself must support the tag. The `primer3_core` on `PATH` has to be built from a Primer3 version that knows it, otherwise `--strict_tags` makes every run fail.
  - `default_settings.json`, changed upstream in primer3docs.
  - The `*_default_settings.txt` files that reproduce an old version (Primer3, Primer3web, `primer3plus_2_4_2_default_settings.txt`). Each lists every tag except the two paths and `PRIMER_MIN_THREE_PRIME_DISTANCE` (Primer3 refuses it next to the `LEFT`/`RIGHT`/`INTERNAL` forms). A tag the old version did not know gets the value that keeps its behaviour, usually off or the library default.
  - An input and a `_HELP` anchor in `client/src/index.html`.
  - A help entry `<h3><a id="TAG">` in `primer3plusHelp.html`.
  - A `SEQUENCE_` tag that holds positions or per-base values also goes into `SEQUENCE_POSITION_TAGS` in `primer3plus.js`.
- **Checking that these stay in sync:** temporarily set `var debugMode = 2` in `primer3plus.js`. The page then warns about tags that have no form element or help anchor, about `PRIMER_`/`SEQUENCE_` element ids that have no tag, and about `<a id="…_HELP">` labels whose name is no tag. The "Debug Information" checkbox only switches to level 1, which shows a tab with the raw Primer3 input and output.

### Server (`server/server.py`)

- **Run files:** all routes live under `/api/v1/`. Each run gets a uuid4 and writes its files to `data/<first 2 chars of uuid>/<prefix>_<uuid>_*`. The prefix is `p3p_` for Primer3, `prf_` for Prefold and `a3p_` for Amplicon3. The routes create the folder with `os.makedirs(..., exist_ok=True)`: two requests whose uuids start alike may create it at the same time.
- **Responses:**
  - Success is `{"outfile": "<Boulder-IO text>"}`. The server appends its own tags, such as `P3P_UUID`, `P3P_ERROR` and `P3P_GB_FILE`.
  - **Refused input** (over a limit, unknown library, a value that is no number) is answered by `inputError()`: HTTP 200 with `{"outfile": "P3P_ERROR=…"}` and no `P3P_UUID`. No program runs, and the page shows the message in its message area. Use it for every new check of user input.
  - **Faults of the server itself** (a program is missing, `OSError`) are HTTP 400 with `{"errors": [{"title": ...}]}`. `httpError()` answers every other HTTP error in the same shape: 404, 405, 413 and unhandled exceptions (500). With the debugger on or `PROPAGATE_EXCEPTIONS` set, exceptions still reach the debugger or the test client.
  - The client's `.catch` handlers read the message with `serverErrorText(error.response)`, copied in `primer3plus.js` and `primer3statistics.js`. Other replies become "HTTP <status>".
  - `/loadServerData` answers an expired or invalid link with HTTP 400 and a message. `/getbed` answers a missing track with HTTP 404 and a short text for the genome browser.
- **Primer3 input:** before `runprimer3` starts `primer3_core`, it:
  - deletes every tag in `P3_FORBIDDEN_TAGS` (`P3_FILE_FLAG`, the thermodynamic parameter path, the k-mer list path and prefix, `PRIMER_MASK_TEMPLATE`) and every result tag (`P3_RESULT_TAG`), which Primer3's output copy of the input would otherwise show as results (`removeForbiddenTags()`);
  - accepts only mispriming libraries listed in `misspriming_lib_files` and rewrites their names into absolute paths under `server/mispriming_lib/` (`rewriteLibraries()`);
  - checks `MAX_TEMPLATE_LENGTH` (100,000 bp) and `MAX_NUM_RETURN` (100) in `checkP3Input()`. The client checks the same limits in `checkPrimer3Input()`; keep both in sync;
  - limits `primer3_core` to `P3_MEMORY_LIMIT_MB` (250 MB) of address space.

  Afterwards it reads Primer3 3.0's exit codes (`p3ExitMessage()`, for Amplicon3 `a3ExitMessage()`).
- **Timeouts:** any external process still running after `KILLTIME` (60 s) is killed.
- **Command-line arguments:** Prefold and Amplicon3 pass user values to UNAFold and `amplicon3_core` as command-line arguments. For each value:
  - read it with `readNumber()`, which returns `None` for text that is no number;
  - check its range written as `x is None or not (lo <= x <= hi)`, which also refuses `nan`;
  - refuse a bad value with `inputError()`, never pass the text on.
- **Prefold and Amplicon3 input:**
  - Prefold folds only an included region that lies in the sequence and is at least 20 bp long; otherwise it answers `PREFOLD_REGION_ERROR`.
  - For Amplicon3 an empty `SEQUENCE_MELTINGTEMP` means not set. The melting curve covers 60 to 100 °C. Without a melting point in that range `amplicon3_core` leaves out `AMPLICON_MELTPOINTS`, and the page says "none between 60°C and 100°C".
  - If `amplicon3_core` fails, the server sends `AMPLICON_ERROR` along with `P3P_UUID`. `processAmplicon3Data()` shows it in the message area and in the results tab.
  - Amplicon3 sequences must be 36 bp to `MAX_TEMPLATE_LENGTH` (100,000 bp) long. `amplicon3_core` gets the sequence as one command-line argument, and Linux refuses arguments over 128 KiB. `runAmplicon3()` in the client checks the same limits; keep both in sync.
  - `cleanSequence()` cleans their sequences like `cleanSeq()` in the client (see "Sequence box").
- **UUID hand-off:**
  - `/upload` accepts GET or POST from outside sites such as the UCSC Genome Browser. It saves the tags it receives to `p3p_<uuid>_upload.txt` and redirects to `$URL_INDEX?UUID=<uuid>`. `URL_INDEX` defaults to `http://localhost:1234/index.html`.
  - `/upload` keeps only names made of letters, digits and `_`. In values it replaces `=` and line breaks with `_` (`cleanBoulderText()`). It drops a `P3P_GB_RETURN_PATH` on a host outside `GB_ALLOWED_HOSTS`.
  - On `index.html`, `checkForUUID()` then calls `/loadServerData`, which returns that upload file plus any saved input and output. `readUuidFromAddress()` reads the UUID with `URLSearchParams`, so appended parameters such as `&fbclid=` do no harm, and checks its format.
  - Prefold uses the same route: it writes `p3p_<uuid>_upload.txt`, and its "Send to Primer3Plus" button opens `index.html?UUID=…`.
  - Links to results reuse the UUID. The page calls them "valid 3 days", but no cleanup script is in this repo.
- **Usage logging:**
  - `logData()` appends one TSV row per event to `log/p3_runs_YYYY_MM.log`. `log/README.md` lists the columns. The client IP comes from nginx's `X-Real-IP` header and is anonymized (`logAddress()`; empty if the header holds no single IP address). Logging never makes a request fail: `logData()` creates the log folder itself and sends any error to the server log (`app.logger`).
  - `logSum.py [monthsBack]` writes monthly `.sum` files. `/statistics` adds these up, and `joinSumFiles.py` merges them into `log/joinSum.out`.
  - `/statistics` calls `logSum.sumLogs()` in the server process for `LOG_FOLDER` (`refreshLogSummary()`), at most every `LOG_SUM_INTERVAL` (300 s) per process; an error only goes to the server log. `sumLogs()` writes a temporary file and renames it, so readers never see half a `.sum` file. On the command line `logSum.py` uses the repository's `log/` folder, the default `LOG_FOLDER`.
  - The server only refreshes the current month. The previous month needs one more summary after it has ended: README.md describes a monthly cronjob `logSum.py 1` on the 2nd of the month (the log counts months in UTC).
- **Deployment:** `server/localconda/Makefile` sets up a Miniconda environment with gunicorn, flask and flask_cors. The production start script `server/run.sh` is gitignored. `server/gunicorn.conf.py` sets gunicorn's worker timeout to 90 s, above `KILLTIME`. Gunicorn only reads it when started from inside `server/` or given `-c`.

### Genome Browser round trip

- **What UCSC sends:** the UCSC Genome Browser sends a region to `/upload` with these tags:
  - the genomic `SEQUENCE_TEMPLATE`;
  - `P3P_GB_POSITION` (`chrom:start-end`);
  - `P3P_GB_EXONS`;
  - `P3P_GB_ORIENTATION` (`+` or `-`);
  - `P3P_GB_DB` and `P3P_GB_RETURN_PATH`.

  On `index.html` the `P3P_GB_*` tags live in hidden inputs.
- **Formats:** `P3P_GB_POSITION` is `chrom:start-end` with a 0-based start, as in BED. `P3P_GB_EXONS` is a comma-separated list of `start-length` pairs, given as 0-based offsets into the genomic sequence.
- **Allowed hosts:** `GB_ALLOWED_HOSTS` lists the official UCSC servers. It exists in `server.py` and in `primer3plus.js`; keep both equal.
- **Loading:** only an upload with `P3P_GB_POSITION` counts as a genome browser upload; for any other `checkForUUID()` empties `P3P_GB_EXONS`. For a genome browser upload it:
  - merges adjacent exons and stores the cleaned list in `P3P_GB_EXONS` (`pocGenomeBrowserCleanORF()`), in every mode;
  - keeps the genomic sequence in `P3P_GB_RAW_SEQUENCE`;
  - empties `P3P_GB_ORIENTATION` (default `+`) if the upload gave no strand;
  - loads the spliced ORF if exons were sent, otherwise sets `SEQUENCE_FIRST_BASE_INDEX` as for the genomic sequence (below).
- **Positions:** a session never changes `PRIMER_FIRST_BASE_INDEX`.
  - The ORF modes set `SEQUENCE_FIRST_BASE_INDEX` to 1.
  - The genomic sequence, one exon and an upload without exons set it to start + 1 (`genomeBrowserFirstBase()`). All positions on the page are then chromosome positions as UCSC shows them; the + 1 only turns the 0-based start into UCSC's 1-based display.
- **Buttons:** they appear only when `P3P_GB_RAW_SEQUENCE` is filled and exons were sent. They rebuild `SEQUENCE_TEMPLATE` from the raw sequence as one of:
  - the spliced ORF, with the exon junctions as overlap positions;
  - the spliced ORF, with the exon junctions as targets;
  - the genomic sequence with exons in upper case;
  - the genomic sequence with one exon as target.

  The old placeholder `-999` in `P3P_GB_EXONS` is gone; `loadP3File()` clears it from older files.
- **Junctions:** a value in `SEQUENCE_OVERLAP_JUNCTION_LIST` is the base left of the junction, as in Primer3. This holds for `-` in the sequence box, the result view and the exon buttons.
- **Session state:** a session lives only in the `P3P_GB_*` fields and `SEQUENCE_FIRST_BASE_INDEX`.
  - `showGenomeBrowserState()` shows or hides the buttons and the info line `OUT_GB_INFO` (`showGenomeBrowserInfo()`: assembly, region counted from 1, strand if the upload sent one).
  - `endGenomeBrowserSession()` empties these fields once another sequence arrives: any sequence file, or a change in the sequence box (`checkRegionsfromSeq()`) after which the template is neither the genomic sequence nor the spliced ORF (`isGenomeBrowserSequence()`, ignoring markers and case). The page then also resets the positions and reads the markers of the new sequence.
  - Older complete files without `P3P_GB_RAW_SEQUENCE` are compared by the length of the region only.
- **Track:** after a run, `runprimer3` writes `p3p_<uuid>.bed` with `createBedText()`. It:
  - tells genomic sequence and ORF apart by the template length (length of the region or sum of the exons; `-999` from older pages still works for the genomic sequence);
  - reads the first base index with `readFirstBaseIndex()` and `SEQUENCE_TEMPLATE` from the Primer3 output;
  - writes BED12 with one block per exon and right primers on strand `-`;
  - writes no track if the return address is not allowed, position or exon list cannot be read, or the sequence length does not fit the region (the user changed the sequence).

  UCSC fetches the track through `/getbed/<uuid>`. The "Return to UCSC Genome Browser" button builds that address only when clicked (`genomeBrowserUrl()`).

### Client (`client/src/`)

- **Pages in the build:** Parcel's only entry point is `index.html`. Parcel finds the other pages by following `<a href>` links, most of them on `primer3plusPackage.html`. A new page must be linked from an existing page, or it is left out of the build.
- **Build-time variables:** Parcel fills in `process.env.API_URL`, `HELP_LINK_URL` and `INDEX_LINK_URL` from `.env.development` or `.env.production`. `primer3manager.js` uses `API_URL` as well: "Check Primer at Primer3Plus" sends to `API_URL + "/upload"` of the same installation. Its `linkHelpTags()` links the labels of the manager settings (the keys of `sett`) to `HELP_LINK_URL`. Like `primer3plus.js` it runs with `debugMode = 0`.
- **Which script runs on which page:**
  - `primer3plus.js` serves `index.html`, `amplicon3plus.html`, `primer3prefold.html`, `primer3compareFiles.html` and `primer3plusAbout.html`. Each `init*()` function looks up its elements by id and does nothing if they are absent. Code in this file must therefore handle elements that don't exist on the current page. For example, the debug fields `P3P_DEBUG_TXT_INPUT`/`_OUTPUT` are missing on `primer3compareFiles.html` and `primer3plusAbout.html`.
  - `primer3manager.js` stands alone. It keeps its primer list in `localStorage` under the key `P3M_ALL_DATA`, which `uploadToPrimer3Manager()` on the main page fills. Every entry that comes in passes through `cleanPrimerList()`: the stored list at start (`readStoredPrimers()`, which also writes the repaired list back) and every JSON, FASTA or RDML import (`addLoadedEntries()`). Afterwards an entry has exactly the fields in `P3M_ENTRY_FIELDS`, all of them text, and `selected` is `"1"` or `"0"`. Entries without a primer sequence are left out with a warning; entries without a name get the first free name `Unnamed_<n>`. Code that reads `primerData` relies on this, so a new field goes into `P3M_ENTRY_FIELDS`. The JSON import accepts any file that starts with `[`. When another window changes `P3M_ALL_DATA` (the main page or a second manager window), the `storage` event makes the manager read the list again (`initStorageListener()`), so that its next change does not overwrite the new list with the old one. It also shows settings changed or deleted in another window. Its settings are the keys of `sett`, stored under their own names; `getSettings()` keeps a stored empty value (an empty spacer). localStorage belongs to the whole host, so the manager never calls `clear()`: "Delete All Primers" (`deleteAllPrimers()`) removes `P3M_ALL_DATA`, "Delete All Data" (`deleteAllData()`) also the settings and `P3M_NEW_DATA` of the main page. It renders the list as the table `P3M_LIST_TABLE` inside the iframe `P3M_LIST`, with values escaped by `encodeForXml()`. `updateList()` rewrites the table and attaches its listeners every time: cells with `data-p3m-show` show that entry, checkboxes with `data-p3m-select` change the selection. The detail fields and "Add to Order" change the entry shown (`showPrimer`); with an empty list `noPrimerShown()` puts them back and warns "Please load or send primers to Primer3Manager first.". `initPageButtons()`, `initPairFields()` and `initSettingFields()` connect the rest of the page. It exports FASTA, JSON and RDML. The FASTA export (`saveFileFasta()`) writes one record per primer, named with spacer and acronym (`GAPDH_F`, `_IN`, `_R`). The import (`readFastaEntries()`) reverses this with the current settings: the acronym at the end of a name picks the field, the records of one name become one entry, and sequences may span several lines. A record joins the last entry of its name only while that entry has no sequence in this field or a later one (order F, IN, R), so two pairs of the same name stay apart. A name without acronym is a left primer and keeps its whole name. The RDML export (`saveFileRdml()`) follows the schemas of versions 1.0 to 1.4: from 1.1 on it writes one placeholder dye `unknown` with a `dyeId` in every target, the sequences come in schema order (forward, reverse, probe, amplicon), and `uniqueTargetIds()` makes target ids unique with `_2`, `_3`, ... RDML has no field for the selection: the export appends ` - display as selected` to the description (written even when the description is empty), and the import reads it from there. The schemas are not in this repository.
  - `primer3statistics.js` serves the statistics page.
- **The scripts load as ES modules** (`<script type="module">`). The code runs in strict mode, so assigning to an undeclared variable throws an error.
- **No inline handlers or scripts.** Neither the pages nor HTML built in JS contain `on…=` attributes or inline `<script>`, so a Content-Security-Policy with `script-src 'self'` stays possible. The notice for browsers without JavaScript is a `<noscript>` block.
  - Give a new button or field an id and attach its listener with `addEventListener`, usually in an `init*()` function.
  - In HTML built as a string, use the `data-` attributes of the listeners described under "Rendering results" and in the manager entry above.
- **Shared helpers are copied, not imported.** Each script has its own copy of the message, tab and tag-value functions, `escapeHtml()` and `saveFile`. `reverseComplement()` exists in `primer3manager.js` and, unused, in `primer3plus.js`: it turns ambiguity codes into their complementary code, so the length stays. When changing one, change every copy.
- **Libraries from npm:** axios and JSZip are `dependencies` in `package.json`. `primer3plus.js` and `primer3statistics.js` start with `import axios from "axios";`, `primer3manager.js` with `import JSZip from "jszip";`, and Parcel bundles them. `npm audit` checks them.
  - Parcel needs two Node polyfills as `devDependencies`: `buffer` for JSZip and `process` for axios (`process.nextTick`). Without them Parcel installs them on its own during the build and changes `package.json`.
  - There is no Babel configuration. Parcel transpiles with SWC for the `browserslist` in `package.json`, and the code uses no `async` that would need a runtime.
- **Tasks:** `PRIMER_TASK` drives the main page.
  - `showTaskSelection()` shows the description element `P3P_EXPLAIN_TASK_<TASK>` and calls `setTaskSelection()` to show or hide the region and primer inputs.
  - `createSaveFileString("primer3")` then drops the tags the task cannot use (for example regions for sequencing primers), adds `PRIMER_EXPLAIN_FLAG=1` and ends the record with `=`.
  - The overhang fields (`SEQUENCE_OVERHANG_LEFT`/`RIGHT`, row `P3P_VIS_OVERHANG_BOXES`) show only for the tasks in `taskUsesOverhangs()`: generic, check primers and cloning. Only for them `createSaveFileString("primer3")` sends the overhangs. Another task hides the row and keeps the values in the form and in saved files.
  - A new task needs changes in all three places, and in `taskUsesOverhangs()` if it uses overhangs.
- **Sequence box:**
  - The template may contain region markers: `<…>` excluded, `[…]` target, `{…}` included, and `-` for an overlap junction. `readRegionsfromSeq()` turns them into the region fields.
  - `getHtmlTagValue()` returns every other textarea, such as `SEQUENCE_QUALITY`, with runs of whitespace turned into single spaces: a Boulder-IO value must stay on one line.
  - `getHtmlTagValue("SEQUENCE_TEMPLATE")` returns `cleanSeq()` of the box: `convertIupacBases()` turns ambiguity codes into N and U into T, then everything but `ACGTNacgtn` (markers, numbers, spaces) is dropped. `isSeqBase()` says which characters count as bases. `cleanSequence()` in `server.py` does the same for Prefold and Amplicon3; keep both in sync.
  - The given primers (`SEQUENCE_PRIMER`, `SEQUENCE_INTERNAL_OLIGO`, `SEQUENCE_PRIMER_REVCOMP`, listed in `PRIMER_INPUT_NAMES`) get `convertIupacBases()` as well: in `getHtmlTagValue()`, in `setHtmlTagValue()` and when the user changes the field (`checkPrimerBases()`). The message (`notePrimerBases()`) also says when `PRIMER_MAX_NS_ACCEPTED` is lower than the primer's number of N. `loadP3File()` reports changed bases of template and primers for sequence and complete files and for uploads. Primer3 searches a given primer character by character in the template, and N matches only N. A primer with N is therefore found without a template or in a template with N at the same places (the "Full Amplicon" from the manager), but not in a template with real bases there.
  - Positions count from `SEQUENCE_FIRST_BASE_INDEX` if it is set, otherwise from `PRIMER_FIRST_BASE_INDEX`, as `p3_get_first_base_index()` does in Primer3. In the client `formFirstBase()` reads this for the form and `resultFirstBase(res)` for a result (falling back to the form); on the server `readFirstBaseIndex()` (BED track) and `runprefold` do it.
  - `SEQUENCE_FIRST_BASE_INDEX` is one of the `SEQUENCE_POSITION_TAGS`, so it travels with sequence files. `loadP3File()` empties it for every file with `SEQUENCE_TEMPLATE`. Older files with a `PRIMER_FIRST_BASE_INDEX` other than 0 or 1 are converted by `convertOldFirstBaseIndex()`.
  - `addSelDecoToSeq()` places each marker exactly once, before the base with the matching number.
- **Rendering results:**
  - The response is parsed into the global object `results`.
  - `calcP3PResultAdditions()` adds tags computed in the browser: `PRIMER_PAIR_<n>_AMPLICON`, `_NAME` and `_SELECTED` for pairs, and `PRIMER_<LEFT|INTERNAL|RIGHT>_<n>_NAME` and `_SELECTED` for single primers. It and `uploadToPrimer3Manager()` take task and Sequence Id from the run (`resultOrFormTag()`), not from the form, and the first base index from `resultFirstBase()`. Names start with the Sequence Id, every run of whitespace turned into `_` (`Primer` if it is empty).
  - `selectedPrimerPair` is the pair shown. A run, a result link and a loaded results file set it back to 0.
  - Loops over single primers test tags with `isPrimerSequenceTag()`: the copy of the input also holds tags that end in `_SEQUENCE`, such as `SEQUENCE_START_CODON_SEQUENCE`.
  - "Check Primers" may run without a sequence. The results then hold no `SEQUENCE_TEMPLATE`, and pairs get an empty amplicon.
  - The `create*` functions build HTML strings, which are written into `#P3P_RESULTS_BOX` with `innerHTML`.
  - Every view of the results (after a run, after paging between pairs, from a results file) ends with `createResultLink()` and `createPrimerStatistics()`. `createResultLink()` writes nothing for results without `P3P_UUID`.
  - Help links in results go to `` `${HELP_LINK_URL}#TAG` `` with `target="p3p_help"`, so that a click does not replace the results. They name the tag with `_TH` where Primer3 does: oligo values (`SELF_ANY`, `SELF_END`, `HAIRPIN`) with `PRIMER_THERMODYNAMIC_OLIGO_ALIGNMENT=1`, `TEMPLATE_MISPRIMING` with `PRIMER_THERMODYNAMIC_TEMPLATE_ALIGNMENT=1`. `PRIMER_<TYPE>_<n>_BOUND` has no `_TH` form.
  - Primer3 3.0 calls the secondary structures `..._STRUCT` (before commit 664d458 `_STUCT`) and writes one only if a structure could be calculated. `secStructHtml()` escapes a structure and then puts back what Primer3 encodes in it: line breaks written as `\n`, box characters written as `U+25xx` and `&deg;`.
  - Every value from `results`, a file or the server that goes into such HTML text passes through `escapeHtml()`. Primer3 echoes its input, and links to results or uploads carry text from other people. Text that is not HTML is set with `textContent`.
  - Messages are plain text: `refresh_message()` escapes them. A message must not contain HTML, so write "°C", not "&deg;C".
  - `initResultsBox()` attaches one `click` and one `change` listener to `P3P_RESULTS_BOX`.
    - Buttons in the built HTML name their action in `data-p3p-action`; `resultsBoxClick()` dispatches it. A new action needs a branch there.
    - Fields whose edits belong in `results` carry `data-p3p-result="1"`; `resultsBoxChange()` passes them to `updateResultsElement()`.
- **Version number:** the version shown to users is `primer3plus_version` in `primer3plus.js`. The version in `package.json` is not kept in sync.
- **Code style:** `.prettierrc` asks for no semicolons and single quotes. The code actually uses semicolons and mostly double quotes, and Prettier is not installed. Don't reformat files; follow the style of the surrounding code.
