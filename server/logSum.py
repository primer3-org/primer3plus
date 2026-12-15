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
import sys
import datetime
import tempfile

P3PWS = os.path.dirname(os.path.abspath(__file__))
P3LOG = os.path.join(P3PWS, "..", "log")

# direct: the log folder. The server passes its LOG_FOLDER, the command line
# uses the repository's log/ folder.
def sumLogs(direct, fileKey, monthShift, writeFile):
    if monthShift > 12 or monthShift < 0:
        return
    runTime = datetime.datetime.now(datetime.timezone.utc)
    year = int(runTime.strftime("%Y"))
    month = int(runTime.strftime("%m"))
    month -= monthShift
    timeStamp = ""
    saveStamp = ""
    if month < 1:
        month += 12
        year -= 1
    if month < 10:
        timeStamp = str(year) + "_0" + str(month)
        saveStamp = str(year) + "-0" + str(month)
    else:
        timeStamp = str(year) + "_" + str(month)
        saveStamp = str(year) + "-" + str(month)
    logFile = os.path.join(direct, fileKey + timeStamp + ".log")
    rawdata = ""
    try: 
        with open(logFile, "r", encoding="utf-8") as res:
            rawdata = res.read()
    except OSError as e:
        return

    firstKey = {}
    secondKey = {}
    finalData = {}
        
    tableData = rawdata.split("\n")
    for row in tableData:
        cells = row.split("\t")
        if len(cells) > 5:
            curKey = cells[1] + "_" + cells[2]
            if curKey in finalData:
                finalData[curKey] += 1
            else:
                finalData[curKey] = 1
                firstKey[curKey] = cells[1]
                secondKey[curKey] = cells[2]

    # Write a temporary file and rename it: whoever reads the .sum file at the
    # same time sees the old or the new one, never half a file
    sumFile = os.path.join(direct, fileKey + timeStamp + ".sum")
    tmpHandle, tmpFile = tempfile.mkstemp(dir=direct, prefix=".sum_")
    with os.fdopen(tmpHandle, "w", encoding="utf-8") as sum:
        for curKey in finalData.keys():
            sum.write(saveStamp + "\t" + firstKey[curKey] + "\t" + secondKey[curKey] + "\t" + str(finalData[curKey]) + "\n")
    os.chmod(tmpFile, 0o644)
    os.replace(tmpFile, sumFile)


if __name__ == '__main__':
    mShift = 0
    if  len(sys.argv) == 2:
        mShift = int(sys.argv[1])
    sumLogs(P3LOG, "p3_runs_", mShift, True)
