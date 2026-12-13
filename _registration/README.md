# Tour registration

The public form lives on the AAAI-27 workshop GitHub Pages site. It posts to
`https://tour.detectium.io/api/tour-registration`. Cloudflare routes just that path
to the container on the server’s loopback interface.

The application runs as an unprivileged user on the Coolify host. SQLite lives
in the dedicated `aaai27-foundry-tour_registration_data` Docker volume at
`/data/registrations.sqlite3`. Rebuilding the container reuses that volume.

## Organizer exports

Use existing authorized SSH access. The first command exports the complete
organizer roster. The second includes only names and groups for the host.

```sh
umask 077
ssh nexus-coolify 'cd /opt/aaai27-foundry-tour && docker compose exec -T registration python /app/registration.py export' > tour-registrations.csv
ssh nexus-coolify 'cd /opt/aaai27-foundry-tour && docker compose exec -T registration python /app/registration.py export-names' > tour-host-list.csv
```

The signup endpoint exposes availability and individual confirmation only. Roster
exports run on the server.
