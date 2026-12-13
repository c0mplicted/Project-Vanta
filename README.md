# Vanta

Free Windows video processing app for preparing high quality, smooth exports.

This repository contains Vanta's application source. The installer and large third-party runtime tools are distributed separately through GitHub Releases once a release has been prepared and reviewed.

## Project status

The current local build is Vanta 4.3.6 with the ECLIPSE V2 processing engine. Online update checks are not connected yet. No installer has been published from this repository.

## Source layout

- `Vanta.pyw` starts the app.
- `toolkit/` contains the processing pipeline and desktop interface.
- `LICENSE` contains the project's GPLv3 license.
- `OQM-LICENSE.txt` and `THIRD_PARTY_NOTICES.md` include currently recorded third-party notices.

The packaged Windows app also uses external tools and libraries. Their versions, license notices, and corresponding source materials must be documented for each public installer release.

## Privacy

Video files are processed locally by Vanta. Do not commit personal videos, exports, account details, or local settings to this repository.

