<h1 align="center">UCAC Certifications</h1>

<h4 align="center">Track lifeguard certification expiry for University of Calgary Aquatic Centre staff.</h4>

[![Issues](https://img.shields.io/github/issues/willtheorangeguy/ucac-certs)](https://github.com/willtheorangeguy/ucac-certs/issues)
[![Pull requests](https://img.shields.io/github/issues-pr/willtheorangeguy/ucac-certs)](https://github.com/willtheorangeguy/ucac-certs/pulls)
[![License](https://img.shields.io/github/license/willtheorangeguy/ucac-certs)](LICENSE.md)
[![CI](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/ci.yml/badge.svg)](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/ci.yml)
[![Deploy](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/deploy.yml/badge.svg)](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/deploy.yml)
[![Docs](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/docs.yml/badge.svg)](https://williamvdg.me/ucac-certs/)
[![Docs lint](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/docs-lint.yml/badge.svg)](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/docs-lint.yml)
[![Release workflow](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/release.yml/badge.svg)](https://github.com/willtheorangeguy/ucac-certs/actions/workflows/release.yml)
[![Latest release](https://img.shields.io/github/v/release/willtheorangeguy/ucac-certs)](https://github.com/willtheorangeguy/ucac-certs/releases)

## Key Features

- Manager sign-in by emailed code and a roster that supports preferred names and two Lifesaving Society member IDs.
- Colour-coded expiry dates based on Society awards, Canadian Red Cross records, and manually entered course dates.
- Excel and PDF downloads for certifications and workplace first aiders.
- Automatic email reminders at 30, 14, and 7 days before expiry.
- Optional supervisor locker tracking, certificate uploads, and criminal record check dates.
- Diagnostics for failed lookups, name mismatches, and unfamiliar awards.

## Installation

From the checkout, use Python 3.11 or newer. Install the package and the Firefox build
used by the local scanner. See [Installation](docs/installation.md) for Docker and
platform-specific setup.

```bash
python -m pip install .
python -m playwright install firefox
```

## Usage

For an existing deployment, open the application URL your administrator gave you and
follow the [Manager guide](docs/usage.md). To run locally, prepare `.env.demo` using
[Getting started](docs/getting-started.md), then start the server.

```bash
lss-web --env-file .env.demo
```

Open [the local app](http://127.0.0.1:8000), request a code for the configured manager
address, and read the code in the server log when using local development mode.

## Documentation

Full documentation lives in [`docs/`](docs/index.md) and on the
[published documentation site](https://williamvdg.me/ucac-certs/).

[Installation](docs/installation.md) · [Manager guide](docs/usage.md) ·
[Configuration](docs/configuration.md) · [Troubleshooting](docs/troubleshooting.md) ·
[Developer guide](docs/development.md)

## Support

Open a [GitHub Discussion](https://github.com/willtheorangeguy/ucac-certs/discussions/new) or file an [issue](https://github.com/willtheorangeguy/ucac-certs/issues/new/choose).

## Contributing

Contributions welcome. See the org-wide [Contributing Guide](https://github.com/willtheorangeguy/.github/blob/main/CONTRIBUTING.md) and [Code of Conduct](https://github.com/willtheorangeguy/.github/blob/main/CODE_OF_CONDUCT.md).

## License

MIT — see [`LICENSE.md`](LICENSE.md).
