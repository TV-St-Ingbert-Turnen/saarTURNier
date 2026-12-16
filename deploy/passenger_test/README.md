# Passenger test

Checks whether the webspace runs a Python web app with Phusion Passenger, as saarTURNier needs.
Use this when `check_hosting.py` reports Passenger loaded in Apache: the settings then go into
an `.htaccess` file, or into the web server settings of the hosting panel.

**Use a separate test subdomain.** Passenger takes over every request of the site that holds
the `.htaccess` file; on the live results site it would replace that site.

## Layout

Passenger runs the app from the folder **above** the document root. This is also the layout for
saarTURNier itself: the program files stay out of the web folder.

```
<test subdomain folder>/                <- app folder
    passenger_wsgi.py
    public/                             <- document root
        .htaccess
```

## Steps

1. In the hosting panel, create a test subdomain and set its **document root** to its
   `public` subfolder.
2. Upload `passenger_wsgi.py` into the subdomain folder and `.htaccess` into its `public/`
   subfolder.
3. Open the subdomain and reload a few times.

## Results

- **"Passenger runs Python."**, the same process id on every reload and a growing request
  counter: Passenger works, and the process keeps running. saarTURNier can run here.
- **A Passenger error page** (Phusion Passenger logo, details of the error): Passenger is active.
  The details name the problem, for example a wrong path.
- **A bare "500 Internal Server Error"** from Apache: the `.htaccess` lines are not accepted.
  Reduce `.htaccess` to the single line `PassengerEnabled on`. If that still gives a 500, the hoster
  does not allow Passenger settings in `.htaccess` (Apache `AllowOverride Options`); ask them to
  enable it for the subdomain.
- **The source of `passenger_wsgi.py`, a file list or a 403**: Passenger is not active.

Delete the test subdomain afterwards.
