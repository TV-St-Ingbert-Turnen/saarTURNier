# saarTURNier

Scoring system for the saarTURNier team gymnastics competition: judges panels enter scores on tablets, organizers run the competition, and visitors follow the published results.

The binding specification is [docs/spec.md](docs/spec.md).

**Stack:** Python 3.13, Django, htmx, SQLite.

## Setup (development)

Requires Python 3.13. On Windows, use the `py` launcher as shown; on Linux/macOS use `python3` and `.venv/bin/...`.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
copy .env.example .env          # then set DJANGO_SECRET_KEY (see the comment in the file)
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
```

## Everyday commands

```powershell
.\.venv\Scripts\python.exe manage.py runserver   # http://127.0.0.1:8000/admin/
.\.venv\Scripts\pytest.exe                       # run all tests
```

## Project layout

- `config/`: Django project settings, URLs and the admin site (`admin_site.py`: the competition comes first)
- `accounts/`: user model for organizers and judges panels
- `competition/`: the competition domain
  - `rules.py`: the competition rules as plain Python (schedule, assignments, limits, states, aggregation), with no database access
  - `models.py`: database models (competition, teams, team members, judges panels and pairs, routines)
  - `services.py`: state changes and score saving, run in a transaction
  - `admin.py`: organizer setup screens
  - `views.py`, `urls.py`, `templates/competition/`: organizer control (`/steuerung/`), team ranking (`/steuerung/mannschaftswertung/`) and editable individual results (`/steuerung/einzelergebnisse/`)
  - `public_views.py`, `results.py`: public results (`/`, `/wettkampf/<id>/`), team ranking, individual results, progress
  - `judge_views.py`, `tablet.py`: judges panel tablet (`/kampfgericht/`) with an offline queue (`static/competition/tablet.js`)
  - `scoresheet.py`: builds the per-team score sheet (rows: team members, columns: apparatus)
  - `static/competition/`: CSS, the routine form script, and htmx (`vendor/htmx.min.js`, version 2.0.11, stored in the repo instead of a Node build step)
- `templates/`: project-wide admin template overrides
- `deploy/check_hosting.py`: checks whether a webspace or server can run the app (Python, SQLite with WAL, filesystem, limits); needs only the standard library
- `docs/spec.md`: binding specification

## License

See [LICENSE](LICENSE).
