Bin Computer Server
===================

This simple Python web service generates bin collection schedule images based
on collection dates scraped from council websites.

Like the rest of this project, this implementation is designed to scratch my
own itch and little more and so only the following local authorities bin
collection data are available:

* Stockport (UK)
* Cheshire East (UK)


Usage
-----

Define a TOML config file containing entries like so:

    [users.cf533136-dcd3-45bd-8751-a7dd5260f414]
    local_authority = "Stockport"
    uprn = 999999999999

    [users.039a73cf-1254-40ac-85c8-1ee32753a161]
    local_authority = "Cheshire East"
    uprn = 999999999999

    # ...

Each entry defines an (ideally hard-to-guess) user ID along with its
corresponding local authority name and Unique Property Reference Number (UPRN).
The UPRN for an address can be looked up via numerous web services such as
[uprn.uk](https://uprn.uk).

The server is then started using:

    $ bin-computer-server path/to/config.toml --host=... --port=...

Collection calendars PNGs can then be obtained via:

    http://<hostname>:<port>/<user id>.png

The `X-Next-Update` header included in the response indicates the number of
seconds until the collection calendar will next change.

For debug/demonstration purposes, the `?offset=<days>` query may be appended to
the URL to return the calendar as it will appear a specified number of days in
the future.
