#! /usr/bin/env python3

#   Copyright (C) 2018 by Andreas Untergasser
#   All rights reserved.
# 
#   This file is part of Primer3Plus. Primer3Plus is a web interface to Primer3.
# 
#   The Primer3Plus is free software: you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation; either version 3 of the License, or
#   (at your option) any later version.
# 
#   Primer3Plus is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
# 
#   You should have received a copy of the GNU General Public License
#   along with this Primer3Plus. If not, see <https:# www.gnu.org/licenses/>.

import os
import errno
import uuid
import re
import subprocess
import threading
import resource
import argparse
import json
import datetime
import time
from urllib.parse import urlsplit
from subprocess import call, Popen, PIPE
from flask import Flask, send_file, flash, send_from_directory, request, redirect, url_for, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from werkzeug.exceptions import HTTPException
from ipaddress import ip_address
import logSum  # server/ is on sys.path, like for this module

P3PWS = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
CORS(app)
app.config['PRIMER3PLUS'] = os.path.join(P3PWS, "..")
app.config['UPLOAD_FOLDER'] = os.path.join(app.config['PRIMER3PLUS'], "data")
app.config['LOG_FOLDER'] = os.path.join(app.config['PRIMER3PLUS'], "log")
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024   #maximum of 8MB
app.config['MAX_FORM_MEMORY_SIZE'] = app.config['MAX_CONTENT_LENGTH']  # one field (P3_INPUT_FILE) may use it all

app.config['BASEURL'] = os.environ.get('URL_INDEX', 'http://localhost:1234/index.html')

KILLTIME = 60 # time in seconds till Primer3 is killed! Keep gunicorn's timeout (gunicorn.conf.py) above it.
LOGP3RUNS = True  # log the primer3 runs
LOGIPANONYM = True  # anonymize the ip address in log files
LOG_SUM_INTERVAL = 300  # seconds: /statistics summarizes the usage log at most this often

# Limits for one Primer3 run (runprimer3). The browser checks the same
# limits in checkPrimer3Input() in primer3plus.js.
MAX_TEMPLATE_LENGTH = 100000  # longest SEQUENCE_TEMPLATE in bp (Primer3 and Amplicon3)
MAX_NUM_RETURN = 100          # most primer pairs a run may return (PRIMER_NUM_RETURN)
MAX_NUM_RETURN_SEQUENCING = 10000  # for pick_sequencing_primers; createSaveFileString() in primer3plus.js sends 1000
P3_MEMORY_LIMIT_MB = 250      # address space of primer3_core; 100,000 bp need about 200 MB

# Exit codes of primer3_core and amplicon3_core (p3_exit_codes.h in Primer3 3.0).
# A negative returncode from subprocess means the program was killed by a signal.
P3_EXIT_OK = 0
P3_EXIT_USAGE = 1           # invalid command line options
P3_EXIT_OUT_OF_MEMORY = 2
P3_EXIT_EMPTY_INPUT = 3     # no input record (primer3_core)
P3_EXIT_INPUT_ERROR = 4     # the input cannot be read or used
P3_EXIT_OUTPUT_ERROR = 5    # the output cannot be written

# Tags that make Primer3 read or write files at paths taken from the request.
# runprimer3 deletes these lines before the input reaches Primer3.
P3_FORBIDDEN_TAGS = {"P3_FILE_FLAG", "PRIMER_THERMODYNAMIC_PARAMETERS_PATH",
                     "PRIMER_MASK_KMERLIST_PATH", "PRIMER_MASK_KMERLIST_PREFIX",
                     "PRIMER_MASK_TEMPLATE"}

# Tags of the Primer3 output that hold results, for example
# PRIMER_LEFT_NUM_RETURNED, PRIMER_LEFT_0 or PRIMER_PAIR_0_PRODUCT_SIZE.
# Primer3 copies every input line into its output: sent as input, these would
# look like results. runprimer3 deletes them before the input reaches Primer3.
P3_RESULT_TAG = re.compile(r"PRIMER_(LEFT|RIGHT|INTERNAL|PAIR)_(NUM_RETURNED|\d+(_.*)?)")

# Mispriming libraries: only the files the server offers in its dropdowns
# (list "misspriming_lib_files" in default_settings.json) may reach Primer3.
P3_LIB_DIR = os.path.join(P3PWS, "mispriming_lib")
P3_LIB_TAGS = ("PRIMER_MISPRIMING_LIBRARY", "PRIMER_INTERNAL_MISHYB_LIBRARY")

# Genome browsers that may send sequences to /upload and receive the BED
# track of a run: the official UCSC servers, see https://genome.ucsc.edu/mirror.html
# A P3P_GB_RETURN_PATH on any other host is dropped. Keep in sync with
# GB_ALLOWED_HOSTS in client/src/static/js/primer3plus.js.
GB_ALLOWED_HOSTS = ("genome.ucsc.edu", "genome-euro.ucsc.edu", "genome-asia.ucsc.edu")

# Primer types in the BED track: tag prefix in the Primer3 output, name, strand, color
GB_PRIMER_TYPES = (("PRIMER_LEFT", "Left_Primer", "+", "204,204,255"),
                   ("PRIMER_INTERNAL", "Internal_Primer", "+", "0,0,0"),
                   ("PRIMER_RIGHT", "Right_Primer", "-", "250,240,75"))

# Prefold folds only SEQUENCE_INCLUDED_REGION, if one is given
PREFOLD_REGION_ERROR = ("SEQUENCE_INCLUDED_REGION must have the form start,length, "
                        "lie inside the sequence and be at least 20 bp long.")

def loadAllowedLibraries():
    """Return the set of library file names listed in default_settings.json"""
    settingsPath = os.path.join(P3PWS, "settings_files", "default_settings.json")
    with open(settingsPath, "r", encoding="utf-8") as settingsFile:
        settings = json.load(settingsFile)
    allowed = set()
    for libEntry in settings["misspriming_lib_files"]:
        # Each entry looks like {"name": "HUMAN", "file": "humrep_and_simple.txt"}
        allowed.add(libEntry["file"])
    return allowed

P3_ALLOWED_LIBS = loadAllowedLibraries()


def p3_count(data, tag):
    """Return the number in the line tag=<number> of the Primer3 output, 0 if
       there is none. Primer3's own line follows the copy of the input: take
       the last one."""
    found = re.findall(r"^" + tag + r"=(\d+)$", data, re.M)
    if len(found) == 0:
        return 0
    return int(found[-1])


def logData(pProg, pKey, pValue, uuid):
    """Appends one row to the usage log (columns see log/README.md). Logging
    must never make a request fail: an error only goes to the server log."""
    if not LOGP3RUNS:
        return
    try:
        writeLogLine(pProg, pKey, pValue, uuid)
    except Exception:
        app.logger.exception("Could not write the usage log")


def writeLogLine(pProg, pKey, pValue, uuid):
    runTime = datetime.datetime.now(datetime.timezone.utc)
    addLine = runTime.strftime("%Y-%m-%dT%H:%M:%S")
    addLine += "\t" + pProg + "\t" + pKey + "\t" + pValue + "\t" + uuid + "\t"
    addLine += logAddress()
    addLine += "\t\t"
    if 'User-Agent' in request.headers:
        addLine += request.headers.get('User-Agent').replace("\t", " ")
    addLine += "\n"
    os.makedirs(app.config['LOG_FOLDER'], exist_ok=True)
    statFile = os.path.join(app.config['LOG_FOLDER'], "p3_runs_" + runTime.strftime("%Y_%m") + ".log")
    with open(statFile, "a", encoding="utf-8") as stat:
        stat.write(addLine)


def logAddress():
    """The client address for the usage log, anonymized if LOGIPANONYM is set.
    It comes from nginx; add to the location section of its config:
    proxy_set_header X-Real-IP $remote_addr;
    Empty if the header is missing or holds no single IP address, for example
    "unknown" or a list "1.2.3.4, 5.6.7.8"."""
    if 'X-Real-IP' not in request.headers:
        return ""
    try:
        address = ip_address(request.headers.get('X-Real-IP').strip())
    except ValueError:
        return ""
    if not LOGIPANONYM:
        return str(address)
    mod_ip = bytearray(address.packed)
    if len(mod_ip) == 4:
        mod_ip[3] = 0
    if len(mod_ip) == 16:
        for count_ip in range(6, len(mod_ip)):
            mod_ip[count_ip] = 0
    return str(ip_address(bytes(mod_ip)))


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in set(['json', 'fa', 'bed'])

uuid_re = re.compile(r'(^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})-{0,1}([ap]{0,1})([cj]{0,1})$')


def is_valid_uuid(s):
   return uuid_re.match(s) is not None


def removeForbiddenTags(text):
    """Delete every line whose tag is in P3_FORBIDDEN_TAGS or is a result tag
       of Primer3 (P3_RESULT_TAG)"""
    keep = []
    for line in text.split("\n"):
        tag = line.split("=", 1)[0]
        if tag in P3_FORBIDDEN_TAGS:
            continue
        if P3_RESULT_TAG.fullmatch(tag):
            continue
        keep.append(line)
    return "\n".join(keep)


def rewriteLibraries(text):
    """Replace library names with their path in P3_LIB_DIR.
       Returns (new text, None) or (None, error message)."""
    res = []
    for line in text.split("\n"):
        tag, sep, val = line.partition("=")
        if sep and tag in P3_LIB_TAGS:
            val = val.strip()
            if val == "" or val.upper() == "NONE":
                line = tag + "="    # empty value: Primer3 uses no library
            elif val in P3_ALLOWED_LIBS:
                line = tag + "=" + os.path.join(P3_LIB_DIR, val)
            else:
                shownName = re.sub(r"[^A-Za-z0-9_.\-]", "", val)[:60]
                return None, "Unknown mispriming library: " + shownName
        res.append(line)
    return "\n".join(res), None


def hideLibraryPaths(text):
    """Library paths back to the names the page offers (see rewriteLibraries())"""
    return text.replace(P3_LIB_DIR + os.sep, "")


def checkP3Input(text):
    """Check the Primer3 input against the limits of this server.
       Returns an error message, or None if the input may go to Primer3."""
    recordEnded = False
    highestNumReturn = None
    task = ""
    for line in text.split("\n"):
        if recordEnded:
            if line.strip() != "":
                return "Only one record per run allowed."
            continue
        if line == "=":
            recordEnded = True
            continue
        tag, sep, val = line.partition("=")
        if tag == "SEQUENCE_TEMPLATE":
            seqLength = len(val.strip())
            if seqLength > MAX_TEMPLATE_LENGTH:
                return ("Sequence too long (" + "{:,}".format(seqLength) + " bp > " +
                        "{:,}".format(MAX_TEMPLATE_LENGTH) + " bp).")
        if tag == "PRIMER_TASK":
            task = val.strip()
        if tag == "PRIMER_NUM_RETURN":
            try:
                numReturn = int(val.strip())
            except ValueError:
                continue  # Primer3 reports the illegal value itself
            if highestNumReturn is None or numReturn > highestNumReturn:
                highestNumReturn = numReturn
    # The limit depends on PRIMER_TASK, which may follow PRIMER_NUM_RETURN
    limit = MAX_NUM_RETURN
    if task == "pick_sequencing_primers":
        limit = MAX_NUM_RETURN_SEQUENCING
    if highestNumReturn is not None and highestNumReturn > limit:
        return ("Number To Return too high (" + str(highestNumReturn) + " > " +
                str(limit) + ").")
    return None


def limitP3Memory():
    """Runs in the child process just before primer3_core starts"""
    limit = P3_MEMORY_LIMIT_MB * 1024 * 1024
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY and hard < limit:
        limit = hard  # the server already runs with a lower limit
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def outputHasPrimerError(outFile):
    """True if the Primer3 output contains a PRIMER_ERROR line"""
    if not os.path.exists(outFile):
        return False
    with open(outFile, "r", encoding="utf-8", errors="replace") as outHandle:
        for line in outHandle:
            if line.startswith("PRIMER_ERROR="):
                return True
    return False


def readP3ErrorFile(errorFile):
    """Text of the --error file of primer3_core, without the program name
       in front of each line, lines joined with "; " """
    lines = []
    if os.path.exists(errorFile):
        with open(errorFile, "r", encoding="utf-8", errors="replace") as errHandle:
            for line in errHandle:
                line = line.strip()
                if line.startswith("primer3_core: "):
                    line = line[len("primer3_core: "):]
                if line != "":
                    lines.append(line)
    return "; ".join(lines)


def p3ExitMessage(returncode, outFile, errorFile):
    """Message about how primer3_core ended, "" if there is nothing to add"""
    if returncode == P3_EXIT_OK:
        return ""
    if returncode == P3_EXIT_INPUT_ERROR and outputHasPrimerError(outFile):
        # Primer3 wrote the problem as PRIMER_ERROR into its output,
        # the page shows it from there
        return ""
    if returncode == P3_EXIT_OUT_OF_MEMORY:
        return "Primer3 needed more than " + str(P3_MEMORY_LIMIT_MB) + " MB of memory."
    if returncode == P3_EXIT_EMPTY_INPUT:
        return "Primer3 received no input."
    if returncode == P3_EXIT_USAGE:
        # The error file then holds the usage text, not worth showing
        return "Primer3 was called with invalid options."
    if returncode == P3_EXIT_INPUT_ERROR:
        message = "Primer3 could not use the input"
    elif returncode == P3_EXIT_OUTPUT_ERROR:
        message = "Primer3 could not write its output"
    elif returncode < 0:
        message = "Primer3 stopped unexpectedly (signal " + str(-returncode) + ")"
    else:
        message = "Primer3 stopped unexpectedly (exit code " + str(returncode) + ")"
    details = readP3ErrorFile(errorFile)
    if details != "":
        message += ": " + details
    else:
        message += "."
    return message


def saveRunError(outFile, message):
    """Adds the message to the saved output, where the link to the results
       reads it. A failure must not end the request."""
    try:
        with open(outFile, "a", encoding="utf-8") as out:
            out.write("\nP3P_ERROR=" + message + "\n")
    except OSError:
        app.logger.exception("Could not save the error message")


def a3ExitMessage(returncode, errorFile):
    """Message about how amplicon3_core ended, "" if it ran without error"""
    if returncode == P3_EXIT_OK:
        return ""
    if returncode == P3_EXIT_OUT_OF_MEMORY:
        return "Amplicon3 ran out of memory."
    # amplicon3_core writes its problem as a line "amplicon3_core ERROR: ..."
    details = ""
    if os.path.exists(errorFile):
        with open(errorFile, "r", encoding="utf-8", errors="replace") as errHandle:
            for line in errHandle:
                pos = line.find(" ERROR: ")
                if pos >= 0:
                    details = line[pos + len(" ERROR: "):].strip()
    if details != "":
        return details[0].upper() + details[1:]
    if returncode == P3_EXIT_USAGE:
        # The error file then holds the usage text, not worth showing
        return "Amplicon3 was called with invalid options."
    if returncode < 0:
        return "Amplicon3 stopped unexpectedly (signal " + str(-returncode) + ")."
    return "Amplicon3 stopped unexpectedly (exit code " + str(returncode) + ")."


def allowedReturnPath(path):
    """True if path is an http or https address on one of GB_ALLOWED_HOSTS"""
    # Browsers read a backslash as "/", Python does not: refuse it, so that
    # both see the same host. Spaces and control characters have no place either.
    for letter in path:
        if letter <= ' ' or letter == '\\':
            return False
    try:
        parts = urlsplit(path)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in ("http", "https"):
        return False
    if parts.username is not None or port is not None:
        return False
    return parts.hostname in GB_ALLOWED_HOSTS


def inputError(message):
    """Reply for input the server does not accept: no program runs, the page
    shows the message in its message area (P3P_ERROR, no P3P_UUID)."""
    return jsonify({"outfile": "P3P_ERROR=" + message + "\n"}), 200


@app.errorhandler(HTTPException)
def httpError(e):
    """Answer HTTP errors as JSON in the shape the client reads, instead of
    Flask's HTML pages: unknown file (404), request too large (413) and
    unhandled exceptions, which Flask turns into 500 Internal Server Error.
    With the debugger on or PROPAGATE_EXCEPTIONS set, exceptions still reach
    the debugger or the test client."""
    title = e.name
    if e.description:
        title += ": " + e.description
    return jsonify(errors=[{"title": title}]), e.code


def readNumber(text, wholeNumber=False):
    """The number in a Boulder-IO value, or None if the value is no number."""
    try:
        if wholeNumber:
            return int(text.strip())
        return float(text.strip())
    except ValueError:
        return None


def readFirstBaseIndex(tags):
    """The index of the first base, as Primer3 takes it from the Boulder-IO
    tags in the dict tags: SEQUENCE_FIRST_BASE_INDEX if it is set, otherwise
    PRIMER_FIRST_BASE_INDEX, whose default in Primer3 is 0. Positions count
    from it. Returns None if the value that applies is no whole number."""
    seqIndex = tags.get('SEQUENCE_FIRST_BASE_INDEX', '')
    if seqIndex.strip() != "":
        return readNumber(seqIndex, wholeNumber=True)
    primerIndex = tags.get('PRIMER_FIRST_BASE_INDEX', '0')
    return readNumber(primerIndex, wholeNumber=True)


def cleanSequence(text):
    """Keeps the bases of a sequence as the client does (cleanSeq() in
    primer3plus.js): the IUPAC codes for ambiguous bases become N and U
    becomes T, so that all positions stay. Other characters are removed."""
    text = re.sub(r"[BDHKMRSVWY]", "N", text)
    text = re.sub(r"[bdhkmrsvwy]", "n", text)
    text = text.replace("U", "T")
    text = text.replace("u", "t")
    return re.sub(r"[^ACGTNacgtn]", "", text)


def cleanBoulderText(text):
    """Text usable as one Boulder-IO tag or value: replaces "=" and line breaks with "_"."""
    return re.sub(r'[=\r\n]', '_', text)


def readBoulderIO(text):
    """Boulder-IO text as a dict, split at the first "=" of each line"""
    tags = {}
    for line in text.split('\n'):
        parts = line.split('=', 1)
        if len(parts) == 2 and parts[0] != "":
            tags[parts[0]] = parts[1]
    return tags


def parseGbPosition(text):
    """Reads P3P_GB_POSITION, for example "chr17:78214052-78225835".
    UCSC gives the start 0-based like a BED file. Returns (chrom, start, end),
    or None if the text is not such a position."""
    match = re.fullmatch(r'([\w.\-]+):(\d[\d,]*)-(\d[\d,]*)', text.strip())
    if match is None:
        return None
    start = int(match.group(2).replace(',', ''))
    end = int(match.group(3).replace(',', ''))
    if end <= start:
        return None
    return (match.group(1), start, end)


def parseGbExons(text, regionLength):
    """Reads P3P_GB_EXONS: "start-length" pairs, 0-based offsets into the
    genomic sequence, in genome order, for example "200-175,627-110,".
    Returns a list of (start, length), or None if an entry cannot be read,
    overlaps the one before or lies outside the region."""
    exons = []
    lastEnd = 0
    for item in text.split(','):
        item = item.strip()
        if item == "":
            continue
        match = re.fullmatch(r'(\d+)-(\d+)', item)
        if match is None:
            return None
        start = int(match.group(1))
        length = int(match.group(2))
        if length == 0 or start < lastEnd or start + length > regionLength:
            return None
        exons.append((start, length))
        lastEnd = start + length
    return exons


def templateToGenomeBlocks(first, last, exons):
    """Maps the template bases first to last (0-based, both included) onto
    the genomic sequence. Without exons the template is the genomic
    sequence. With exons it is the spliced ORF, the exons joined in order.
    Returns one block (start, end) per exon the bases lie in, end exclusive."""
    if len(exons) == 0:
        return [(first, last + 1)]
    blocks = []
    orfStart = 0
    for exonStart, exonLength in exons:
        orfEnd = orfStart + exonLength
        partStart = max(first, orfStart)
        partEnd = min(last + 1, orfEnd)
        if partStart < partEnd:
            blocks.append((exonStart + partStart - orfStart, exonStart + partEnd - orfStart))
        orfStart = orfEnd
    return blocks


def bedLine(chrom, regionStart, blocks, name, strand, color):
    """One BED12 line. blocks are (start, end) offsets into the region."""
    chromStart = regionStart + blocks[0][0]
    chromEnd = regionStart + blocks[-1][1]
    sizes = ""
    starts = ""
    for blockStart, blockEnd in blocks:
        sizes += str(blockEnd - blockStart) + ","
        starts += str(regionStart + blockStart - chromStart) + ","
    fields = [chrom, str(chromStart), str(chromEnd), name, "0", strand,
              str(chromStart), str(chromEnd), color, str(len(blocks)), sizes, starts]
    return "\t".join(fields) + "\n"


def createBedText(form, outData):
    """BED track with the primers of a run for the UCSC Genome Browser.
    form holds the P3P_GB_* tags the page sends, outData the Primer3 output
    as a dict. Returns "" if the run does not come from a genome browser
    upload or its positions cannot be mapped back to the genome."""
    if not allowedReturnPath(form.get('P3P_GB_RETURN_PATH', '')):
        return ""
    region = parseGbPosition(form.get('P3P_GB_POSITION', ''))
    if region is None:
        return ""
    chrom, regionStart, regionEnd = region
    regionLength = regionEnd - regionStart
    # The length tells what the template is: the genomic sequence is as long
    # as the region, the spliced ORF as long as the exons together. Anything
    # else is a sequence the user changed, which no longer matches the genome.
    # (Older pages send the exon list "-999" with the genomic sequence.)
    template = outData.get('SEQUENCE_TEMPLATE', '')
    templateLength = len(template)
    if templateLength == regionLength:
        exons = []
    else:
        exons = parseGbExons(form.get('P3P_GB_EXONS', ''), regionLength)
        if exons is None or len(exons) == 0:
            return ""
        orfLength = 0
        for exonStart, exonLength in exons:
            orfLength += exonLength
        if templateLength != orfLength:
            return ""
    firstBase = readFirstBaseIndex(outData)
    if firstBase is None:
        return ""

    position = chrom + ':' + str(regionStart + 1) + '-' + str(regionEnd)
    bedtxt = 'browser position ' + position + '\n'
    bedtxt += 'track name="Primer3Plus" description="Primers by Primer3Plus in region '
    bedtxt += position + '" visibility="pack" itemRgb="On"\n'
    bedtxt += bedLine(chrom, regionStart, [(0, regionLength)], "input_range", "+", "100,100,100")
    for tagPrefix, name, strand, color in GB_PRIMER_TYPES:
        try:
            count = int(outData.get(tagPrefix + '_NUM_RETURNED', '0'))
        except ValueError:
            continue
        for num in range(count):
            match = re.fullmatch(r'(-?\d+),(\d+)', outData.get(tagPrefix + '_' + str(num), ''))
            if match is None:
                continue
            pos = int(match.group(1)) - firstBase
            length = int(match.group(2))
            if tagPrefix == "PRIMER_RIGHT":
                # The position of a right primer is its 5' end, the last base it covers
                first = pos - length + 1
                last = pos
            else:
                first = pos
                last = pos + length - 1
            if length == 0 or first < 0 or last >= templateLength:
                continue
            blocks = templateToGenomeBlocks(first, last, exons)
            lineStrand = strand
            if (tagPrefix == "PRIMER_INTERNAL" and
                    outData.get(tagPrefix + '_' + str(num) + '_REVERSE_COMPLEMENTED', '') == '1'):
                lineStrand = "-"
            bedtxt += bedLine(chrom, regionStart, blocks, name + '_' + str(num + 1), lineStrand, color)
    return bedtxt


def p3_watchdog(proc, stat):
    """Kill process on timeout and note in stat"""
    stat['timeout'] = True
    proc.kill()

# Time of the last summary of the usage log in this process
lastLogSum = 0.0
logSumLock = threading.Lock()


def refreshLogSummary():
    """Summarizes the usage log of the current month in LOG_FOLDER into its
    .sum file, at most every LOG_SUM_INTERVAL seconds. Runs in the server
    process: no program to find, and repeated calls cause no load. An error
    only goes to the server log; /statistics then shows the older summary."""
    global lastLogSum
    with logSumLock:
        if time.time() - lastLogSum < LOG_SUM_INTERVAL:
            return
        lastLogSum = time.time()
    try:
        logSum.sumLogs(app.config['LOG_FOLDER'], "p3_runs_", 0, True)
    except Exception:
        app.logger.exception("Could not summarize the usage log")


@app.route('/api/v1/statistics', methods=['POST'])
def runstatistics():
    if request.method == 'POST':
        refreshLogSummary()
        report = [[0, "Date", "xxxxx", "xxxxx"],
                  [1, "Load Settings", "Primer3Plus", "Load_Default_Settings"],
                  [2, "Primer3 + runs", "Primer3Plus", "Primer3_Pick_Success"],
                  [3, "P3 - runs", "Primer3Plus", "Primer3_Pick_Fail"],
                  [4, "Amplicon3 + runs", "Amplicon3Plus", "Success"],
                  [5, "A3 - runs", "Amplicon3Plus", "Error"],
                  [6, "UNAFold runs", "Primer3Prefold", "UNAFold_run"],
                  [7, "P3Statistics", "Primer3Statistics", "View"]]
        pLook = {}
        for col in report:
            pLook[col[2] + "_" + col[3]] = col[0]
        rawData = ""
        logFiles = []
        if os.path.isdir(app.config['LOG_FOLDER']):
            logFiles = [f for f in os.listdir(app.config['LOG_FOLDER']) if os.path.isfile(os.path.join(app.config['LOG_FOLDER'], f))]
        for fil in logFiles:
            if not fil.startswith("p3_runs_"):
                continue
            if not fil.endswith(".sum"):
                continue
            try:
                with open(os.path.join(app.config['LOG_FOLDER'], fil), "r", encoding="utf-8") as res:
                    rawData += res.read()
                rawData += "\n"
            except OSError as e:
                return jsonify(errors=[{"title": "Error: Could not read statistics file " + fil + "!"}]), 400

        finalData = {}
        lineData = rawData.split("\n")
        for row in lineData:
            cells = row.split("\t")
            if len(cells) > 3:
                if cells[0] not in finalData:
                    finalData[cells[0]] = [0, 0, 0, 0, 0, 0, 0, 0]
                curKey = cells[1] + "_" + cells[2]
                if curKey in pLook:
                    finalData[cells[0]][pLook[curKey]] += int(cells[3])
        data = ""
        for col in report:
            data += col[1] + "\t"
        data = re.sub(r"\t$", "\n", data)
        allDates = list(finalData.keys())
        allDates.sort()
        allDates.reverse()
        for dat in allDates:
            data += dat + "\t"
            data += str(finalData[dat][1]) + "\t"
            data += str(finalData[dat][2]) + "\t"
            data += str(finalData[dat][3]) + "\t"
            data += str(finalData[dat][4]) + "\t"
            data += str(finalData[dat][5]) + "\t"
            data += str(finalData[dat][6]) + "\t"
            data += str(finalData[dat][7]) + "\n"
        logData("Primer3Statistics", "View", "1", "---")
        return jsonify({"outfile": data}), 200
    return jsonify(errors=[{"title": "Error: No POST request!"}]), 400


@app.route('/api/v1/getbed/<uuidstr>')
def getbed(uuidstr):
    if is_valid_uuid(uuidstr):
        fname = "p3p_" + uuidstr + ".bed"
        if allowed_file(fname):
            sf = os.path.join(app.config['UPLOAD_FOLDER'], uuidstr[0:2])
            if os.path.exists(sf):
                if os.path.isfile(os.path.join(sf, fname)):
                    logData("GenomeBrowser", "LoadBED", "1", "---")
                    return send_file(os.path.join(sf, fname), mimetype="text/plain", download_name=uuidstr)
    # The genome browser fetches this address: answer with an error status,
    # otherwise it reads the text as a track
    return "Primer3Plus track not found. Tracks are kept for a few days only.\n", 404, {"Content-Type": "text/plain"}


@app.route('/api/v1/runprimer3', methods=['POST'])
def runp3():
    if request.method == 'POST':
        uuidstr = str(uuid.uuid4())

        # Get subfolder
        sf = os.path.join(app.config['UPLOAD_FOLDER'], uuidstr[0:2])
        # exist_ok: another request may create the folder at the same time.
        # logData() creates the log folder itself.
        os.makedirs(sf, exist_ok=True)

        # Experiment
        if 'P3_INPUT_FILE' in request.form.keys():
            indata = request.form['P3_INPUT_FILE']
            indata = indata.replace('\r\n', '\n')
            indata = indata.replace('\r', '\n')
            infile = os.path.join(sf, "p3p_" + uuidstr + "_input.txt")
            modin = removeForbiddenTags(indata)
            # Input the server does not accept: Primer3 does not run, the page
            # shows the message in its message area (P3P_ERROR, no P3P_UUID)
            modin, liberr = rewriteLibraries(modin)
            if liberr:
                return inputError(liberr)
            inputerr = checkP3Input(modin)
            if inputerr:
                return inputError(inputerr)
            # Primer3 reads blank lines after the last "=" as another record
            modin = modin.rstrip()
            if modin != "":
                modin += "\n"
            with open(infile, "w", encoding="utf-8") as infileHandle:
                infileHandle.write(modin)

            # Run Primer3 
            outfile = os.path.join(sf, "p3p_" + uuidstr + "_output.txt")
            p3efile = os.path.join(sf, "p3p_" + uuidstr + "_error.txt")
            logfile = os.path.join(sf, "p3p_" + uuidstr + ".log")
            errfile = os.path.join(sf, "p3p_" + uuidstr + ".err")
            p3p_err_str = ""
            with open(logfile, "w", encoding="utf-8") as log:
                with open(errfile, "w", encoding="utf-8") as err:
                    try:
                        p3_args = ['primer3_core', '--strict_tags', '--output=' + outfile, '--error=' + p3efile, infile]
                      #  print('\nCall: ' + " ".join(p3_args) + "\n")
                      #  print('\nInput: ' + infile + "\n")
                        stat = {'timeout':False}
                        proc = subprocess.Popen(p3_args, stdout=log, stderr=err, cwd=sf,
                                                preexec_fn=limitP3Memory)
                        timer = threading.Timer(KILLTIME, p3_watchdog, (proc, stat))
                        timer.start()
                        proc.wait()
                        timer.cancel()
                        if stat['timeout'] and not proc.returncode == 100:
                            p3p_err_str += "Error: Primer3 was terminated due to long runtime of more than " + str(KILLTIME)  + " seconds!"
                        if not stat['timeout']:
                            p3p_err_str += p3ExitMessage(proc.returncode, outfile, p3efile)
                    except OSError as e:
                        if e.errno == errno.ENOENT:
                            return jsonify(errors = [{"title": "primer3_core not found in PATH!"}]), 400
                        else:
                            return jsonify(errors = [{"title": "OSError " + str(e.errno)  + " running primer3_core!"}]), 400
                    except subprocess.SubprocessError:
                        # limitP3Memory() failed
                        app.logger.exception("Could not start primer3_core")
                        return jsonify(errors = [{"title": "primer3_core could not be started!"}]), 400
            if os.path.exists(errfile):
                with open(errfile, "r", encoding="utf-8", errors="replace") as err:
                    errInfo = " ".join(err.read().split())  # one line for P3P_ERROR
                    if (errInfo != ""):
                        if (p3p_err_str != ""):
                            p3p_err_str += ";"
                        p3p_err_str += "Runerror: " + errInfo
            # Users see only file names, not the folder on the server
            p3p_err_str = p3p_err_str.replace(sf + os.sep, "")
            if os.path.exists(outfile):
                # errors: Primer3 counts bytes and can cut a character in two
                with open(outfile, "r", encoding="utf-8", errors="replace") as out:
                    data = hideLibraryPaths(out.read())
                    data += "\n" + "P3P_UUID=" + uuidstr + "\n"
                    if not p3p_err_str == "":
                        data += "P3P_ERROR=" + p3p_err_str + "\n"
                        saveRunError(outfile, p3p_err_str)

                    # Create BED file for UCSC Genome Browser
                    bedtxt = createBedText(request.form, readBoulderIO(data))
                    if bedtxt != "":
                        bedfile = os.path.join(sf, "p3p_" + uuidstr + ".bed")
                        with open(bedfile, "w", encoding="utf-8") as bed:
                            bed.write(bedtxt)
                        data += "P3P_GB_FILE=" + uuidstr + "\n"
                        logData("GenomeBrowser", "WriteBED", "1", "---")
                    if LOGP3RUNS:
                        state = "Primer3_Pick_Fail"
                        prCount = 0
                        prCount += p3_count(data, "PRIMER_LEFT_NUM_RETURNED")
                        prCount += p3_count(data, "PRIMER_INTERNAL_NUM_RETURNED")
                        prCount += p3_count(data, "PRIMER_RIGHT_NUM_RETURNED")
                        if prCount > 0:
                            state = "Primer3_Pick_Success"
                        logData("Primer3Plus", state, str(prCount), uuidstr)
                    return jsonify({"outfile": data}), 200
            # No output file: Primer3 ended before it could create one
            logData("Primer3Plus", "Primer3_Pick_Fail", '0', uuidstr)
            # The page splits only P3P_ERROR at ";", not the title of an error
            p3p_err_str = p3p_err_str.replace(";Runerror: ", " Runerror: ")
            return jsonify(errors=[{"title": "Primer3 could not process the request. " + p3p_err_str}]), 400
        logData("Primer3Plus", "Primer3_Pick_Error", '0', uuidstr)
        return jsonify(errors=[{"title": "Error in handling POST request!"}]), 400
    return jsonify(errors=[{"title": "Error: No POST request!"}]), 400


@app.route('/api/v1/runprefold', methods=['POST'])
def runprefold():
    if request.method == 'POST':
        uuidstr = str(uuid.uuid4())

        # Get subfolder
        sf = os.path.join(app.config['UPLOAD_FOLDER'], uuidstr[0:2])
        # exist_ok: another request may create the folder at the same time.
        # logData() creates the log folder itself.
        os.makedirs(sf, exist_ok=True)

        # Experiment
        data = ""
        if 'P3_INPUT_FILE' in request.form.keys():
            indata = request.form['P3_INPUT_FILE']
            indata = indata.replace('\r\n', '\n')
            indata = indata.replace('\r', '\n')
            infile = os.path.join(sf, "prf_" + uuidstr + "_input.txt")
            with open(infile, "w", encoding="utf-8") as infileHandle:
                infileHandle.write(indata)

            # Run UNAFold
            outfile = os.path.join(sf, "p3p_" + uuidstr + "_upload.txt")
            seqfile = os.path.join(sf, "prf_" + uuidstr + "_seq.txt")
            logfile = os.path.join(sf, "prf_" + uuidstr + ".log")
            errfile = os.path.join(sf, "prf_" + uuidstr + ".err")
            p3p_err_str = ""
            dat_temp = 0.0
            dat_mv = 0.0
            dat_dv = 0.0
            dat_start = 0
            dat_seq_start = None  # SEQUENCE_FIRST_BASE_INDEX, None if not set
            dat_seq = ""
            dat_use_seq = ""
            dat_incl_start = 0
            dat_incl_len = 0
            dat_incl_found = False
            with open(logfile, "w", encoding="utf-8") as log:
                with open(errfile, "w", encoding="utf-8") as err:
                    with open(outfile, "w", encoding="utf-8") as out:
                        line_data = indata.split("\n")
                        for line in line_data:
                            curr = line.split("=")
                            if len(curr) != 2:
                                continue
                            # Numbers are checked below: None if no number
                            if curr[0] == "PRIMER_ANNEALING_TEMP":
                                dat_temp = readNumber(curr[1])
                                data += "PRIMER_ANNEALING_TEMP=" + curr[1].strip() + "\n"
                            if curr[0] == "PRIMER_SALT_DIVALENT":
                                dat_dv = readNumber(curr[1])
                                data += "PRIMER_SALT_DIVALENT=" + curr[1].strip() + "\n"
                            if curr[0] == "PRIMER_SALT_MONOVALENT":
                                dat_mv = readNumber(curr[1])
                                data += "PRIMER_SALT_MONOVALENT=" + curr[1].strip() + "\n"
                            if curr[0] == "PRIMER_FIRST_BASE_INDEX":
                                dat_start = readNumber(curr[1], wholeNumber=True)
                                if dat_start is None:
                                    return inputError("First Base Index must be a whole number.")
                                data += "PRIMER_FIRST_BASE_INDEX=" + str(dat_start) + "\n"
                            # An empty value means not set
                            if curr[0] == "SEQUENCE_FIRST_BASE_INDEX" and curr[1].strip() != "":
                                dat_seq_start = readNumber(curr[1], wholeNumber=True)
                                if dat_seq_start is None:
                                    return inputError("Sequence First Base Index must be a whole number.")
                                data += "SEQUENCE_FIRST_BASE_INDEX=" + str(dat_seq_start) + "\n"
                            if curr[0] == "SEQUENCE_ID":
                                data += "SEQUENCE_ID=" + curr[1] + "\n"
                            if curr[0] == "SEQUENCE_INCLUDED_REGION" and curr[1].strip() != "":
                                incl_spl = curr[1].split(",")
                                if len(incl_spl) != 2:
                                    return inputError(PREFOLD_REGION_ERROR)
                                dat_incl_start = readNumber(incl_spl[0], wholeNumber=True)
                                dat_incl_len = readNumber(incl_spl[1], wholeNumber=True)
                                if dat_incl_start is None or dat_incl_len is None:
                                    return inputError(PREFOLD_REGION_ERROR)
                                dat_incl_found = True
                            if curr[0] == "SEQUENCE_TEMPLATE":
                                dat_seq = cleanSequence(curr[1])
                                dat_use_seq = dat_seq
                                data += "SEQUENCE_TEMPLATE=" + dat_seq + "\n"

                        out.write(data)

                        # Positions count from SEQUENCE_FIRST_BASE_INDEX if it
                        # is set, otherwise from PRIMER_FIRST_BASE_INDEX
                        if dat_seq_start is not None:
                            dat_start = dat_seq_start

                        if dat_incl_found:
                            # Fold only the included region. One that does not
                            # fit is refused: the page shows the message.
                            dat_incl_start -= dat_start
                            if (dat_incl_start < 0 or dat_incl_len < 20 or
                                    dat_incl_start + dat_incl_len > len(dat_seq)):
                                return inputError(PREFOLD_REGION_ERROR)
                            dat_use_seq = dat_seq[dat_incl_start: (dat_incl_start + dat_incl_len)]

                        # Input the server does not accept: UNAFold does not
                        # run, the page shows the message. The range checks
                        # also refuse values that are no number (None, nan).
                        if len(dat_use_seq) > 2000:
                            return inputError("Sequence too long. Limit it with an Included Region to at most 2,000 bp.")

                        if len(dat_use_seq) < 20:
                            return inputError("Sequence too short (< 20 bp).")

                        if dat_mv is None or not (1.0 <= dat_mv <= 1000.0):
                            return inputError("Monovalent ions must be 1.0 - 1000.0.")

                        if dat_dv is None or not (0.0 <= dat_dv <= 1000.0):
                            return inputError("Divalent ions must be 0.0 - 1000.0.")

                        if dat_temp is None or not (1.0 <= dat_temp <= 99.0):
                            return inputError("Annealing Temp. must be 1.0 - 99.0.")

                        with open(seqfile, "w", encoding="utf-8") as seqout:
                            seqout.write(dat_use_seq)

                        # Only checked numbers go to the command line
                        dat_mv = str(dat_mv / 1000.0)
                        dat_dv = str(dat_dv / 1000.0)
                        dat_temp = str(dat_temp)

                        try:  # hybrid-ss-min seq.txt -n DNA -N 0.05 -M 0.0015 -t 60.0 -T 60.0 -o seq.txt
                            p3_args = ['hybrid-ss-min', seqfile, '-n', 'DNA', '-N', dat_mv, 
                                       '-M', dat_dv, '-t', dat_temp, '-T', dat_temp, '-o', seqfile]
                        #   print('\nCall: ' + " ".join(p3_args) + "\n")
                        #   print('\nInput: ' + seqfile + "\n")
                            stat = {'timeout':False}
                            proc = subprocess.Popen(p3_args, stdout=log, stderr=err)
                            timer = threading.Timer(KILLTIME, p3_watchdog, (proc, stat))
                            timer.start()
                            proc.wait()
                            timer.cancel()
                            if stat['timeout'] and not proc.returncode == 100:
                                p3p_err_str += "Error: UNAFold was terminated due to long runtime of more than " + str(KILLTIME)  + " seconds!"
                        except OSError as e:
                            if e.errno == errno.ENOENT:
                                return jsonify(errors = [{"title": "UNAFold (hybrid-ss-min) not found in PATH! Try server www.primer3plus.com"}]), 400
                            else:
                                return jsonify(errors = [{"title": "OSError " + str(e.errno)  + " running hybrid-ss-min!"}]), 400
            if os.path.exists(errfile):
                with open(errfile, "r", encoding="utf-8", errors="replace") as err:
                    errInfo = " ".join(err.read().split())  # one line for P3P_ERROR
                    if (errInfo != ""):
                        if (p3p_err_str != ""):
                            p3p_err_str += ";"
                        p3p_err_str += "Runerror: " + errInfo
            # Users see only file names, not the folder on the server
            p3p_err_str = p3p_err_str.replace(sf + os.sep, "")
            if os.path.exists(outfile):
                with open(outfile, "a", encoding="utf-8") as out:
                    outdata = ""
                    excl_reg = ""
                    in_reg = False
                    try:
                        with open(seqfile + ".ct", "r", encoding="utf-8", errors="replace") as res:
                            outdata = res.read()
                    except OSError as e:
                        title = "UNAFold could not process the request."
                        if p3p_err_str != "":
                            title += " " + p3p_err_str.replace(";Runerror: ", " Runerror: ")
                        logData("Primer3Prefold", "UNAFold_run", "error", uuidstr)
                        return jsonify(errors = [{"title": title}]), 400

                    state = "no_sec_struct"
                    line_data = outdata.split("\n")
                    deltG = line_data[0].split("\t")
                    if len(deltG) > 1:
                        data += "P3P_PREFOLD_DELTA_G=" + re.sub("dG = ", "", deltG[1]) + "\n"
                    data += "P3P_UUID=" + uuidstr + "\n"
                    excl_reg = ""
                    if dat_incl_start > 0:
                        excl_reg += str(dat_start) + "," + str(dat_incl_start) + " "
                    inc_start = 0
                    inc_end = 0
                    inc_last = 0
                    if len(line_data) > 20:
                        cells = line_data[1].split("\t")
                        for line in line_data:
                            cells = line.split("\t")
                            if len(cells) > 6:
                                if int(cells[4]) == 0 and in_reg == True:
                                    inc_end = int(cells[0]) - 1
                                    excl_reg += str(dat_incl_start + dat_start + inc_start)
                                    excl_reg += "," + str(inc_end - inc_start) + " "
                                    in_reg = False
                                if int(cells[4]) != 0 and in_reg == False:
                                    inc_start = int(cells[0]) - 1
                                    in_reg = True
                                if int(cells[4]) != 0:
                                    inc_last = int(cells[0]) - 1
                        if in_reg == True:
                            # inc_last is the last paired base itself
                            excl_reg += str(dat_incl_start + dat_start + inc_start)
                            excl_reg += "," + str(inc_last - inc_start + 1) + " "
                        state = "found_sec_struct"
                    else:
                        if (p3p_err_str != ""):
                            p3p_err_str += ";"
                        p3p_err_str += "UNAFold did not return data."
                    if not p3p_err_str == "":
                        data += "P3P_ERROR=" + p3p_err_str + "\n"
                    # The part behind the included region is excluded as well
                    if dat_incl_found and dat_incl_start + dat_incl_len < len(dat_seq):
                        excl_reg += str(dat_incl_start + dat_incl_len + dat_start) + ","
                        excl_reg += str(len(dat_seq) - (dat_incl_start + dat_incl_len)) + " "
                    data += "SEQUENCE_EXCLUDED_REGION=" + re.sub(" +$", "", excl_reg) + "\n"
                    out.write("SEQUENCE_EXCLUDED_REGION=" + re.sub(" +$", "", excl_reg) + "\n")
                    logData("Primer3Prefold", "UNAFold_run", state, uuidstr)
                    return jsonify({"outfile": data}), 200
    return jsonify(errors=[{"title": "Error: P3_INPUT_FILE missing!"}]), 400


@app.route('/api/v1/runamplicon3', methods=['POST'])
def runa3():
    if request.method == 'POST':
        uuidstr = str(uuid.uuid4())

        # Get subfolder
        sf = os.path.join(app.config['UPLOAD_FOLDER'], uuidstr[0:2])
        # exist_ok: another request may create the folder at the same time.
        # logData() creates the log folder itself.
        os.makedirs(sf, exist_ok=True)

        # Experiment
        data = ""
        if 'P3_INPUT_FILE' in request.form.keys():
            state = "Success"
            indata = request.form['P3_INPUT_FILE']
            indata = indata.replace('\r\n', '\n')
            indata = indata.replace('\r', '\n')
            infile = os.path.join(sf, "a3p_" + uuidstr + "_input.txt")
            with open(infile, "w", encoding="utf-8") as infileHandle:
                infileHandle.write(indata)

            # Run Amplicon3
            logfile = os.path.join(sf, "a3p_" + uuidstr + "_output.txt")
            errfile = os.path.join(sf, "a3p_" + uuidstr + ".err")
            p3p_err_str = ""
            dat_seq = ""
            dat_mv = 0.0
            dat_dv = 0.0
            dat_dntp = 0.0
            dat_dmso = 0.0
            dat_fact = 0.0
            dat_form = 0.0
            dat_tp = 1
            dat_sal = 1
            dat_mf = 1
            dat_temp = None  # SEQUENCE_MELTINGTEMP, None if not set
            with open(logfile, "w", encoding="utf-8") as log:
                with open(errfile, "w", encoding="utf-8") as err:
                    line_data = indata.split("\n")
                    for line in line_data:
                        curr = line.split("=")
                        if len(curr) != 2:
                            continue
                        # Numbers are checked below: None if no number
                        if curr[0] == "SEQUENCE_TEMPLATE":
                            dat_seq = cleanSequence(curr[1])
                        if curr[0] == "PRIMER_SALT_MONOVALENT":
                            dat_mv = readNumber(curr[1])
                        if curr[0] == "PRIMER_SALT_DIVALENT":
                            dat_dv = readNumber(curr[1])
                        if curr[0] == "PRIMER_DNTP_CONC":
                            dat_dntp = readNumber(curr[1])
                        if curr[0] == "PRIMER_DMSO_CONC":
                            dat_dmso = readNumber(curr[1])
                        if curr[0] == "PRIMER_DMSO_FACTOR":
                            dat_fact = readNumber(curr[1])
                        if curr[0] == "PRIMER_FORMAMIDE_CONC":
                            dat_form = readNumber(curr[1])
                        if curr[0] == "PRIMER_TM_FORMULA":
                            dat_tp = readNumber(curr[1], wholeNumber=True)
                        if curr[0] == "PRIMER_SALT_CORRECTIONS":
                            dat_sal = readNumber(curr[1], wholeNumber=True)
                        if curr[0] == "PRIMER_AMPLICON_FORMULA":
                            dat_mf = readNumber(curr[1], wholeNumber=True)
                        # An empty value means not set
                        if curr[0] == "SEQUENCE_MELTINGTEMP" and curr[1].strip() != "":
                            dat_temp = readNumber(curr[1])
                            if dat_temp is None:
                                return inputError("Measured melting Temp. must be 1.0 - 100.0.")

                    # Input the server does not accept: Amplicon3 does not
                    # run, the page shows the message. The range checks
                    # also refuse values that are no number (None, nan).
                    # The minimum of amplicon3_core (AMP_MIN_LENGTH). It counts
                    # only A, C, G and T and reports itself if N leave too few
                    if len(dat_seq) < 20:
                        return inputError("Sequence too short (< 20 bp).")

                    # The sequence goes to amplicon3_core as one argument,
                    # and Linux refuses arguments over 128 KiB
                    if len(dat_seq) > MAX_TEMPLATE_LENGTH:
                        return inputError("Sequence too long (" + "{:,}".format(len(dat_seq)) + " bp > " +
                                          "{:,}".format(MAX_TEMPLATE_LENGTH) + " bp).")

                    if dat_mv is None or not (1.0 <= dat_mv <= 1000.0):
                        return inputError("Monovalent ions conc. must be 1.0 - 1000.0.")

                    if dat_dv is None or not (0.0 <= dat_dv <= 1000.0):
                        return inputError("Divalent ions conc. must be 0.0 - 1000.0.")

                    if dat_dntp is None or not (0.0 <= dat_dntp <= 1000.0):
                        return inputError("DNTPs conc. must be 0.0 - 1000.0.")

                    if dat_dmso is None or not (0.0 <= dat_dmso <= 100.0):
                        return inputError("DMSO conc. must be 0.0 - 100.0.")

                    if dat_fact is None or not (0.0 <= dat_fact <= 10.0):
                        return inputError("DMSO factor must be 0.0 - 10.0.")

                    # Pure formamide is about 25.1 mol/l, the limit of
                    # amplicon3_core and primer3_core
                    if dat_form is None or not (0.0 <= dat_form <= 25.1):
                        return inputError("Formamide conc. must be 0.0 - 25.1.")

                    # amplicon3_core refuses the Breslauer parameters (0)
                    # and the Owczarzy salt correction (2)
                    if dat_tp is None or dat_tp != 1:
                        return inputError("Table of thermodyn. parameters must be 1 (SantaLucia 1998).")

                    if dat_sal is None or not (0 <= dat_sal <= 1):
                        return inputError("Salt correction formula must be 0 or 1.")

                    if dat_mf is None or not (0 <= dat_mf <= 1):
                        return inputError("Tm calculation algorithm must be 0 or 1.")

                    if dat_temp is not None and not (1.0 <= dat_temp <= 100.0):
                        return inputError("Measured melting Temp. must be 1.0 - 100.0.")

                    # Only checked numbers go to the command line
                    dat_out = '2'
                    if dat_mf == 0:
                        dat_out = '1'
                    dat_mv = str(dat_mv)
                    dat_dv = str(dat_dv)
                    dat_dntp = str(dat_dntp)
                    dat_dmso = str(dat_dmso)
                    dat_fact = str(dat_fact)
                    dat_form = str(dat_form)
                    dat_tp = str(dat_tp)
                    dat_sal = str(dat_sal)
                    dat_mf = str(dat_mf)
                    if dat_temp is not None:
                        dat_temp = str(dat_temp)

                    try:  # -mv 50 -dv 1.2 -n 0.0 -dmso 0.0 -formamid 0.0 -o 2
                        if dat_temp is None:
                            p3_args = ['amplicon3_core', 
                                        '-mv', dat_mv, 
                                        '-dv', dat_dv, 
                                        '-n', dat_dntp, 
                                        '-dmso', dat_dmso, 
                                        '-dmso_fact', dat_fact, 
                                        '-formamid', dat_form, 
                                        '-tp', dat_tp, 
                                        '-sc', dat_sal, 
                                        '-mf', dat_mf, 
                                        '-o', dat_out,
                                        dat_seq]
                        else:
                            p3_args = ['amplicon3_core', 
                                        '-fs', dat_temp, 
                                        '-tp', dat_tp, 
                                        '-sc', dat_sal, 
                                        '-mf', dat_mf, 
                                        '-o', dat_out,
                                        dat_seq]
                        # print('\nCall: ' + " ".join(p3_args) + "\n")
                        # print('\nInput: ' + logfile + "\n")
                        stat = {'timeout':False}
                        proc = subprocess.Popen(p3_args, stdout=log, stderr=err)
                        timer = threading.Timer(KILLTIME, p3_watchdog, (proc, stat))
                        timer.start()
                        proc.wait()
                        timer.cancel()
                        if stat['timeout'] and not proc.returncode == 100:
                            state = "Error"
                            p3p_err_str += "Error: Amplicon3 was terminated due to long runtime of more than " + str(KILLTIME)  + " seconds!"
                    except OSError as e:
                        if e.errno == errno.ENOENT:
                            return jsonify(errors = [{"title": "Amplicon3 Binary not found!"}]), 400
                        else:
                            return jsonify(errors = [{"title": "OSError " + str(e.errno)  + " running binary amplicon3_core!"}]), 400
            if not stat['timeout']:
                a3err = a3ExitMessage(proc.returncode, errfile)
                if a3err != "":
                    p3p_err_str += a3err
                    state = "Error"
            if os.path.exists(logfile):
                with open(logfile, "r", encoding="utf-8", errors="replace") as out:
                    data = out.read()
                    data += "\n" + "P3P_UUID=" + uuidstr + "\n"
                    if not p3p_err_str == "":
                        data += "AMPLICON_ERROR=" + p3p_err_str + "\n"
                    logData("Amplicon3Plus", state, "---", uuidstr)
                    return jsonify({"outfile": data}), 200
    return jsonify(errors=[{"title": "Error: P3_INPUT_FILE missing!"}]), 400


@app.route('/api/v1/upload', methods=['GET','POST'])
def uploadData():
#    print(".......up............." + request.method)
    if (request.method == 'GET') or (request.method == 'POST'):
        uuidstr = str(uuid.uuid4())

        # Get subfolder
        sf = os.path.join(app.config['UPLOAD_FOLDER'], uuidstr[0:2])
        # exist_ok: another request may create the folder at the same time
        os.makedirs(sf, exist_ok=True)

        # Write Data to File
        upfile = os.path.join(sf, "p3p_" + uuidstr + "_upload.txt")
        if request.method == 'POST':
            received = request.form
        else:
            received = request.args
        with open(upfile, "w", encoding="utf-8") as dat:
            for key in received.keys():
                val = received.get(key)
                # Keep only names that can be tags: the page reports any line
                # it cannot load with its full text
                if not re.fullmatch(r"[A-Za-z0-9_]+", key):
                    continue
                # The page opens this address with its "Return to UCSC Genome
                # Browser" button: keep it only for a known genome browser
                if key == 'P3P_GB_RETURN_PATH' and not allowedReturnPath(val):
                    continue
                dat.write(cleanBoulderText(key) + "=" + cleanBoulderText(val) + "\n")
        # print (upfile)
        logData("Primer3Plus", "Post_Get_Data", '0', uuidstr)
        return redirect(app.config['BASEURL'] + "?UUID=" + uuidstr, code=302)
    return redirect(app.config['BASEURL'], code=302)


@app.route('/api/v1/loadServerData', methods=['POST'])
def loadServerData():
    if request.method == 'POST':
        if 'P3P_UUID' in request.form.keys():
            uuid = secure_filename(request.form['P3P_UUID'])
            if is_valid_uuid(uuid):
                sf = os.path.join(app.config['UPLOAD_FOLDER'], uuid[0:2])
                upfile = os.path.join(sf, "p3p_" + uuid + "_upload.txt")
                infile = os.path.join(sf, "p3p_" + uuid + "_input.txt")
                outfile = os.path.join(sf, "p3p_" + uuid + "_output.txt")
                # An expired or mistyped link: none of the files exist
                if not (os.path.isfile(upfile) or os.path.isfile(infile) or os.path.isfile(outfile)):
                    return jsonify(errors=[{"title": "No data found for this UUID (links are valid for 3 days)."}]), 400
                upData = "";
                if os.path.isfile(upfile):          
                    with open(upfile, "r", encoding="utf-8") as upfh:
                        upData = upfh.read()
                inData = "";
                if os.path.isfile(infile):
                    with open(infile, "r", encoding="utf-8") as infh:
                        inData = hideLibraryPaths(infh.read())
                outData = "";
                if os.path.isfile(outfile):          
                    with open(outfile, "r", encoding="utf-8", errors="replace") as outfh:
                        outData = hideLibraryPaths(outfh.read())
                        outData += "\n" + "P3P_UUID=" + uuid + "\n"
                logData("Primer3Plus", "Load_Server_Data", "p3p_" + uuid + "_input.txt", uuid)
                return jsonify({"upfile": upData, "infile": inData, "outfile": outData}), 200
    return jsonify(errors=[{"title": "The link holds no valid UUID."}]), 400


@app.route('/api/v1/primer3version', methods=['POST'])
def p3version():
    try:
        process = Popen(["primer3_core", "-about"], stdout=PIPE)
        (output, err) = process.communicate()
        exit_code = process.wait()
    except OSError as e:
        if e.errno == errno.ENOENT:
            return jsonify(errors=[{"title": "primer3_core not found in PATH!"}]), 400
        else:
            return jsonify(errors=[{"title": "OSError " + str(e.errno)  + " running primer3_core!"}]), 400
    if exit_code != 0:
        return jsonify(errors=[{"title": "Error in running primer3_core -about!"}]), 400
    return output, 200


@app.route('/api/v1/settingsFile', methods=['POST'])
def loadsettingsfile():
    if request.method == 'POST':
        if 'P3P_SERVER_SETTINGS_FILE' in request.form.keys():
            filename = secure_filename(request.form['P3P_SERVER_SETTINGS_FILE'])
            if not os.path.isfile(os.path.join(P3PWS, "settings_files", filename)):
                return jsonify(errors = [{"title": "Could not find file on server!"}]), 400
            logData("Primer3Plus", "Load_Settings_File", filename, "---")
            return send_from_directory(os.path.join(P3PWS, "settings_files"),filename), 200
    return jsonify(errors = [{"title": "Could not find file on server!"}]), 400


@app.route('/api/v1/defaultsettings', methods=['POST'])
def defaultsettings():
    logData("Primer3Plus", "Load_Default_Settings", '---', "---")
    return send_from_directory(os.path.join(P3PWS, "settings_files"),"default_settings.json"), 200


@app.route('/api/v1/health', methods=['GET'])
def health():
    return jsonify(status="OK")


if __name__ == '__main__':
    # Development server only: production runs with gunicorn (gunicorn.conf.py).
    # By default it listens on this computer only, with the Flask debugger and
    # auto-reload. P3P_HOST=0.0.0.0 makes it reachable from the network: then
    # the debugger stays off unless P3P_DEBUG=1 asks for it. P3P_DEBUG=0 turns
    # it off locally as well.
    devHost = os.environ.get('P3P_HOST', '127.0.0.1')
    devDebug = os.environ.get('P3P_DEBUG', '')
    if devDebug == '':
        devDebug = devHost in ('127.0.0.1', 'localhost', '::1')
    else:
        devDebug = (devDebug == '1')
    app.run(host=devHost, port=3300, debug=devDebug, threaded=True)
