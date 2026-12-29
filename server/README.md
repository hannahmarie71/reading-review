# Server

Serves the pages as an open site. Everyone can read; only Admin needs the password.
Admin's changes go into one shared dictionary, kept in the `workbench-data` volume with its full history.

See the steps at the top of `docker-compose.yml`. The first time Admin signs in, the page offers to fill the
empty shared dictionary with the one in the pages.

Useful commands (inside the container):

    python -m cpw.host /data people
    python -m cpw.host /data history 20
    python -m cpw.host /data take-back N

## Automatic updates

`update.sh` pulls from GitHub when there is something new, and restarts the workbench only when the server
program changed. To run it every 5 minutes, type `crontab -e` and add this line (use your own folder):

    */5 * * * * $HOME/workbench-site/server/update.sh >> $HOME/workbench-update.log 2>&1

`workbench-update.log` then lists each update. Remove the line to stop.

`password.txt` is never put in git (see `.gitignore`).
