# 

![Trailarr Logo](https://raw.githubusercontent.com/nandyalu/trailarr/main/assets/images/trailarr-full-primary-512-lg.png)

<hr>

<p align="center">
  <a href="https://www.python.org/" target="_blank"><img src="https://img.shields.io/badge/python-3.13-3670A0?style=flat&logo=python" alt="Python"></a>
  <a href="https://fastapi.tiangolo.com" target="_blank"><img src="https://img.shields.io/badge/FastAPI-0.165.2-009688.svg?style=flat&logo=FastAPI" alt="FastAPI"></a>
  <a href="https://angular.dev/" target="_blank"><img src="https://img.shields.io/badge/angular-22.3.3-%23DD0031.svg?style=flat&logo=angular" alt="Angular"></a>
  <a href="https://github.com/nandyalu/trailarr?tab=GPL-3.0-1-ov-file" target="_blank"><img src="https://img.shields.io/badge/License-GPLv3-blue.svg" alt="License: GPL v3"></a>
</p>

<p align="center">
  <a href="https://github.com/nandyalu/trailarr/actions/workflows/docker-build.yml" target="_blank"><img src="https://github.com/nandyalu/trailarr/actions/workflows/docker-build.yml/badge.svg" alt="Docker Build"></a>
  <a href="https://github.com/psf/black" target="_blank"><img src="https://img.shields.io/badge/code%20style-black-000000.svg" alt="Code style: black"></a>
  <a href="https://www.codefactor.io/repository/github/nandyalu/trailarr" target="_blank"><img src="https://www.codefactor.io/repository/github/nandyalu/trailarr/badge" alt="CodeFactor"></a>
  <a href="https://hub.docker.com/r/nandyalu/trailarr/" target="_blank"><img src="https://img.shields.io/docker/pulls/nandyalu/trailarr?logo=docker&label=pulls" alt="Docker Pulls"></a>
  <a href="https://github.com/nandyalu/trailarr/issues" target="_blank"><img src="https://img.shields.io/github/issues/nandyalu/trailarr?logo=github" alt="GitHub Issues"></a>
  <a href="https://github.com/nandyalu/trailarr/commits/" target="_blank"><img src="https://img.shields.io/github/last-commit/nandyalu/trailarr?logo=github" alt="GitHub last commit"></a>
</p>


Trailarr is a self-hosted app to download and manage trailers for your media libraries.

GitHub: [https://github.com/nandyalu/trailarr/](https://github.com/nandyalu/trailarr/){:target="_blank"}

Docker Hub: [https://hub.docker.com/r/nandyalu/trailarr/](https://hub.docker.com/r/nandyalu/trailarr/){:target="_blank"}

Documentation: [https://nandyalu.github.io/trailarr](https://nandyalu.github.io/trailarr/)

Reddit: [https://www.reddit.com/r/trailarr](https://www.reddit.com/r/trailarr/)

Discord: [https://discord.gg/KKPr5kQEzQ](https://discord.gg/KKPr5kQEzQ){:target="_blank"}

## Showcase

<video src="https://github.com/nandyalu/trailarr/raw/dev/assets/videos/trailarr-showcase.mp4" controls width="100%" preload="metadata"></video>

## Features

- Connect multiple Radarr, Sonarr, and Plex instances.
- Download trailers automatically and save them next to your media.
- Use TMDB as an option to find the official trailers for each movie and series.
- Download other video types too: teasers, clips, featurettes, and more.
- Download one trailer for each season of a series.
- Detect existing trailers and skip duplicates.
- Skip Plex Pass trailers that meet a minimum resolution.
- Use Plex naming conventions by default. Emby and Jellyfin also work.
- Use separate profiles for movies and series to control quality, format, and processing. Start a profile from a preset, or export and import profiles as JSON files.
- Tag your media, and use the tags in filters and profiles.
- Convert videos with hardware acceleration (NVIDIA, Intel, and AMD).
- Trim trailers and remove silence from them.
- Send notifications to Discord, Telegram, and many other services through Apprise.
- See a history of events, like the History page in Radarr and Sonarr.
- Find setup problems with the Connection Doctor and the Health page.
- Browse your library and manage trailers in a web UI.

> Let us know that you appreciate the project by giving us a ⭐ on [GitHub](https://github.com/nandyalu/trailarr){:target="_blank"}.

## Installation & Setup

See the [Installation Guide](https://nandyalu.github.io/trailarr/getting-started/02-installation/) for full instructions. Available methods:

- **Docker Compose** ⭐ — recommended for most users, easiest to set up and update
- **Direct Install** — native installer script for Linux, macOS, and Windows
- **Build and Install** — fully manual setup for custom environments or contributors
- **Unraid** — community template available

Community video by [AlienTech42](https://www.youtube.com/@AlienTech42){:target="_blank"} covering installation and setup on Unraid:

[![Setting up Trailarr - AlienTech42](https://img.youtube.com/vi/Hz31zWEtY5k/maxresdefault.jpg)](https://www.youtube.com/watch?v=Hz31zWEtY5k "Setting up Trailarr - AlienTech42"){:target="_blank"}

## Dependencies

Trailarr is built using the following libraries and tools:

| Tool / Library | Used For | Link |
|---|---|---|
| Angular | Frontend UI framework | [angular.dev](https://angular.dev/){:target="_blank"} |
| FastAPI | Backend REST API framework | [fastapi.tiangolo.com](https://fastapi.tiangolo.com){:target="_blank"} |
| FFmpeg | Video processing and conversion | [ffmpeg.org](https://ffmpeg.org/){:target="_blank"} |
| Python-ffmpeg | Python docker image with yt-dlp, ffmpeg and hardware acceleration drivers pre-installed | [github.com/nandyalu/python-ffmpeg](https://github.com/nandyalu/python-ffmpeg){:target="_blank"} |
| Quiv | Background task scheduler | [nandyalu.github.io/quiv](https://nandyalu.github.io/quiv/){:target="_blank"} |
| yt-dlp | Trailer downloading from video sites | [github.com/yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp){:target="_blank"} |
| Zensical | Documentation | [zensical.org](https://zensical.org/){:target="_blank"} |


## Support

We tried to cover most topics in the [Docs](https://nandyalu.github.io/trailarr/) and also have a [FAQ](https://nandyalu.github.io/trailarr/troubleshooting/faq/) section, try those first. 

If you still need help, please use the below:

- [Discord](https://discord.gg/KKPr5kQEzQ){:target="_blank"}
- [Reddit](https://www.reddit.com/r/trailarr){:target="_blank"}

> **Note:** We suggest **not** using GitHub issues for support requests, but won't stop you if you do!


## Issues

If you encounter any bugs/issues, please create an issue on the [GitHub repository](https://github.com/nandyalu/trailarr/issues){:target="_blank"} or post on our [Discord Server](https://discord.gg/KKPr5kQEzQ){:target="_blank"}.

## Roadmap

Trailarr is on its way to v1.0.0. The [Roadmap to v1.0.0](https://nandyalu.github.io/trailarr/references/roadmap/) page in the docs gives the full plan. The [Release Notes](https://nandyalu.github.io/trailarr/release-notes/2026/) tell you what each version added.

Next:

- [ ] **v1.0.0**: A new Issues section shows all the items that need your attention in one place. Examples are downloads that fail again and again, monitored media that no profile matches, and folders that Trailarr cannot get to.


If you have any suggestions or ideas for new features, please feel free to reach out on [Discord](https://discord.gg/KKPr5kQEzQ){:target="_blank"}. We are always looking for ways to improve the project.

## Contributing

Contributions are welcome! Please see the [Contributing](https://nandyalu.github.io/trailarr/references/contributing/) guide for more information.

We are looking for backend (Python) and frontend (Angular) developers to help with the project. If you are interested, please contact us on [Discord](https://discord.gg/KKPr5kQEzQ){:target="_blank"}.

## License

Made with ❤️ by [nandyalu](https://github.com/nandyalu){:target="_blank"}

Copyright © 2024 - present nandyalu

This project is licensed under the terms of the GPL v3 license. See [GPL-3.0 license](https://github.com/nandyalu/trailarr?tab=GPL-3.0-1-ov-file) for more details.

## Disclaimer

For important legal information about using Trailarr, please refer to our [Legal Disclaimer](https://nandyalu.github.io/trailarr/references/legal-disclaimer/).
