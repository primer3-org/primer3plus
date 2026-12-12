# Gunicorn settings for the production server.
#
# Gunicorn reads this file on its own when it is started from inside server/
# (for example "cd server && gunicorn server:app"). Started from elsewhere,
# pass it with "-c server/gunicorn.conf.py". Options given on the command
# line override the values set here.

import multiprocessing

# One request at a time per worker: a long run must not block the others.
# Each worker can start a primer3_core that takes up to 250 MB
# (P3_MEMORY_LIMIT_MB in server.py), "-w" sets a lower number if needed.
# Processes, not threads: limitP3Memory() in server.py is not safe with threads.
workers = multiprocessing.cpu_count() * 2 + 1

# Gunicorn kills a worker whose request takes longer than "timeout" seconds
# (default 30). server.py lets primer3_core, hybrid-ss-min and amplicon3_core
# run for up to KILLTIME (60) seconds and then answers with its own error
# message. Keep timeout well above KILLTIME: otherwise long runs end with an
# HTML error page instead of that message, and the child process keeps
# running after its worker is gone.
# A reverse proxy in front of gunicorn needs a limit above KILLTIME as well
# (nginx: proxy_read_timeout, default 60 s).
timeout = 90
