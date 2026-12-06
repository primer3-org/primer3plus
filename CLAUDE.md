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

There are no automated tests, linters or CI. Two aids for manual testing:

- `test-form.html` sends a GET to `/api/v1/upload`. For local testing, switch its `action` to the commented-out localhost URL.
- `data/1f/` holds tracked Genome Browser fixtures; the rest of `data/` is gitignored. With both servers running, open `http://localhost:1234/index.html?UUID=1ffef36d-b802-448b-aebe-737c4c7eff10` (FSTL1, minus strand) or the same URL ending in `...eff11` (BIRC5, plus strand). The matching `*_link.txt` file lists the sequence each Genome Browser button should load.

To test the server without a browser, import it and use Flask's test client:

- Point the data and log folders at a temporary directory, as in the example below.
- Stop Python from writing `server/__pycache__/`, which is not gitignored.
- The external programs are looked up on `PATH` for every request, so small stub scripts with the same names can stand in for them.
- `/statistics` is the exception to the temporary folders: it runs `logSum.py`, which always reads and writes the repository's `log/` folder.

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
  - `getHtmlTagValue` and `setHtmlTagValue` in `primer3plus.js` read and write textareas, selects, checkboxes (`"0"`/`"1"`) and text or hidden inputs.
  - `linkHelpTags()` turns each `<a id="TAG_HELP">` into a link to `primer3plusHelp.html#TAG`.
- **`server/settings_files/default_settings.json` defines which tags exist.**
  - Its `def` entry maps each tag to `[default, type]`. Every page fetches the file at startup and loops over `def` to fill, save and load the form.
  - A tag missing from `def` is not saved, and loading it shows "unable to load".
  - Tags that are in `def` on purpose but have no form element are listed in `ignore_tags` in `primer3plus.js`.
  - The same file also holds `replace` (old tag name → new name, used to upgrade old files). It also holds the lists `server_setting_files` and `misspriming_lib_files` (spelled with a double "s"), which fill the settings-file and mispriming-library dropdowns. A new file in `server/settings_files/` or `server/mispriming_lib/` only appears once it is listed there.
- **`default_settings.json` is generated** by `create_tag_files_and_docs.pl` in [primer3docs](https://github.com/primer3-org/primer3docs) (see `server/settings_files/README.md`). Make lasting changes there and only copy them here.
- **A tag's prefix decides where it goes:**
  - `SEQUENCE_*` tags go into sequence files. `PRIMER_*` and `P3P_*` tags go into settings files.
  - `P3P_*` tags exist only in Primer3Plus and are never sent to Primer3. `createSaveFileString("primer3")` removes them. The server runs `primer3_core --strict_tags`, so any unknown tag makes the run fail. Give every new UI-only tag the `P3P_` prefix.
  - `P3_*` tags hold file metadata such as `P3_FILE_TYPE` and `P3_FILE_ID` and are never bound to the form.
- **Primer3's output begins with a copy of its input record**, including lines it rejected, followed by the results. The client reads values such as `SEQUENCE_TEMPLATE` from this copy. Any code that parses the output also sees the lines the user sent.
- **Adding a Primer3 tag** touches these places (commit 84915a4 is an example):
  - Primer3 itself must support the tag. The `primer3_core` on `PATH` has to be built from a Primer3 version that knows it, otherwise `--strict_tags` makes every run fail.
  - `default_settings.json`, changed upstream in primer3docs.
  - The three legacy `*_default_settings.txt` files, which each list the tag with an explicit value.
  - An input and a `_HELP` anchor in `client/src/index.html`.
  - A help entry `<h3><a id="TAG">` in `primer3plusHelp.html`.
- **Checking that these stay in sync:** temporarily set `var debugMode = 2` in `primer3plus.js`. The page then warns about tags that have no form element or help anchor, and about `PRIMER_`/`SEQUENCE_` element ids that have no tag. The "Debug Information" checkbox only switches to level 1, which shows a tab with the raw Primer3 input and output.

### Server (`server/server.py`)

- **Run files:** all routes live under `/api/v1/`. Each run gets a uuid4 and writes its files to `data/<first 2 chars of uuid>/<prefix>_<uuid>_*`. The prefix is `p3p_` for Primer3, `prf_` for Prefold and `a3p_` for Amplicon3.
- **Responses:**
  - Success is `{"outfile": "<Boulder-IO text>"}`. The server appends its own tags, such as `P3P_UUID`, `P3P_ERROR` and `P3P_GB_FILE`.
  - Most errors are HTTP 400 with `{"errors": [{"title": ...}]}`. The client's axios `.catch` handlers read this shape, so new error paths should return it too.
- **Primer3 input:** `runprimer3` removes `PRIMER_THERMODYNAMIC_PARAMETERS_PATH`. It also rewrites mispriming-library file names into absolute paths under `server/mispriming_lib/`.
- **Timeouts:** any external process still running after `KILLTIME` (60 s) is killed.
- **Command-line arguments:** Prefold and Amplicon3 pass user values to UNAFold and `amplicon3_core` as command-line arguments. For each value:
  - convert it with `float()` or `int()` before use;
  - catch `ValueError`;
  - on failure, answer with an `errors` reply (HTTP 400) instead of passing the text on.
- **UUID hand-off:**
  - `/upload` accepts GET or POST from outside sites such as the UCSC Genome Browser. It saves the tags it receives to `p3p_<uuid>_upload.txt` and redirects to `$URL_INDEX?UUID=<uuid>`. `URL_INDEX` defaults to `http://localhost:1234/index.html`.
  - `/upload` keeps only names made of letters, digits and `_`. In values it replaces `=` and line breaks with `_` (`cleanBoulderText()`).
  - On `index.html`, `checkForUUID()` then calls `/loadServerData`, which returns that upload file plus any saved input and output.
  - Prefold uses the same route: it writes `p3p_<uuid>_upload.txt`, and its "Send to Primer3Plus" button opens `index.html?UUID=…`.
  - Links to results reuse the UUID. The page calls them "valid 3 days", but no cleanup script is in this repo.
- **Usage logging:**
  - `logData()` appends one TSV row per event to `log/p3_runs_YYYY_MM.log`. `log/README.md` lists the columns. The client IP comes from nginx's `X-Real-IP` header and is anonymized.
  - `logSum.py [monthsBack]` writes monthly `.sum` files. `/statistics` adds these up, and `joinSumFiles.py` merges them into `log/joinSum.out`.
  - `/statistics` runs `python3 logSum.py` relative to the current directory. The summaries therefore only refresh when the server was started from inside `server/`.
- **Deployment:** `server/localconda/Makefile` sets up a Miniconda environment with gunicorn, flask and flask_cors. The production start script `server/run.sh` is gitignored. `server/gunicorn.conf.py` sets gunicorn's worker timeout to 90 s, above `KILLTIME`. Gunicorn only reads it when started from inside `server/` or given `-c`.

### Genome Browser round trip

- **What UCSC sends:** the UCSC Genome Browser sends a region to `/upload` with these tags:
  - the genomic `SEQUENCE_TEMPLATE`;
  - `P3P_GB_POSITION` (`chrom:start-end`);
  - `P3P_GB_EXONS`;
  - `P3P_GB_ORIENTATION` (`+` or `-`);
  - `P3P_GB_DB` and `P3P_GB_RETURN_PATH`.

  On `index.html` the `P3P_GB_*` tags live in hidden inputs.
- **Exon format:** `P3P_GB_EXONS` is a comma-separated list of `start-length` pairs, given as 0-based offsets into the genomic sequence.
- **Loading:** `checkForUUID()`:
  - keeps the genomic sequence in `P3P_GB_RAW_SEQUENCE`;
  - merges adjacent exons into `window.gb_exons` (`pocGenomeBrowserCleanORF()`);
  - sets `PRIMER_FIRST_BASE_INDEX` to 0;
  - if exons were sent, loads the spliced ORF.
- **Buttons:** the Genome Browser buttons rebuild `SEQUENCE_TEMPLATE` from the raw sequence as one of:
  - the spliced ORF, with the exon junctions as overlap positions;
  - the spliced ORF, with the exon junctions as targets;
  - the genomic sequence with exons in upper case, which sets `P3P_GB_EXONS` to `-999`;
  - the genomic sequence with one exon as target.
- **Track:** after a run, `runprimer3` writes `p3p_<uuid>.bed`, which maps primer positions back through the exon offsets to genome coordinates. `-999` means no exon mapping and a one-base shift. UCSC fetches the track through `/getbed/<uuid>`, linked from the "Return to UCSC Genome Browser" button.

### Client (`client/src/`)

- **Pages in the build:** Parcel's only entry point is `index.html`. Parcel finds the other pages by following `<a href>` links, most of them on `primer3plusPackage.html`. A new page must be linked from an existing page, or it is left out of the build.
- **Build-time variables:** Parcel fills in `process.env.API_URL`, `HELP_LINK_URL` and `INDEX_LINK_URL` from `.env.development` or `.env.production`. `primer3manager.js` does not use them; it hard-codes its upload URL.
- **Which script runs on which page:**
  - `primer3plus.js` serves `index.html`, `amplicon3plus.html`, `primer3prefold.html`, `primer3compareFiles.html` and `primer3plusAbout.html`. Each `init*()` function looks up its elements by id and does nothing if they are absent. Code in this file must therefore handle elements that don't exist on the current page.
  - `primer3manager.js` stands alone. It keeps its primer list in `localStorage` under the key `P3M_ALL_DATA`, which `uploadToPrimer3Manager()` on the main page fills. It renders the list as the table `P3M_LIST_TABLE` inside the iframe `P3M_LIST`, with values escaped by `encodeForXml()`. `updateList()` rewrites the table and attaches its listeners every time: cells with `data-p3m-show` show that entry, checkboxes with `data-p3m-select` change the selection. `initPageButtons()`, `initPairFields()` and `initSettingFields()` connect the rest of the page. It exports FASTA, JSON and RDML.
  - `primer3statistics.js` serves the statistics page.
- **The scripts load as ES modules** (`<script type="module">`). The code runs in strict mode, so assigning to an undeclared variable throws an error.
- **No inline handlers or scripts.** Neither the pages nor HTML built in JS contain `on…=` attributes or inline `<script>`, so a Content-Security-Policy with `script-src 'self'` stays possible. The notice for browsers without JavaScript is a `<noscript>` block.
  - Give a new button or field an id and attach its listener with `addEventListener`, usually in an `init*()` function.
  - In HTML built as a string, use the `data-` attributes of the listeners described under "Rendering results" and in the manager entry above.
- **Shared helpers are copied, not imported.** Each script has its own copy of the message, tab and tag-value functions, `escapeHtml()` and `saveFile`. When changing one, change every copy.
- **Bundled libraries:** axios (`static/libs/axios-0.27.0.min.js`) loads as a classic script and provides a global `axios`. `static/js/jszip.js` is loaded with `require` by the manager. Neither comes from npm.
- **Tasks:** `PRIMER_TASK` drives the main page.
  - `showTaskSelection()` shows the description element `P3P_EXPLAIN_TASK_<TASK>` and calls `setTaskSelection()` to show or hide the region and primer inputs.
  - `createSaveFileString("primer3")` then drops the tags the task cannot use (for example regions for sequencing primers), adds `PRIMER_EXPLAIN_FLAG=1` and ends the record with `=`.
  - A new task needs changes in all three places.
- **Sequence box:**
  - The template may contain region markers: `<…>` excluded, `[…]` target, `{…}` included, and `-` for an overlap junction. `readRegionsfromSeq()` turns them into the region fields.
  - `getHtmlTagValue("SEQUENCE_TEMPLATE")` returns only the letters `ACGTNacgtn`, so markers, numbers and other IUPAC codes are dropped.
  - Region positions count from `PRIMER_FIRST_BASE_INDEX`.
- **Rendering results:**
  - The response is parsed into the global object `results`.
  - `calcP3PResultAdditions()` adds tags computed in the browser: `PRIMER_PAIR_<n>_AMPLICON`, `_NAME` and `_SELECTED`.
  - The `create*` functions build HTML strings, which are written into `#P3P_RESULTS_BOX` with `innerHTML`.
  - Every value from `results`, a file or the server that goes into such HTML text passes through `escapeHtml()`. Primer3 echoes its input, and links to results or uploads carry text from other people. Text that is not HTML is set with `textContent`.
  - Messages are plain text: `refresh_message()` escapes them. A message must not contain HTML, so write "°C", not "&deg;C".
  - `initResultsBox()` attaches one `click` and one `change` listener to `P3P_RESULTS_BOX`.
    - Buttons in the built HTML name their action in `data-p3p-action`; `resultsBoxClick()` dispatches it. A new action needs a branch there.
    - Fields whose edits belong in `results` carry `data-p3p-result="1"`; `resultsBoxChange()` passes them to `updateResultsElement()`.
- **Version number:** the version shown to users is `primer3plus_version` in `primer3plus.js`. The version in `package.json` is not kept in sync.
- **Code style:** `.prettierrc` asks for no semicolons and single quotes. The code actually uses semicolons and mostly double quotes, and Prettier is not installed. Don't reformat files; follow the style of the surrounding code.
