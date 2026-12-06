# Season Trailers

{{ version_badge("add", "0.15.0") }}

A series profile can download one video for each season of a series. Many series have a trailer for each season, and Plex and Jellyfin can show a video in the folder of its season.

## Turn it on

1. Open a profile with the [Media Type](settings/general.md#media-type) `Series`, or create one.
2. Turn on [Video For Each Season](settings/general.md#video-for-each-season).
3. Make sure that Trailarr has a [TMDB API key](../tmdb.md). The videos of a season come from TMDB.

Turning on `Video For Each Season` turns [Search YouTube](settings/search.md#search-youtube) off. See [Search YouTube for a season](#search-youtube-for-a-season).

!!! tip "A trailer for the series and a trailer for each season"
    One profile downloads either one video for the whole series or one video for each season. To get both, use two series profiles: one with `Video For Each Season` off, and one with it on.

## Which seasons

The profile wants a video for each season from season 1 to the `Season Count` of the series. Sonarr gives the season count. For a series from Plex only, Trailarr counts the seasons in the Plex library.

- **Season 0 (Specials) is not included.** Anime and other series with many specials get videos for their numbered seasons only.
- **A series with no seasons** (an announced series, for example) wants nothing.
- **A new season** adds one more video to download. Trailarr finds it at the next run of the `Download Missing Trailers` task.
- **A season count that becomes smaller** removes nothing. The video of a season that is no longer counted stays on disk, and Trailarr does not download it again.

## Where the videos come from

Each season has its own list of videos on TMDB. The `Refresh Video Lists` task asks TMDB for the list of each season, but only for a series that an enabled profile with `Video For Each Season` matches. This keeps the number of TMDB calls small: one call for each season of each such series.

The profile downloads the first video of the season list that suits it: the [Video Type](settings/general.md#video-type) and the [Trailer Language](settings/general.md#trailer-language) of the profile apply. When TMDB lists no such video for a season, that season waits. It does not fail, and it does not back off. Trailarr asks TMDB again every seven days.

!!! note "A new season can wait up to seven days"
    Trailarr asks TMDB about a series again after seven days. A season that starts in the meantime waits until the next refresh of the series.

### Search YouTube for a season {: #search-youtube-for-a-season }

You can turn [Search YouTube](settings/search.md#search-youtube) on again for a profile with a video for each season. A season searches only when the [Search Query](settings/search.md#search-query) has the `{season_number}` placeholder, for example:

```text
{title} season {season_number} trailer
```

Without `{season_number}`, the search query is the same for each season, and the search would find the trailer of the whole series for each one. So without it, each season waits for TMDB, and the profile page shows a note.

## Where the files go

Trailarr puts the video of a season in the folder of that season, inside the series folder. When [Folder Enabled](settings/file.md#folder-enabled) is on, the type folder (for example `Trailers`) goes inside the season folder:

```text
/tv/Arcane (2021)/
├── Season 01/
│   ├── Arcane - S01E01.mkv
│   └── Trailers/
│       └── Arcane (2021)-trailer.mkv
└── Season 02/
    └── Trailers/
        └── Arcane (2021)-trailer.mkv
```

When `Folder Enabled` is off, the video goes into the season folder itself.

Trailarr uses the season folder that the series already has, whatever its name: `Season 1`, `Season 01` or `S01`, in upper or lower case. When the series has no folder for the season, Trailarr creates `Season 01`, `Season 02` and so on.

Use `{season_number}` in the [File Name](settings/file.md#file-name) to put the season in the name too, for example `{title} S{season_number:02}-{video_type}.{ext}`.

## Season files that are on disk already

When Trailarr scans the disk, it reads the season from the folder of a file: a file in `Season 02/Trailers/` is a video of season 2. A profile with `Video For Each Season` takes one file for each season. A second file of the same season is an extra, and no profile owns it. So a season video that you saved yourself before the upgrade is not downloaded again.

## Turning the setting on or off

Nothing is deleted when you change this setting.

- **On:** the videos that the profile has for a whole series stay on disk, and the profile keeps them. They do not count for a season, so each season downloads its own video.
- **Off:** the season videos stay on disk, and the profile keeps them. The profile then wants one video for the whole series again.

The [Skip if Plex Trailer](settings/plex.md#skip-if-plex-trailer) setting does not apply to a profile with a video for each season. Plex says nothing about the trailer of one season.

## Download a season by hand

On the media details page of a series, the `Download` and `Search` buttons open a profile dialog. When you pick a profile with `Video For Each Season`, the dialog also asks for a season.

The [Known videos](../../library/media-details/index.md#known-videos) list marks a video of a season with `Season N`. Such a video is offered only to a profile with a video for each season, and a video of the whole series only to the other profiles.

A batch download from the Edit view of a library page does not offer a profile with a video for each season, because a batch has no season to pick for each series.

## The Download Profiles section

The [Download Profiles](../../library/media-details/index.md#download-profiles-section) section of the media details page shows a profile with a video for each season on one row. The row says how many seasons need a video. Click `Seasons` below it to see the state of each season, and why a season waits.

## Player support

Both Plex and Jellyfin read a type folder inside a season folder. Each has limits:

- **Plex** shows the extras of a season only when the library has the `Use local assets` and `Find extras` options on. Not every Plex app shows the extras of a season. See the [Plex article on TV extras](https://support.plex.tv/articles/local-files-for-tv-show-trailers-and-extras/){:target="_blank"}.
- **Jellyfin** reads a `trailers` folder inside a season folder. Users report that the extras of a season can fail to show when the library option `Automatically merge series that are spread across multiple folders` is on. See the [Jellyfin shows page](https://jellyfin.org/docs/general/server/media/shows){:target="_blank"}.
