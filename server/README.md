# Server

Serves the pages as an open site. Everyone can read; only Admin needs the password.
Admin's changes go into one shared dictionary, kept in the `workbench-data` volume with its full history.

See the steps at the top of `docker-compose.yml`. The first time Admin signs in, the page offers to fill the
empty shared dictionary with the one in the pages.

Useful commands (inside the container):

    python -m cpw.host /data people
    python -m cpw.host /data history 20
    python -m cpw.host /data take-back N

`password.txt` is never put in git (see `.gitignore`).
