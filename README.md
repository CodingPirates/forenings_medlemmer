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

Waiting-list changes made by a signed-in user are recorded in the affected
person's Django admin history, including the user, time, person ID and department
ID. Removals identify whether they were requested on the family page or through
the admin waiting-list action. Removals caused by activity invitations or
signups also include the reason and activity. Changes made without a signed-in
user, such as the anonymization management command, are not included in this
history.

Changes made on the family person form and to volunteer contact preferences are
recorded in the person's admin history with old and new values. The recorded
values are removed when the person is anonymized.

<!-- Links -->

[cpdk]: https://codingpirates.dk
[slack]: https://slackinvite.codingpirates.dk/
