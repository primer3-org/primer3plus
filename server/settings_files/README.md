The file default_settings.json is created by the project primer3docs:

https://github.com/primer3-org/primer3docs


To modify update the xml-files in the prime3docs project and run:

`vim create_tag_files_and_docs.pl`

The server files are added in the last function.

`perl create_tag_files_and_docs.pl`

and copy the file from the script_output folder


Rules for the settings files in this folder
-------------------------------------------

- The page resets every tag to its default before it loads a server settings
  file, the sequence included. A file therefore only needs the tags it changes.
- No comments, Linux line endings. The page reads every line with `=` as a tag.
- Use -1 for "not set" (`PRIMER_PRODUCT_OPT_SIZE`, `PRIMER_PRODUCT_OPT_TM`,
  `PRIMER_OPT_GC_PERCENT`, `PRIMER_INTERNAL_OPT_GC_PERCENT`).
- No path tags (`PRIMER_THERMODYNAMIC_PARAMETERS_PATH`,
  `PRIMER_MASK_KMERLIST_PATH`): the server deletes them anyway.
- A new file only appears in the dropdown once it is listed in
  `server_setting_files` in `default_settings.json`, so add it in primer3docs.
