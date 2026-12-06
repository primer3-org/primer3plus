Primer3Plus is a webinterface for Primer3
-----------------------------------------

Dependencies
------------

Primer3Plus requires Primer3, please intall first:

`https://github.com/primer3-org/primer3`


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

Setup and run the client
------------------------

The client requires a different terminal

Install the dependencies:

`cd PATH_TO_PRIMER3PLUS/primer3plus/client`

`npm install`

Start the client:

`cd PATH_TO_PRIMER3PLUS/primer3plus/client`

`npm run dev`


