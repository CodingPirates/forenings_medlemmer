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

## Administrator overview

Select unions or departments in the Django admin and choose "Vis
administratoroversigt". Access requires permission to view users; removal
requires permission to change users and remains limited to accessible unions
and departments. Users may remove their own assignment or the last
administrator assignment.
The overview and CSV include directly assigned users, including inactive and
non-staff users. The administrator filter applies independently to each union
and department and also controls the CSV export. Last login uses the user
field, which is updated on authenticated requests. Removals are recorded in
the admin log.
When editing a user, each union or department assignment added or removed is
recorded separately in the user's admin history.

<!-- Links -->

[cpdk]: https://codingpirates.dk
[slack]: https://slackinvite.codingpirates.dk/
