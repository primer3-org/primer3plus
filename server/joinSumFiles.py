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

P3PWS = os.path.dirname(os.path.abspath(__file__))
P3LOG = os.path.join(P3PWS, "..", "log")

if __name__ == '__main__':
    rawData = ""
    finalData = {}

    logFiles = [f for f in os.listdir(P3LOG) if os.path.isfile(os.path.join(P3LOG, f))]
    for fil in logFiles:
        if not fil.startswith("p3_runs_"):
            continue
        if not fil.endswith(".sum"):
            continue
        with open(os.path.join(P3LOG, fil), "r", encoding="utf-8") as res:
            rawData += res.read()
        rawData += "\n"

    tableData = rawData.split("\n")
    for row in tableData:
        cells = row.split("\t")
        if len(cells) > 3:
            if cells[0] not in finalData:
                finalData[cells[0]] = {}
            if cells[1] not in finalData[cells[0]]:
                finalData[cells[0]][cells[1]] = {}
            if cells[2] not in finalData[cells[0]][cells[1]]:
                finalData[cells[0]][cells[1]][cells[2]] = 0

            print("add " +cells[0] )
            finalData[cells[0]][cells[1]][cells[2]] += int(cells[3])

    sumFile = os.path.join(P3LOG, "joinSum.out")
    with open(sumFile, "w", encoding="utf-8") as sum:
        for primKey in sorted(finalData.keys()):
            for secKey in sorted(finalData[primKey].keys()):
                for tertKey in sorted(finalData[primKey][secKey].keys()):
                    sum.write(primKey + "\t" + secKey + "\t" + tertKey + "\t" + str(finalData[primKey][secKey][tertKey]) + "\n")



