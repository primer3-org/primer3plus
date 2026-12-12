//  Copyright (C) 2006 - 2018 by Andreas Untergasser and Harm Nijveen
//  All rights reserved.
//
//  This file is part of Primer3Plus. Primer3Plus is a web interface to Primer3.
//
//  The Primer3Plus is free software: you can redistribute it and/or modify
//  it under the terms of the GNU General Public License as published by
//  the Free Software Foundation; either version 3 of the License, or
//  (at your option) any later version.
//
//  Primer3Plus is distributed in the hope that it will be useful,
//  but WITHOUT ANY WARRANTY; without even the implied warranty of
//  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
//  GNU General Public License for more details.
//
//  You should have received a copy of the GNU General Public License
//  along with this Primer3Plus. If not, see <https://www.gnu.org/licenses/>.

// Parcel fills these in from .env.development or .env.production, as in
// primer3plus.js
const API_URL = process.env.API_URL;
const HELP_LINK_URL = process.env.HELP_LINK_URL;

// "Check Primer at Primer3Plus" goes to the server of this installation
const uploadTargetP3P = API_URL + "/upload";
const uploadTargetNcbi = "https://blast.ncbi.nlm.nih.gov/Blast.cgi";

// JSZip comes from npm (package.json); Parcel bundles it
import JSZip from "jszip";

var p3p_errors = [];
var p3p_warnings = [];
var p3p_messages = [];

var primerData;

var showPrimer = 0;

var prevSelectedTab = "";

var sett = {
  "P3P_RDML_VERSION": "1.1",
  "P3P_PRIMER_NAME_ACRONYM_INTERNAL": "IN",
  "P3P_PRIMER_NAME_ACRONYM_LEFT": "F",
  "P3P_PRIMER_NAME_ACRONYM_RIGHT": "R",
  "P3P_PRIMER_NAME_ACRONYM_SPACER": "_"
};

var debugMode = 0;

document.addEventListener("DOMContentLoaded", function() {
  init_message_buttons();
  initTabFunctionality();
  initSettings();
  linkHelpTags();
  initLoadFile();	
  initPageButtons();
  initPairFields();
  initSettingFields();
  primerData = readStoredPrimers();
  updateList();
  initStorageListener();
});

// Another window changed the primer list: the main page sent primers, or a
// second manager window changed it. Show the stored list, so that the next
// change here does not overwrite it with the old one.
function initStorageListener() {
  window.addEventListener("storage", function(event) {
    // key is null when another window cleared the whole localStorage
    if ((event.key === "P3M_ALL_DATA") || (event.key === null)) {
      primerData = readStoredPrimers();
      if (showPrimer >= primerData.length) {
        showPrimer = 0;
      }
      updateList();
    }
    // A setting changed or was deleted ("Delete All Data") in another window
    if (event.key === null) {
      initSettings();
    } else if (sett.hasOwnProperty(event.key)) {
      getSettings(event.key);
    }
  });
}

function initPageButtons() {
  addClickListener('P3M_ACTION_SAVE_JSON', saveFileJson);
  addClickListener('P3M_ACTION_SAVE_RDML', saveFileRdml);
  addClickListener('P3M_ACTION_EXPORT_FASTA', saveFileFasta);
  addClickListener('P3M_ACTION_MOVE_UP', movePairUp);
  addClickListener('P3M_ACTION_MOVE_DOWN', movePairDown);
  addClickListener('P3M_ACTION_CHECK_PRIMERS', checkPrimersP3P);
  addClickListener('P3M_ACTION_BLAST_PRIMERS', blastPrimersNcbi);
  addClickListener('P3M_ACTION_DELETE_PAIR', deletePair);
  addClickListener('P3M_SELECT', changeOrderSelection);
  addClickListener('P3M_ACTION_RESET_SETTINGS', resetSettings);
  addClickListener('P3M_ACTION_DELETE_ALL', deleteAllPrimers);
  addClickListener('P3M_ACTION_DELETE_ALL_DATA', deleteAllData);
}

function addClickListener(elemId, func) {
  var elem = document.getElementById(elemId);
  if (elem !== null) {
    elem.addEventListener('click', function () {
      func();
    });
  }
}

// The fields below the list edit one field of the shown primer pair
function initPairFields() {
  addPairFieldListener('P3M_NAME', 'id');
  addPairFieldListener('P3M_DESCRIPTION', 'description');
  addPairFieldListener('P3M_LEFT_SEQUENCE', 'forwardPrimer');
  addPairFieldListener('P3M_INTERNAL_SEQUENCE', 'probe1');
  addPairFieldListener('P3M_RIGHT_SEQUENCE', 'reversePrimer');
  addPairFieldListener('P3M_AMPLICON', 'amplicon');
}

function addPairFieldListener(elemId, field) {
  var elem = document.getElementById(elemId);
  if (elem !== null) {
    elem.addEventListener('change', function () {
      changeSelectedPair(elemId, field);
    });
  }
}

function initSettingFields() {
  addSettingListener('P3P_RDML_VERSION');
  addSettingListener('P3P_PRIMER_NAME_ACRONYM_LEFT');
  addSettingListener('P3P_PRIMER_NAME_ACRONYM_INTERNAL');
  addSettingListener('P3P_PRIMER_NAME_ACRONYM_RIGHT');
  addSettingListener('P3P_PRIMER_NAME_ACRONYM_SPACER');
}

function addSettingListener(elemId) {
  var elem = document.getElementById(elemId);
  if (elem !== null) {
    elem.addEventListener('change', function () {
      changeSettings(elem);
    });
  }
}

function saveToLocalStorage() {
  localStorage.setItem("P3M_ALL_DATA", JSON.stringify(primerData));
}

// localStorage belongs to the whole host, which may serve other tools as
// well: remove only the keys of Primer3Plus, never clear() all of it.
// "Delete All Primers" removes the primer list and keeps the settings.
function deleteAllPrimers() {
  localStorage.removeItem("P3M_ALL_DATA");
  primerData = [];
  showPrimer = 0;
  updateList();
  browseTabFunctionality('P3P_TAB_MAIN');
}

// "Delete All Data" also removes the settings of the manager (the keys of
// sett, the fields show the defaults again) and the flag P3M_NEW_DATA of the
// main page
function deleteAllData() {
  localStorage.removeItem("P3M_NEW_DATA");
  for (var tag in sett) {
    if (sett.hasOwnProperty(tag)) {
      localStorage.removeItem(tag);
      setHtmlTagValue(tag, sett[tag]);
    }
  }
  deleteAllPrimers();
}

function movePairUp() {
  if (showPrimer > 0) {
    var ele = primerData[showPrimer - 1];
    primerData[showPrimer - 1] = primerData[showPrimer];
    primerData[showPrimer] = ele;
    showPrimer--;
    updateList();
    saveToLocalStorage();
  }
}

function movePairDown() {
  if (showPrimer < primerData.length - 1) {
    var ele = primerData[showPrimer + 1];
    primerData[showPrimer + 1] = primerData[showPrimer];
    primerData[showPrimer] = ele;
    showPrimer++;
    updateList();
    saveToLocalStorage();
  }
}

function deletePair() {
  if (primerData.length > 0) {
    primerData.splice(showPrimer, 1);
    if(showPrimer > 0) {
      showPrimer--;
    }
    updateList();
    saveToLocalStorage();
  }
}

function init_message_buttons() {
  var err = document.getElementById('P3P_ACTION_RESET_ERROR');
  if (err !== null) {
    err.addEventListener('click', function(){
      del_message("err");
      refresh_message("err");
    });
  }
  var warn = document.getElementById('P3P_ACTION_RESET_WARNING');
  if (warn !== null) {
    warn.addEventListener('click', function(){
      del_message("warn");
      refresh_message("warn");
    });
  }
  var mess = document.getElementById('P3P_ACTION_RESET_MESSAGE');
  if (mess !== null) {
    mess.addEventListener('click', function(){
      del_message("mess");
      refresh_message("mess");
    });
  }
}
function del_all_messages() {
  del_message("err");
  del_message("warn");
  del_message("mess");
}
function del_message(level) {
  if (level == "err") {
    p3p_errors = [];
  }
  if (level == "warn") {
    p3p_warnings = [];
  }
  if (level == "mess") {
    p3p_messages = [];
  }
  refresh_message(level);
}
// Text for HTML that is built as a string and written with innerHTML: the
// characters that HTML reads as markup become entities
function escapeHtml(text) {
  var ret = String(text);
  ret = ret.replace(/&/g, "&amp;");
  ret = ret.replace(/</g, "&lt;");
  ret = ret.replace(/>/g, "&gt;");
  ret = ret.replace(/"/g, "&quot;");
  ret = ret.replace(/'/g, "&#39;");
  return ret;
}

function add_message(level,message) {
  var arr = null;
  if (level == "err") {
    arr = p3p_errors;
  }
  if (level == "warn") {
    arr = p3p_warnings;
  }
  if (level == "mess") {
    arr = p3p_messages;
  }
  if (arr == null) {
    return;
  }
  arr.push(message);
  refresh_message(level);
}
function refresh_message(level) {
  var el = null;
  var box = null;
  var arr = null;
  if (level == "err") {
    el = document.getElementById('P3P_TOP_MESSAGE_ERROR');
    box = document.getElementById('P3P_TOP_MESSAGE_ERROR_BOX');
    arr = p3p_errors;
  }
  if (level == "warn") {
    el = document.getElementById('P3P_TOP_MESSAGE_WARNING');
    box = document.getElementById('P3P_TOP_MESSAGE_WARNING_BOX');
    arr = p3p_warnings;  
  }
  if (level == "mess") {
    el = document.getElementById('P3P_TOP_MESSAGE_MESSAGE');
    box = document.getElementById('P3P_TOP_MESSAGE_MESSAGE_BOX');
    arr = p3p_messages;	  
  }
  if ((arr === null) || (box == null) || (el == null)) {
    return;
  }
  if (arr.length == 0) {
    box.innerHTML = "\n";
    el.style.display="none";
  } else {
    var txt = "";
    for (var i = 0; i < arr.length; i++) {
      txt += escapeHtml(arr[i]) + "<br />";
    }
    box.innerHTML = txt;
    el.style.display="inline";
  }
}

// Functions for tab functionality
function initTabFunctionality() {
  var btMain = document.getElementById('P3P_SEL_TAB_MAIN');
  if (btMain === null) {
    return;
  }
  var btOrder = document.getElementById('P3P_SEL_TAB_ORDER');
  if (btOrder === null) {
    return;
  }
  var btSet = document.getElementById('P3P_SEL_TAB_SETTINGS');
  if (btSet === null) {
    return;
  }
  var tabMain = document.getElementById('P3P_TAB_MAIN');
  if (tabMain === null) {
    return;
  }
  var tabOrder = document.getElementById('P3P_TAB_ORDER');
  if (tabOrder === null) {
    return;
  }
  var tabGeneralSet = document.getElementById('P3P_TAB_SETTINGS');
  if (tabGeneralSet === null) {
    return;
  }
  btMain.addEventListener('click', function(){browseTabFunctionality('P3P_TAB_MAIN');});
  btOrder.addEventListener('click', function(){browseTabFunctionality('P3P_TAB_ORDER');});
  btSet.addEventListener('click', function(){browseTabFunctionality('P3P_TAB_SETTINGS');});
  browseTabFunctionality('P3P_TAB_MAIN');
}
function browseTabFunctionality(tab) {
  browseTabSelect(tab,'P3P_SEL_TAB_MAIN','P3P_TAB_MAIN');
  browseTabSelect(tab,'P3P_SEL_TAB_ORDER','P3P_TAB_ORDER');
  browseTabSelect(tab,'P3P_SEL_TAB_SETTINGS','P3P_TAB_SETTINGS');
}
function browseTabSelect(sel,btn,tab) {
  var button = document.getElementById(btn);
  var tabField = document.getElementById(tab);
  if (sel == tab) {
    button.style.background="rgb(255, 255, 230)";
    button.style.position="relative";
    button.style.top="2px";
    button.style.zIndex="1";
    tabField.style.display="inline";
  } else {
    button.style.background="white";
    button.style.position="static";
    button.style.top="0";
    button.style.zIndex="0";
    tabField.style.display="none";
  }
}

function initSettings() {
  getSettings("P3P_RDML_VERSION");
  getSettings("P3P_PRIMER_NAME_ACRONYM_INTERNAL");
  getSettings("P3P_PRIMER_NAME_ACRONYM_LEFT");
  getSettings("P3P_PRIMER_NAME_ACRONYM_RIGHT");
  getSettings("P3P_PRIMER_NAME_ACRONYM_SPACER");
}

function resetSettings(elem) {
  setSettings("P3P_RDML_VERSION", sett["P3P_RDML_VERSION"]);
  setSettings("P3P_PRIMER_NAME_ACRONYM_INTERNAL", sett["P3P_PRIMER_NAME_ACRONYM_INTERNAL"]);
  setSettings("P3P_PRIMER_NAME_ACRONYM_LEFT", sett["P3P_PRIMER_NAME_ACRONYM_LEFT"]);
  setSettings("P3P_PRIMER_NAME_ACRONYM_RIGHT", sett["P3P_PRIMER_NAME_ACRONYM_RIGHT"]);
  setSettings("P3P_PRIMER_NAME_ACRONYM_SPACER", sett["P3P_PRIMER_NAME_ACRONYM_SPACER"]);
}

// A stored value counts even if it is empty: an empty spacer joins the parts
// of a primer name without anything in between. A value the field cannot
// show (a select without that option) gives the default.
function getSettings(tag) {
  var stored = localStorage.getItem(tag);
  if (stored !== null) {
    if (setHtmlTagValue(tag, stored)) {
      return;
    }
  }
  setHtmlTagValue(tag, sett[tag]);
}

function setSettings(tag, value) {
  setHtmlTagValue(tag, value);
  localStorage.setItem(tag, value);
}

function changeSettings(elem) {
  localStorage.setItem(elem.id, getHtmlTagValue(elem.id))
}

function checkPrimersP3P() {
  var form = document.createElement("form");
  form.setAttribute("method", "post");
  form.setAttribute("action", uploadTargetP3P);
  form.setAttribute("target", "_blank");
  var params = {};
  params['SEQUENCE_ID'] = getHtmlTagValue('P3M_NAME');
  params['SEQUENCE_PRIMER'] = getHtmlTagValue('P3M_LEFT_SEQUENCE');
  params['SEQUENCE_INTERNAL_OLIGO'] = getHtmlTagValue('P3M_INTERNAL_SEQUENCE');
  params['SEQUENCE_PRIMER_REVCOMP'] = getHtmlTagValue('P3M_RIGHT_SEQUENCE');
  params['SEQUENCE_TEMPLATE'] = getHtmlTagValue('P3M_AMPLICON_CALC');
  params['PRIMER_TASK'] = 'check_primers';
  for(var key in params) {
    if(params.hasOwnProperty(key)) {
      var hiddenField = document.createElement("input");
      hiddenField.setAttribute("type", "hidden");
      hiddenField.setAttribute("name", key);
      hiddenField.setAttribute("value", params[key]);
      form.appendChild(hiddenField);
    }
  }
  document.body.appendChild(form);
  form.submit();
}

function blastPrimersNcbi() {
  var name = getHtmlTagValue("P3M_NAME");
  var acSpace = getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_SPACER");
  // One FASTA record per primer: name line with ">", then the sequence
  var fasta = "";
  var fwSeq = getHtmlTagValue("P3M_LEFT_SEQUENCE");
  if (fwSeq.length > 2) {
    fasta += ">" + name.replace(/\s/g, acSpace) + acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_LEFT");
    fasta += "\n" + fwSeq + "\n";
  }
  var rvSeq = getHtmlTagValue("P3M_RIGHT_SEQUENCE");
  if (rvSeq.length > 2) {
    fasta += ">" + name.replace(/\s/g, acSpace) + acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_RIGHT");
    fasta += "\n" + rvSeq + "\n";
  }
  var form = document.createElement("form");
  form.setAttribute("method", "post");
  form.setAttribute("action", uploadTargetNcbi);
  form.setAttribute("target", "_blank");
  var params = {};
  params['ALIGNMENTS'] = '50';
  params['ALIGNMENT_VIEW'] = 'Pairwise';
  params['AUTO_FORMAT'] = 'Semiauto';
  params['CLIENT'] = 'web';
  params['DATABASE'] = 'nr';
  params['DESCRIPTIONS'] = '100';
  params['ENTREZ_QUERY'] = 'All+organisms';
  params['EXPECT'] = '1000';
  params['FORMAT_BLOCK_ON_RESPAGE'] = 'None';
  params['FORMAT_ENTREZ_QUERY'] = 'All+organisms';
  params['FORMAT_OBJECT'] = 'Alignment';
  params['FORMAT_TYPE'] = 'HTML';
  params['FULL_DBNAME'] = 'nr';
  params['GET_SEQUENCE'] = 'on';
  params['HITLIST_SIZE'] = '100';
  params['JOB_TITLE'] = name;
  params['LAYOUT'] = 'TwoWindows';
  params['MASK_CHAR'] = '2';
  params['MASK_COLOR'] = '1';
//  params['MYNCBI_USER'] = '4308031382';
  params['NEW_VIEW'] = 'on';
  params['NUM_OVERVIEW'] = '100';
  params['PAGE'] = 'Nucleotides';
  params['PROGRAM'] = 'blastn';
  params['QUERY'] = fasta;
  params['QUERY_LENGTH'] = '';
  params['REPEATS'] = 'repeat_9606';
//  params['RID'] = '1167160749-11191-152202340454.BLASTQ1';
  params['RTOE'] = '9';
  params['SEARCH_NAME'] = 'short_bn';
  params['SERVICE'] = 'plain';
  params['SET_DEFAULTS.x'] = '48';
  params['SET_DEFAULTS.y'] = '8';
  params['SHOW_LINKOUT'] = 'on';
  params['SHOW_OVERVIEW'] = 'on';
  params['USER_TYPE'] = '2';
  params['WORD_SIZE'] = '7';
  params['dbtype'] = 'hc';
  for(var key in params) {
    if(params.hasOwnProperty(key)) {
      var hiddenField = document.createElement("input");
      hiddenField.setAttribute("type", "hidden");
      hiddenField.setAttribute("name", key);
      hiddenField.setAttribute("value", params[key]);
      form.appendChild(hiddenField);
    }
  }
  document.body.appendChild(form);
  form.submit();
}




function updateList() {
  var retHTML  = '<table id="P3M_LIST_TABLE" style="border: 0; width: 100%; empty-cells: show; table-layout: fixed;">\n';
  retHTML += '  <colgroup>\n';
  retHTML += '    <col width="3%">\n';
  retHTML += '    <col width="22%">\n';
  retHTML += '    <col width="35%">\n';
  retHTML += '    <col width="20%">\n';
  retHTML += '    <col width="20%">\n';
  retHTML += '  </colgroup>\n';
  retHTML += '  <tr>\n';
  retHTML += '    <td><strong>Sel</strong></td>\n';
  retHTML += '    <td><strong>Name</strong></td>\n';
  retHTML += '    <td><strong>Description</strong></td>\n';
  retHTML += '    <td><strong>Forward Primer</strong></td>\n';
  retHTML += '    <td><strong>Reverse Primer</strong></td>\n';
  retHTML += '  </tr>\n';

  for (var i = 0 ; i < primerData.length ; i++) {
    retHTML += '  <tr>\n';
    retHTML += '    <td><input data-p3m-select="' + i + '" ';
    if (primerData[i].hasOwnProperty('selected') &&
        (primerData[i]['selected'] == "1")) {
      retHTML += "checked=\"checked\" ";
    }
    retHTML += 'type="checkbox"></td>\n';
    retHTML += makeCell(i, 'id')
    retHTML += makeCell(i, 'description')
    retHTML += makeCell(i, 'forwardPrimer')
    retHTML += makeCell(i, 'reversePrimer')
    retHTML += '  </tr>\n';
  }
  retHTML += '</table>\n';
  var listDoc = window.frames['P3M_LIST'].document;
  listDoc.body.innerHTML = retHTML;
  // The table is new each time: its listeners go with it
  var table = listDoc.getElementById('P3M_LIST_TABLE');
  table.addEventListener('click', listTableClick);
  table.addEventListener('change', listTableChange);
  updateOrderList();
  updateSelectedPrimer();	
}

function makeCell(count,tag) {
  var retHTML = '    <td data-p3m-show="' + count + '">'
  if (primerData[count].hasOwnProperty(tag)) {
    retHTML += encodeForXml(primerData[count][tag]);
  }
  retHTML += '</td>\n';
  return retHTML;
}

// A click on a cell of the list shows that primer pair below the list
function listTableClick(event) {
  var cell = event.target.closest('td[data-p3m-show]');
  if (cell !== null) {
    setActivePrimer(parseInt(cell.getAttribute('data-p3m-show')));
  }
}

// The checkbox of a row adds the pair to the order list or removes it
function listTableChange(event) {
  var row = event.target.getAttribute('data-p3m-select');
  if (row !== null) {
    changeSelectedBox(parseInt(row), event.target);
  }
}

function setActivePrimer(count) {
  showPrimer = count;
  updateSelectedPrimer();
}

function changeSelectedBox(count, elem) {
  if (primerData[count].hasOwnProperty('selected')) {
    if (elem.checked) {
      primerData[count]['selected'] = "1";
    } else {
      primerData[count]['selected'] = "0";
    }
  }
  updateOrderList();
  saveToLocalStorage();
}

// The detail fields and "Add to Order" belong to the entry shown. An empty
// list has none: put the fields back and say how to get primers.
function noPrimerShown() {
  if (showPrimer < primerData.length) {
    return false;
  }
  add_message("warn", "Please load or send primers to Primer3Manager first.");
  updateSelectedPrimer();
  return true;
}

function changeOrderSelection() {
  if (noPrimerShown()) {
    return;
  }
  if (document.getElementById('P3M_SELECT').checked) {
    primerData[showPrimer]['selected'] = "1";
  } else {
    primerData[showPrimer]['selected'] = "0";
  }
  updateList();
  saveToLocalStorage();
}

function changeSelectedPair(elem, id) {
  if (noPrimerShown()) {
    return;
  }
  var value = getHtmlTagValue(elem);
  if (value !== null) {
    if ((id == "id") && (value.trim() == "")) {
      // Every entry has a name (see cleanPrimerList()): keep the old one
      add_message("warn", "A primer needs a name.");
      updateSelectedPrimer();
      return;
    }
    primerData[showPrimer][id] = value;
    updateList();
    saveToLocalStorage();
  }
}

function updateOrderList() {
  var txtOrder = document.getElementById('P3M_ORDER_LIST');
  if (txtOrder === null) {
    return;
  }
  var order = "";
  for (var i = 0 ; i < primerData.length ; i++) {
    if (primerData[i].hasOwnProperty('selected') &&
        (primerData[i]['selected'] == "1")) {
      var acSpace = getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_SPACER");
      var pName = primerData[i]['id'].replace(/\s/g, acSpace);
      if (primerData[i].hasOwnProperty('forwardPrimer') &&
          (primerData[i]['forwardPrimer'] != "")) {
	var toAdd = acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_LEFT");
	if (pName.endsWith(toAdd)) {
          order += pName + " ";
	} else {
          order += pName + toAdd + " ";
	}
        order += primerData[i]['forwardPrimer'] + "\n";
      }
      if (primerData[i].hasOwnProperty('probe1') &&
          (primerData[i]['probe1'] != "")) {
        var toAdd = acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_INTERNAL");
        if (pName.endsWith(toAdd)) {
          order += pName + " ";
        } else {
          order += pName + toAdd + " ";
        }
        order += primerData[i]['probe1'] + "\n";
      }
      if (primerData[i].hasOwnProperty('reversePrimer') &&
          (primerData[i]['reversePrimer'] != "")) {
        var toAdd = acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_RIGHT");
        if (pName.endsWith(toAdd)) {
          order += pName + " ";
        } else {
          order += pName + toAdd + " ";
        }
        order += primerData[i]['reversePrimer'] + "\n";
      }
    }
  }
  txtOrder.value = order;
}

function updateSelectedPrimer() {
  if ((showPrimer < primerData.length) &&
      (primerData[showPrimer].hasOwnProperty('selected')) &&
      (primerData[showPrimer]['selected'] == "1")) {
    setHtmlTagValue('P3M_SELECT', "1");
  } else {
    setHtmlTagValue('P3M_SELECT', "0");
  }
  saveAdd(showPrimer, "P3M_NAME", 'id');
  saveAdd(showPrimer, "P3M_DESCRIPTION", 'description');
  saveAdd(showPrimer, "P3M_LEFT_SEQUENCE", 'forwardPrimer');
  saveAdd(showPrimer, "P3M_INTERNAL_SEQUENCE", 'probe1');
  saveAdd(showPrimer, "P3M_RIGHT_SEQUENCE", 'reversePrimer');
  saveAdd(showPrimer, "P3M_AMPLICON", 'amplicon');
  if ((showPrimer < primerData.length) &&
      (primerData[showPrimer].hasOwnProperty('amplicon')) &&
      (primerData[showPrimer]['amplicon'] != ""))  {
    var value = (primerData[showPrimer]['forwardPrimer'] || "") + primerData[showPrimer]['amplicon'];
    value += reverseComplement(primerData[showPrimer]['reversePrimer'] || "");
    setHtmlTagValue('P3M_AMPLICON_CALC', value);
  } else {
    setHtmlTagValue('P3M_AMPLICON_CALC', "");
  }
}

function saveAdd(count, tag, id) {
  var value = "";
  if ((count < primerData.length) &&
      (primerData[count].hasOwnProperty(id)) &&
      (primerData[count][id] != ""))  {
    value = primerData[count][id];
  }
  setHtmlTagValue(tag, value);
}

// The settings of the manager are the keys of sett: each label
// <a id="TAG_HELP"> links to the entry of TAG on the help page
function linkHelpTags() {
  var linkRoot = `${HELP_LINK_URL}#`;
  for (var tag in sett) {
    if (sett.hasOwnProperty(tag)) {
      var pageElement = document.getElementById(tag + '_HELP');
      if (pageElement !== null) {
        pageElement.href = linkRoot + tag;
        pageElement.target = "p3p_help";
      }
    }
  }
}

function getHtmlTagValue(tag) {
  var pageElement = document.getElementById(tag);
  if (pageElement !== null) {
    var tagName = pageElement.tagName.toLowerCase();
    if (tagName === 'textarea') {
      return pageElement.value;
    }
    if (tagName === 'select') {
      return pageElement.options[pageElement.selectedIndex].value;
    }
    if (tagName === 'input') {
      // The property, not the attribute: Parcel's HTML minifier removes
      // type="text" as the default, and .type is "text" then
      var type = pageElement.type;
      if (type == 'checkbox') {
        if (pageElement.checked == true) {
          return "1";
        } else {
          return "0";
        }
      }
      if ((type == 'text') || (type == 'hidden')) {
        return pageElement.value;
      }
    }
    if (debugMode > 1) {
      add_message("warn","Unknown Type by " + tag + " get: " + pageElement.type);
    }
  } else {
    if (debugMode > 1) {
      add_message("warn","Missing element by " + tag + " get!");
    }
  }
  return null;
}

function setHtmlTagValue(tag, value) {
  var pageElement = document.getElementById(tag);
  value = value.replace(/\s*$/, "");
  if (pageElement !== null) {
    var tagName = pageElement.tagName.toLowerCase();
    if (tagName === 'textarea') {
      pageElement.value = value;
      return true;
    }
    if (tagName === 'select') {
      if (value == "") {
        pageElement.selectedIndex = 0;
        return true;
      } else {
        for (var i = 0; i < pageElement.options.length; i++) {
          if (pageElement.options[i].value == value) {
            pageElement.selectedIndex = i;
            return true;
          }
        }
      }
      return false;
    }
    if (tagName === 'input') {
      // The property, not the attribute: Parcel's HTML minifier removes
      // type="text" as the default, and .type is "text" then
      var type = pageElement.type;
      if (type == 'checkbox') {
        var uVal = parseInt(value);
        if (uVal != 0) {
          pageElement.checked = true;
          return true;
        } else {
          pageElement.checked = false;
          return true;
        }
      }
      if ((type == 'text') || (type == 'hidden')) {
          pageElement.value = value;
          return true;
      }
    }
    if (debugMode > 1) {
      add_message("warn","Unknown Type by " + tag + " set: " + pageElement.type);
    }
  } else {
    if (debugMode > 1) {
      add_message("warn","Missing element by " + tag + " set!");
    }
  }
  return false;
}

function saveFile(fileName,content, mime) {
  var a = document.createElement("a");
  document.body.appendChild(a);
  a.style.display = "none";
  var blob = new Blob([content], {type: mime});
  var url = window.URL.createObjectURL(blob);
  a.href = url;
  a.download = fileName;
  a.click();
  window.URL.revokeObjectURL(url);
  return;
};

// Functions to load the sequence and settings files
// Every entry of the primer list has these fields, all of them text
const P3M_ENTRY_FIELDS = ["id", "description", "selected", "forwardPrimer",
                          "probe1", "reversePrimer", "amplicon"];

// Reads the primer list from localStorage. Older versions of the main page
// and unchecked imports may have stored broken entries: cleanPrimerList()
// repairs them, and the repaired list replaces the stored one. An entry
// without a primer sequence stays: the user may be about to fill it in.
function readStoredPrimers() {
  var stored = localStorage.getItem("P3M_ALL_DATA");
  if (stored === null) {
    return [];
  }
  var rawList;
  try {
    rawList = JSON.parse(stored);
  } catch (e) {
    add_message("err", "Primer3Manager could not read the stored primer list!");
    return [];
  }
  var cleaned = cleanPrimerList(rawList, [], true);
  reportSkippedEntries(cleaned.skipped);
  var cleanText = JSON.stringify(cleaned.entries);
  if (cleanText != stored) {
    localStorage.setItem("P3M_ALL_DATA", cleanText);
  }
  return cleaned.entries;
}

// Puts the entries read from a file in front of the list
function addLoadedEntries(rawList, message) {
  var cleaned = cleanPrimerList(rawList, primerData, false);
  for (var i = 0 ; i < primerData.length ; i++) {
    cleaned.entries.push(primerData[i]);
  }
  primerData = cleaned.entries;
  add_message("mess", message);
  reportSkippedEntries(cleaned.skipped);
  showPrimer = 0;
  updateList();
  saveToLocalStorage();
}

// Makes a clean primer list out of the entries of a file or of localStorage:
// - only objects become entries, with the fields of P3M_ENTRY_FIELDS as text;
// - entries without any primer sequence are left out, unless keepEmpty is true;
// - entries without a name get a free name Unnamed_1, Unnamed_2, ...
// otherEntries are the entries already in the list; their names are taken.
// Returns the clean entries and the number of entries left out.
function cleanPrimerList(rawList, otherEntries, keepEmpty) {
  var result = {entries: [], skipped: 0};
  if (!Array.isArray(rawList)) {
    return result;
  }
  for (var i = 0; i < rawList.length; i++) {
    var entry = cleanPrimerEntry(rawList[i]);
    if ((entry === null) || (!keepEmpty && !hasPrimerSequence(entry))) {
      result.skipped++;
    } else {
      result.entries.push(entry);
    }
  }
  nameUnnamedEntries(result.entries, otherEntries);
  return result;
}

// A clean copy of one entry, or null if the value is no object
function cleanPrimerEntry(raw) {
  if ((raw === null) || (typeof raw !== "object") || Array.isArray(raw)) {
    return null;
  }
  var entry = {};
  for (var i = 0; i < P3M_ENTRY_FIELDS.length; i++) {
    var field = P3M_ENTRY_FIELDS[i];
    var value = "";
    // call(): a file may hold a field named "hasOwnProperty"
    if (Object.prototype.hasOwnProperty.call(raw, field)) {
      value = fieldToText(raw[field]);
    }
    entry[field] = value;
  }
  if ((entry["selected"] == "1") || (entry["selected"] == "true")) {
    entry["selected"] = "1";
  } else {
    entry["selected"] = "0";
  }
  if (entry["id"].trim() == "") {
    entry["id"] = "";
  }
  return entry;
}

// Numbers and true/false become text, everything else (null, objects) ""
function fieldToText(value) {
  if (typeof value === "string") {
    return value;
  }
  if ((typeof value === "number") || (typeof value === "boolean")) {
    return String(value);
  }
  return "";
}

function hasPrimerSequence(entry) {
  if (entry["forwardPrimer"].trim() != "") {
    return true;
  }
  if (entry["probe1"].trim() != "") {
    return true;
  }
  if (entry["reversePrimer"].trim() != "") {
    return true;
  }
  return false;
}

// Gives each entry without a name the first free name Unnamed_1, Unnamed_2, ...
function nameUnnamedEntries(entries, otherEntries) {
  var takenNames = new Set();
  addNamesToSet(takenNames, entries);
  addNamesToSet(takenNames, otherEntries);
  var number = 1;
  for (var i = 0; i < entries.length; i++) {
    if (entries[i]["id"] == "") {
      while (takenNames.has("Unnamed_" + number)) {
        number++;
      }
      entries[i]["id"] = "Unnamed_" + number;
      takenNames.add(entries[i]["id"]);
    }
  }
}

function addNamesToSet(nameSet, entries) {
  for (var i = 0; i < entries.length; i++) {
    nameSet.add(entries[i]["id"]);
  }
}

function reportSkippedEntries(count) {
  if (count == 1) {
    add_message("warn", "Primer3Manager left out 1 entry without a primer sequence.");
  } else if (count > 1) {
    add_message("warn", "Primer3Manager left out " + count + " entries without a primer sequence.");
  }
}

function initLoadFile() {
  var pButton = document.getElementById('P3M_LOAD_FILE');
  if (pButton !== null) {
    pButton.addEventListener('change', runLoadFile, false);
  }
}

function runLoadFile(f) {
  var file = f.target.files[0];
  if (file) { // && file.type.match("text/*")) {
    var reader = new FileReader();	  
    var fileName = file.name.toLowerCase();
    if (fileName.endsWith(".rdml") || fileName.endsWith(".rdm")) {
      reader.onload = function(event) {
        var blob = event.target.result;
        // Report every failure: no ZIP, no rdml_data.xml, unreadable content
        JSZip.loadAsync(blob).then(function (zip) {
          var xml = zip.file("rdml_data.xml");
          if (xml === null) {
            throw new Error("no rdml_data.xml");
          }
          return xml.async("string");
        }).then(loadRDMLContent).catch(function () {
          add_message("err", "Error opening rdml file");
        });
      }
      reader.readAsArrayBuffer(file);
    } else {
      reader.onload = function(event) {
        var txt = event.target.result;
        loadTextFile(txt);
      }
      reader.readAsText(file);
    }
    document.getElementById('P3M_LOAD_FILE').value = "";
  } else {
    add_message("err","Error opening file");
  }
}

function loadRDMLContent(data) {
  if ((data == "") || (data == null)) {
    add_message("err","Error opening rdml file");
    return;
  }
  var parser = new DOMParser();
  var xmlDoc = parser.parseFromString(data,"text/xml");
  if (xmlDoc.documentElement.nodeName != 'rdml') {
    add_message("err","Uploaded file is not an RDML file");
    return;
  }
  var newData = [];
  var tar = xmlDoc.getElementsByTagName("target");
  for (var i = 0 ; i < tar.length; i++) {
    var currSet = {};
    if (tar[i].getAttribute('id')) {
      currSet['id'] = tar[i].getAttribute('id');
      var desc = tar[i].getElementsByTagName('description');
      if (desc.length > 0) {
        // textContent: an empty element gives ""
        desc = desc[0].textContent;
        if (desc.endsWith(" - display as selected")) {
          currSet['selected'] = "1";
          currSet['description'] = desc.replace(/ - display as selected$/, "");
        } else {
          currSet['selected'] = "0";
          currSet['description'] = desc;
        }
      }
      var fw = tar[i].getElementsByTagName('forwardPrimer');
      if (fw.length > 0) {
        fw = fw[0].getElementsByTagName('sequence')[0].textContent;
        currSet['forwardPrimer'] = fw;
      }
      var pr = tar[i].getElementsByTagName('probe1');
      if (pr.length > 0) {
        pr = pr[0].getElementsByTagName('sequence')[0].textContent;
        currSet['probe1'] = pr;
      }
      var rv = tar[i].getElementsByTagName('reversePrimer');
      if (rv.length > 0) {
        rv = rv[0].getElementsByTagName('sequence')[0].textContent;
        currSet['reversePrimer'] = rv;
      }
      var amp = tar[i].getElementsByTagName('amplicon');
      if (amp.length > 0) {
        amp = amp[0].getElementsByTagName('sequence')[0].textContent;
        // Cut off only the primers the entry has
        if (currSet['forwardPrimer'] && amp.startsWith(currSet['forwardPrimer'])) {
          amp = amp.substring(currSet['forwardPrimer'].length);
        }
        if (currSet['reversePrimer']) {
          var revEnd = reverseComplement(currSet['reversePrimer']);
          if (amp.endsWith(revEnd)) {
            amp = amp.substring(0, amp.length - revEnd.length);
          }
        }
        currSet['amplicon'] = amp;
      }
      newData.push(currSet);
    }
  }
  addLoadedEntries(newData, "Primer3Manager loaded RDML file!");
}

function loadTextFile(txt) {
  txt = txt.replace(/\r\n/g, "\n");
  txt = txt.replace(/\r/g, "\n");
  txt = txt.replace(/^\s*/, "");
  var fileLines = txt.split('\n');
  var message = "Primer3Manager loaded ";
  var newData = [];
  if (txt.match(/^>/) != null) {
    newData = readFastaEntries(fileLines);
    message += "Fasta file!";
  } else if (txt.match(/^\[/) != null) {
    // A JSON list as saveFileJson() writes it, in any formatting
    try {
      newData = JSON.parse(txt);
    } catch (e) {
      add_message("err", "Primer3Manager could not read the JSON file!");
      return;
    }
    message += "JSON file!";
  } else {
    // Read file plain txt
    add_message("err","Primer3Manager could not read file! RDML files require the file name ending .rdml");
    return;
  }
  addLoadedEntries(newData, message);
}

// The kinds of primers in the order saveFileFasta() writes them, with the
// setting that holds the acronym at the end of their names
const P3M_FASTA_KINDS = [
  {field: "forwardPrimer", acronym: "P3P_PRIMER_NAME_ACRONYM_LEFT"},
  {field: "probe1", acronym: "P3P_PRIMER_NAME_ACRONYM_INTERNAL"},
  {field: "reversePrimer", acronym: "P3P_PRIMER_NAME_ACRONYM_RIGHT"}
];

// Reads a FASTA file as saveFileFasta() writes it: the records <name>_F,
// <name>_IN and <name>_R of one pair become one entry <name> again. A record
// joins the last entry of its name only while that entry has no sequence in
// this field or a later one, so two pairs of the same name stay apart. A name
// without one of the acronyms is a left primer and keeps its whole name.
function readFastaEntries(fileLines) {
  var records = readFastaRecords(fileLines);
  var entries = [];
  var lastByName = new Map();
  for (var i = 0; i < records.length; i++) {
    var kind = fastaRecordKind(records[i].name);
    var entry = null;
    if ((kind.base != "") && lastByName.has(kind.base)) {
      entry = lastByName.get(kind.base);
      if (!fieldsFreeFrom(entry, kind.index)) {
        entry = null;
      }
    }
    if (entry === null) {
      entry = {id: kind.base, forwardPrimer: "", probe1: "", reversePrimer: ""};
      entries.push(entry);
      lastByName.set(kind.base, entry);
    }
    entry[P3M_FASTA_KINDS[kind.index].field] = records[i].sequence;
  }
  return entries;
}

// The records of a FASTA file that hold a sequence. The name is the header
// line without ">", the sequence all lines up to the next header line, with
// the whitespace removed.
function readFastaRecords(fileLines) {
  var records = [];
  var current = null;
  for (var i = 0; i < fileLines.length; i++) {
    var line = fileLines[i];
    if (line.startsWith(">")) {
      current = {name: line.substring(1).trim(), sequence: ""};
      records.push(current);
    } else if (current !== null) {
      current.sequence += line.replace(/\s/g, "");
    }
  }
  var withSequence = [];
  for (var j = 0; j < records.length; j++) {
    if (records[j].sequence != "") {
      withSequence.push(records[j]);
    }
  }
  return withSequence;
}

// The field a FASTA record fills: the kind whose acronym, with the spacer in
// front, ends the name (the longest such ending, if several do). index points
// into P3M_FASTA_KINDS, base is the name without the ending. A name without
// such an ending is a left primer with its whole name.
function fastaRecordKind(name) {
  var acSpace = getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_SPACER");
  var result = {index: 0, base: name};
  var bestLength = 0;
  for (var k = 0; k < P3M_FASTA_KINDS.length; k++) {
    var acronym = getHtmlTagValue(P3M_FASTA_KINDS[k].acronym);
    if (acronym == "") {
      continue;
    }
    var ending = acSpace + acronym;
    if ((name.length > ending.length) && name.endsWith(ending) && (ending.length > bestLength)) {
      result = {index: k, base: name.slice(0, name.length - ending.length)};
      bestLength = ending.length;
    }
  }
  return result;
}

// True if the entry has no sequence in the field of P3M_FASTA_KINDS[index]
// or in a later one
function fieldsFreeFrom(entry, index) {
  for (var k = index; k < P3M_FASTA_KINDS.length; k++) {
    if (entry[P3M_FASTA_KINDS[k].field] != "") {
      return false;
    }
  }
  return true;
}

function getDateToday(sep) {
  var today = new Date();
  var dd = today.getDate();
  var mm = today.getMonth() + 1; //January is 0!
  var yyyy = today.getFullYear();
  if(dd < 10) {
    dd = '0'+dd
  } 
  if(mm < 10) {
    mm = '0'+mm
  } 
  return yyyy  + sep + mm + sep + dd;
}

function saveFileJson() {
  saveFile("Primer_Library_" + getDateToday('_') + ".json", JSON.stringify(primerData), "application/json");
}

function saveFileFasta() {
  var ret = "";
  for (var i = 0 ; i < primerData.length ; i++) {
    var acSpace = getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_SPACER");
    var pName = primerData[i]['id'].replace(/\s/g, acSpace);
    if (primerData[i].hasOwnProperty('forwardPrimer') &&
        (primerData[i]['forwardPrimer'] != "")) {
      var toAdd = acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_LEFT");
      if (pName.endsWith(toAdd)) {
        ret += ">" + pName + "\n";
      } else {
        ret += ">" + pName + toAdd + "\n";
      }
      ret += primerData[i]['forwardPrimer'] + "\n";
    }
    if (primerData[i].hasOwnProperty('probe1') &&
        (primerData[i]['probe1'] != "")) {
      var toAdd = acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_INTERNAL");
      if (pName.endsWith(toAdd)) {
        ret += ">" + pName + "\n";
      } else {
        ret += ">" + pName + toAdd + "\n";
      }
      ret += primerData[i]['probe1'] + "\n";
    }
    if (primerData[i].hasOwnProperty('reversePrimer') &&
        (primerData[i]['reversePrimer'] != "")) {
      var toAdd = acSpace + getHtmlTagValue("P3P_PRIMER_NAME_ACRONYM_RIGHT");
      if (pName.endsWith(toAdd)) {
        ret += ">" + pName + "\n";
      } else {
        ret += ">" + pName + toAdd + "\n";
      }
      ret += primerData[i]['reversePrimer'] + "\n";
    }
  }
  saveFile("Primer_Library_" + getDateToday('_') + ".fa", ret, "text/plain");
}

// The names of the targets in an RDML file. Target ids must be unique: a
// name that was used before gets the first free ending _2, _3, ...
function uniqueTargetIds() {
  var allNames = new Set();
  for (var i = 0; i < primerData.length; i++) {
    allNames.add(primerData[i]['id']);
  }
  var written = new Set();
  var targetIds = [];
  for (var i = 0; i < primerData.length; i++) {
    var name = primerData[i]['id'];
    if (written.has(name)) {
      var number = 2;
      while (allNames.has(name + "_" + number) || written.has(name + "_" + number)) {
        number++;
      }
      name = name + "_" + number;
    }
    written.add(name);
    targetIds.push(name);
  }
  return targetIds;
}

function saveFileRdml() {
  var version = getHtmlTagValue("P3P_RDML_VERSION");
  // From RDML 1.1 on every target names its dye, and the dyes are listed
  // before the targets. The manager knows no dyes: one placeholder for all.
  var needsDye = (version != "1.0");
  var ret = "<rdml version='" + encodeForXml(version);
  ret += "' xmlns:rdml='http://www.rdml.org' xmlns='http://www.rdml.org'>\n";
  if (needsDye) {
    ret += "<dye id='unknown'/>\n";
  }
  var targetIds = uniqueTargetIds();
  for (var i = 0 ; i < primerData.length ; i++) {
    var select = "";
    if (primerData[i].hasOwnProperty('selected') &&
        (primerData[i]['selected'] == "1")) {
      select = " - display as selected";
    }
    if (primerData[i].hasOwnProperty('id') &&
        (primerData[i]['id'] != "")) {
      ret += "<target id='" + encodeForXml(targetIds[i]) + "'>\n";
      // RDML has no field for the selection: it is the ending of the
      // description, which therefore is also written when it is empty
      if ((primerData[i]['description'] != "") || (select != "")) {
        ret += "<description>" + encodeForXml(primerData[i]['description']) + select + "</description>\n";
      }
      ret += "<type>toi</type>\n";
      if (needsDye) {
        ret += "<dyeId id='unknown'/>\n";
      }
      // The schema fixes the order: forwardPrimer, reversePrimer, probe1, amplicon
      ret += "<sequences>\n";
      if (primerData[i].hasOwnProperty('forwardPrimer') &&
          (primerData[i]['forwardPrimer'] != "")) {
        ret += "<forwardPrimer>\n<sequence>" + encodeForXml(primerData[i]['forwardPrimer']) + "</sequence>\n</forwardPrimer>\n";
      }
      if (primerData[i].hasOwnProperty('reversePrimer') &&
          (primerData[i]['reversePrimer'] != "")) {
        ret += "<reversePrimer>\n<sequence>" + encodeForXml(primerData[i]['reversePrimer']) + "</sequence>\n</reversePrimer>\n";
      }
      if (primerData[i].hasOwnProperty('probe1') &&
          (primerData[i]['probe1'] != "")) {
        ret += "<probe1>\n<sequence>" + encodeForXml(primerData[i]['probe1']) + "</sequence>\n</probe1>\n";
      }
      if (primerData[i].hasOwnProperty('amplicon') &&
          (primerData[i]['amplicon'] != "")) {
        ret += "<amplicon>\n<sequence>" + encodeForXml(primerData[i]['forwardPrimer'] || "");
        ret += encodeForXml(primerData[i]['amplicon']) + encodeForXml(reverseComplement(primerData[i]['reversePrimer'] || ""));
        ret += "</sequence>\n</amplicon>\n";
      }
      ret += "</sequences>\n</target>\n";
    }
  }
  ret += '</rdml>\n';
  var zip = new JSZip();
  zip.file("rdml_data.xml", ret);
  zip.generateAsync({type:"blob"})
  .then(function(blob) {
    var a = document.createElement("a");
    document.body.appendChild(a);
    a.style.display = "none";
    var url = window.URL.createObjectURL(blob);
    a.href = url;
    a.download = "Primer_Library_" + getDateToday('_') + ".rdml";
    a.click();
    window.URL.revokeObjectURL(url);
  });
}

function encodeForXml(txt) {
  // Characters XML 1.0 does not allow at all
  txt = txt.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, "");
  txt = txt.replace(/&/g, "&amp;");
  txt = txt.replace(/"/g, "&quot;");
  txt = txt.replace(/'/g, "&apos;");
  txt = txt.replace(/</g, "&lt;");
  txt = txt.replace(/>/g, "&gt;");
  return txt;
}

// Complementary bases, including the ambiguity codes (IUPAC)
const COMPLEMENT_BASES = {
  "A": "T", "C": "G", "G": "C", "T": "A", "U": "A",
  "R": "Y", "Y": "R", "S": "S", "W": "W", "K": "M", "M": "K",
  "B": "V", "V": "B", "D": "H", "H": "D", "N": "N"
};

// Reverse complement of a primer. Each base keeps its position: ambiguity
// codes get their complementary code, unknown characters (such as inosine I)
// become N. Whitespace is no base and is left out. Lower case stays lower case.
function reverseComplement(seq) {
  var revComp = "";
  for (var i = seq.length - 1; i >= 0; i--) {
    var base = seq.charAt(i);
    if (/\s/.test(base)) {
      continue;
    }
    revComp += complementBase(base);
  }
  return revComp;
}

function complementBase(base) {
  var upper = base.toUpperCase();
  var comp = "N";
  if (COMPLEMENT_BASES.hasOwnProperty(upper)) {
    comp = COMPLEMENT_BASES[upper];
  }
  if (base != upper) {
    comp = comp.toLowerCase();
  }
  return comp;
}

