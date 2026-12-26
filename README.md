# Coding Pirates member management system

[![Build Status](https://img.shields.io/endpoint.svg?url=https%3A%2F%2Factions-badge.atrox.dev%2FCodingPirates%2Fforenings_medlemmer%2Fbadge&style=for-the-badge)](https://actions-badge.atrox.dev/CodingPirates/forenings_medlemmer/goto)
[![Code style: black](https://img.shields.io/badge/CODE%20STYLE-Black-black.svg?style=for-the-badge)](https://black.readthedocs.io/en/stable/)
[![codecov](https://codecov.io/gh/CodingPirates/forenings_medlemmer/branch/master/graph/badge.svg)](https://codecov.io/gh/CodingPirates/forenings_medlemmer)

This system is used by the union [Coding Pirates][cpdk], we are a volunteer
non profit that teaches programming, 3D printing, and other IT related
activities to kids.

We use this system to manage our unions, chapters, members, activities and
volunteers.

## The system

> The system is going through a redesign and thus the code is still between
> phases and thus a bit messy.

## Development

For more info, see our [contributing guide](./.github/CONTRIBUTING.md) or ask on
[Slack][slack]

To backfill missing volunteer start and end dates from the legacy timestamps, run
`python manage.py backfill_volunteer_dates`. Existing dates are preserved, and
timestamps are converted using the project's default time zone.

<!-- Links -->

[cpdk]: https://codingpirates.dk
[slack]: https://slackinvite.codingpirates.dk/
