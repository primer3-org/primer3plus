# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Primer3Plus is a web interface for [Primer3](https://github.com/primer3-org/primer3), which designs PCR primers. Two independent parts talk over HTTP:

- `server/server.py`: a Flask API in one file. It writes each request to disk and runs command-line tools on it: `primer3_core` and `amplicon3_core` from Primer3, and `hybrid-ss-min` from UNAFold for the Prefold page. A missing program only breaks the page that uses it.
- `client/`: static pages in plain JavaScript without a framework, bundled with Parcel 2.

## Commands

Only the coming Primer3 release 3.0 is supported: the server reads its exit codes, and Primer3 2.6.1 rejects the empty values the client sends. Build it once:

```bash
git clone https://github.com/primer3-org/primer3.git
cd primer3/src && make                   # builds primer3_core and amplicon3_core
```

Server (from the repo root; Python 3 with Flask and flask-cors):

```bash
export PATH=$PATH:/path/to/primer3/src
python3 server/server.py                 # http://127.0.0.1:3300/api/v1 in Flask debug mode
```

`P3P_HOST=0.0.0.0` makes it reachable from the network and turns the debugger off; `P3P_DEBUG=1` or `0` sets the debugger in either case.

Client (Node 20 or later):

```bash
cd client
npm install
npm run dev     # http://localhost:1234, reads .env.development
npm run build   # writes client/dist; needs client/.env.production (gitignored)
```

The scripts import axios and JSZip from npm, so the pages only run through Parcel.

### Testing

There are no automated tests, linters or CI.

- `data/1f/` holds tracked Genome Browser fixtures (the rest of `data/` is gitignored). With both servers running, open `http://localhost:1234/index.html?UUID=1ffef36d-b802-448b-aebe-737c4c7eff10` (FSTL1, minus strand) or the same URL ending in `...eff11` (BIRC5, plus strand). The `*_link.txt` files list what each Genome Browser button should load.
- `test-form.html` sends an upload to the local server.
- JavaScript functions that don't touch the page run in Node, copied into an `.mjs` file (strict mode, as in the browser).

To test the server without a browser, use Flask's test client with data and log folders in a temporary directory, and don't leave `server/__pycache__/` behind. Small stub scripts named like the external programs can stand in for them on `PATH`.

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

## Data model: Primer3 tags

All data travels as Primer3 Boulder-IO text: form state, saved files, requests and responses. Each line holds one `TAG=VALUE` with exactly one `=`; `splitBoulderLine()` turns any further `=` into `_`.

- **Each form element's `id` is a tag name**, for example `<input id="PRIMER_MAX_TM">`. `getHtmlTagValue()` and `setHtmlTagValue()` in `primer3plus.js` read and write them. Tell inputs apart by the property `.type`, never by `getAttribute("type")`: Parcel's minifier removes `type="text"`.
- **`server/settings_files/default_settings.json` defines which tags exist.** Its `def` maps each tag to `[default, type]`, and every page loops over it to fill, save and load the form. A tag missing from `def` is not saved and fails to load; a tag in `def` without a form element goes into `ignore_tags` in `primer3plus.js`.
  - The file is generated in [primer3docs](https://github.com/primer3-org/primer3docs) (see `server/settings_files/README.md`): make lasting changes there.
  - It also holds `replace` (old tag names, used only by "Convert Old Tags" on the compare page) and the lists `server_setting_files` and `misspriming_lib_files` (sic) that fill the dropdowns. A new file in `server/settings_files/` or `server/mispriming_lib/` appears only once it is listed there.
- **The prefix decides where a tag goes:**
  - `SEQUENCE_*` into sequence files, `PRIMER_*` and `P3P_*` into settings files.
  - `P3P_*` exist only in Primer3Plus and are never sent to Primer3. The server runs `primer3_core --strict_tags`, where any unknown tag fails the run: **every new UI-only tag needs the `P3P_` prefix.**
  - `P3_*` are file metadata such as `P3_FILE_TYPE`, never bound to the form.
  - `P3P_TMP_*` are never written to files; they only fill other tags.
  - `P3P_GB_*` (Genome Browser session) go only into complete files.
- **Primer3's output starts with a copy of its input**, including rejected lines. Code that parses the output also sees what the user sent, for example tags ending in `_SEQUENCE` that are no primers (`isPrimerSequenceTag()`).
- **Loading resets the form.** A server settings file or a complete file first sets every tag to its default (`setHTMLParameters(defSet)`); call `showTaskSelection()`, `showGenomeBrowserState()` and `showDebugState()` afterwards. A sequence file resets only the `SEQUENCE_POSITION_TAGS` (regions, junctions, first base index, …).
- **Positions** count from `SEQUENCE_FIRST_BASE_INDEX` if it is set, otherwise from `PRIMER_FIRST_BASE_INDEX`, as in Primer3; the two are never added. Read them with `formFirstBase()` and `resultFirstBase()` in the client and `readFirstBaseIndex()` on the server.

**Adding a Primer3 tag** (example: commit 84915a4) touches:

- Primer3 itself: the `primer3_core` on `PATH` must know the tag, or `--strict_tags` fails every run.
- `default_settings.json`, changed upstream in primer3docs.
- The `*_default_settings.txt` files that reproduce old versions: give the tag the value that keeps the old behaviour.
- An input and an `<a id="TAG_HELP">` label in `client/src/index.html`, and a help entry `<h3><a id="TAG">` in `primer3plusHelp.html`.
- `SEQUENCE_POSITION_TAGS` in `primer3plus.js`, for a `SEQUENCE_` tag with positions or per-base values.

To check that tags, form elements and help anchors match, temporarily set `var debugMode = 2` in `primer3plus.js`; the page then warns about every mismatch.

## Server

- **Run files:** all routes live under `/api/v1/`. Each run gets a uuid4 and writes `data/<first 2 chars>/<prefix>_<uuid>_*` (`p3p_` Primer3, `prf_` Prefold, `a3p_` Amplicon3). Links to results reuse the UUID.
- **Responses:** success is `{"outfile": "<Boulder-IO text>"}`, with server tags such as `P3P_UUID` appended.
  - Refused user input (over a limit, unknown library, no number) goes through `inputError()`: HTTP 200 with `P3P_ERROR=…`, no `P3P_UUID`, and no program runs. Use it for every new input check.
  - Faults of the server itself (program missing, `OSError`) are HTTP 400 with `{"errors": [{"title": …}]}`; `httpError()` answers all other HTTP errors in the same shape. The client reads them with `serverErrorText()`.
- **Before `primer3_core` runs**, the server removes forbidden tags (paths, `P3_FILE_FLAG`, …) and result tags, accepts only listed mispriming libraries, checks the limits in `checkP3Input()` and caps the memory.
- **User values as command-line arguments** (Prefold, Amplicon3): read them with `readNumber()`, check with `x is None or not (lo <= x <= hi)` (this also refuses `nan`), refuse with `inputError()`. Never pass the text on.
- **`/upload`** takes tags from outside sites such as the UCSC Genome Browser, cleans names and values (`cleanBoulderText()`), saves them as `p3p_<uuid>_upload.txt` and redirects to `$URL_INDEX?UUID=<uuid>`. `index.html` then loads them through `/loadServerData`.
- **Timeouts:** every external process is killed after `KILLTIME` (60 s). Production runs gunicorn behind nginx; the worker timeout in `server/gunicorn.conf.py` must stay above `KILLTIME`.
- **Logging:** `logData()` writes one row per event to `log/p3_runs_YYYY_MM.log` (columns in `log/README.md`), anonymizes the client IP and must never make a request fail. `logSum.py` and `/statistics` summarize the log.

## Genome Browser round trip

UCSC sends a region to `/upload`: the genomic `SEQUENCE_TEMPLATE`, `P3P_GB_POSITION` (`chrom:start-end`, 0-based start as in BED), `P3P_GB_EXONS` (`start-length` pairs, 0-based offsets into the sequence), `P3P_GB_ORIENTATION`, `P3P_GB_DB` and `P3P_GB_RETURN_PATH`.

- A session lives only in the hidden `P3P_GB_*` fields and `SEQUENCE_FIRST_BASE_INDEX`. It ends (`endGenomeBrowserSession()`) when another sequence arrives.
- The genomic modes set `SEQUENCE_FIRST_BASE_INDEX` to start + 1, so positions are chromosome positions as UCSC shows them; the ORF modes set it to 1. A session never changes `PRIMER_FIRST_BASE_INDEX`.
- A value in `SEQUENCE_OVERLAP_JUNCTION_LIST` is the base left of the junction, as in Primer3.
- After a run the server writes a BED12 track (`createBedText()`) that UCSC fetches through `/getbed/<uuid>`.

## Client (`client/src/`)

- **Pages:** Parcel's only entry point is `index.html`. It finds the other pages through `<a href>` links, most of them on `primer3plusPackage.html`; a page that nothing links to is left out of the build. Unlinked files such as `robots.txt` are copied by `client/copyStaticFiles.mjs`.
- **Build-time variables:** Parcel fills in `process.env.API_URL`, `HELP_LINK_URL` and `INDEX_LINK_URL` from `.env.development` or `.env.production`.
- **Scripts:**
  - `primer3plus.js` serves `index.html`, `amplicon3plus.html`, `primer3prefold.html`, `primer3compareFiles.html` and `primer3plusAbout.html`. Its code must cope with elements missing on the current page.
  - `primer3manager.js` stands alone. Its primer list lives in `localStorage` under `P3M_ALL_DATA`, which the main page fills. Every entry passes through `cleanPrimerList()`, so a new field goes into `P3M_ENTRY_FIELDS`. localStorage belongs to the whole host: never call `localStorage.clear()`.
  - `primer3statistics.js` serves the statistics page.
- **ES modules in strict mode:** assigning to an undeclared variable throws.
- **No inline handlers or scripts**, so a Content-Security-Policy with `script-src 'self'` stays possible. Give a new element an id and attach its listener with `addEventListener` in an `init*()` function. HTML built as a string uses `data-` attributes instead: `data-p3p-action` (dispatched by `resultsBoxClick()`) and `data-p3p-result` in the results box, `data-p3m-*` in the manager.
- **Escaping:** every value from results, files or the server that goes into HTML passes through `escapeHtml()` (`encodeForXml()` in the manager): Primer3 echoes its input, and links to results carry text from other people. Messages are plain text that `refresh_message()` escapes: write "°C", not "&deg;C".
- **Tasks:** `PRIMER_TASK` drives the main page. A new task needs changes in `showTaskSelection()` (with its element `P3P_EXPLAIN_TASK_<TASK>`), in `setTaskSelection()`, in `createSaveFileString("primer3")`, which drops the tags a task cannot use, and in `taskUsesOverhangs()` if it uses overhangs.
- **Sequence box:** the template may hold region markers: `<…>` excluded, `[…]` target, `{…}` included, `-` overlap junction. `cleanSeq()` turns IUPAC ambiguity codes into N and U into T, then drops everything but `ACGTN`. Given primers get the same base conversion.
- **Results** are parsed into the global object `results`; `calcP3PResultAdditions()` adds names, amplicons and the selection. "Check Primers" may run without a sequence, so results may lack `SEQUENCE_TEMPLATE`.
- **npm:** `buffer` and `process` in `devDependencies` are polyfills Parcel needs for JSZip and axios. Without them Parcel installs them itself and changes `package.json`.

## Kept twice: change both

- Input limits: `checkP3Input()` in the server and `checkPrimer3Input()` in the client; the Amplicon3 limits in `runa3()` and `runAmplicon3()`.
- `GB_ALLOWED_HOSTS`, the official UCSC servers, in `server.py` and `primer3plus.js`. `/upload` drops a return address on any other host.
- `cleanSequence()` in `server.py` and `cleanSeq()` in the client.
- Shared helpers are copied, not imported: each script has its own message, tab and tag-value functions, `escapeHtml()` and `saveFile`; `serverErrorText()` is in `primer3plus.js` and `primer3statistics.js`, `reverseComplement()` in the manager and, unused, in `primer3plus.js`.

## Conventions

- The version shown to users is `primer3plus_version` in `primer3plus.js`, not the one in `package.json`.
- `.prettierrc` asks for no semicolons and single quotes, but the code uses semicolons and mostly double quotes, and Prettier is not installed. Don't reformat; follow the surrounding code.
- In the client scripts `var` is for variables of a whole function or module and stands at its top level; inside blocks and loops use `let` (`for (let i …)`).
- Keep this file short. Add a rule only if later changes must follow it and the code at hand does not show it; don't describe individual fixes here.
