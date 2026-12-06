Primer3Plus is a webinterface for Primer3
-----------------------------------------

Dependencies
------------

Primer3Plus requires Primer3 3.0, please install it first:

`https://github.com/primer3-org/primer3`

Older versions such as 2.6.1 do not work: the server reads the exit codes of
Primer3 3.0, and the page sends empty values that older versions refuse.
Running `make` in the `src/` folder of Primer3 builds `primer3_core` and
`amplicon3_core`. The Primer3Prefold page also needs `hybrid-ss-min` from
UNAFold.


Install a local copy for testing
--------------------------------

`git clone https://github.com/primer3-org/primer3plus.git`

`cd primer3plus`

Setup and run the server
------------------------

The server runs in a terminal

Install the dependencies:

`sudo apt install python3 python3-flask python3-flask-cors npm`

Start the server:

`cd PATH_TO_PRIMER3PLUS/primer3plus`

`export PATH=$PATH:/PATH_TO_PRIMER3/src`

`echo $PATH`

`python3 server/server.py`

This starts the Flask development server on `http://127.0.0.1:3300`. Only this
computer can reach it. The Flask debugger is on, and the server restarts by
itself when the code changes. Two environment variables change this:

- `P3P_HOST=0.0.0.0` makes the server reachable from the network. The debugger
  is then off.
- `P3P_DEBUG=1` turns the debugger on anyway, `P3P_DEBUG=0` turns it off. Never
  turn it on where others can reach the server: its console runs any Python code.

The development server is meant for testing. A public installation runs the
server with gunicorn behind nginx:

- `server/localconda` sets up a Python environment with gunicorn.
- `server/gunicorn.conf.py` holds the gunicorn settings. Gunicorn reads it when
  started inside `server/`, for example `cd server && gunicorn server:app`.
- nginx passes the client address for the usage log with
  `proxy_set_header X-Real-IP $remote_addr;`, and its `proxy_read_timeout`
  must stay above 60 seconds.
- nginx can send a Content-Security-Policy for the pages. They contain no
  inline scripts, so the browser can refuse any script that was smuggled into
  a page. Replace `https://api.example.org` with the address of the API
  (`API_URL` in `client/.env.production`, without the path):

  ```
  add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' https://api.example.org; form-action 'self' https://gear.embl.de https://blast.ncbi.nlm.nih.gov; frame-ancestors 'self'; base-uri 'self'; object-src 'none'" always;
  ```

  `form-action` lists where Primer3Manager sends primers ("Check Primer at
  Primer3Plus" and "BLAST Primer at NCBI"). Check the built pages in a
  browser after adding the header: its console reports anything the policy
  blocks.

Setup and run the client
------------------------

The client requires a different terminal

Install the dependencies:

`cd PATH_TO_PRIMER3PLUS/primer3plus/client`

`npm install`

Start the client:

`cd PATH_TO_PRIMER3PLUS/primer3plus/client`

`npm run dev`


