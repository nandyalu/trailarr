
Trailarr automatically adds 2 Profiles when you first install it:

- **Movie Trailers**
- **Series Trailers**

These profiles are created with the default settings and filters, and can be edited or deleted as needed. You can also create your own profiles from scratch or duplicate these profiles to create new ones.

Let's go over these to understand how they work and also explain the Filters.

## Example 1: Movie Trailers Profile
The **Movie Trailers** profile downloads trailers for movies. Its [Media Type](settings/general.md#media-type) is `Movies`, it has the default settings from the [Settings](./settings/general.md) section, and it has no filters.

### Result
The **Movie Trailers** profile applies to all movies. When the `Download Missing Trailers` task runs, it downloads a trailer only for movies where this profile does not already have one. A profile that already owns a downloaded trailer never downloads again.

!!! note "No `Is Movie` filter anymore"
    {{ version_badge("upd", "0.15.0") }}
    Before `v0.15.0`, this profile had the filter `Is Movie` `Equals` `true`. A profile now has a media type, so the upgrade removed the filter and set the media type to `Movies`. See [Movie or Series](index.md#movie-or-series).

!!! note "No `Trailer Exists` filter anymore"
    {{ version_badge("upd", "0.11.0") }}
    Older versions used a `Trailer Exists = false` filter here to prevent re-downloads. Trailarr tracks downloads per profile since `v0.10.0` and prevents re-downloads automatically. The filter was removed in `v0.11.0`.

## Example 2: Series Trailers Profile

The **Series Trailers** profile downloads trailers for TV series. Its [Media Type](settings/general.md#media-type) is `Series`, it has the default settings, and it has no filters.

One setting is different from the **Movie Trailers** profile: `Folder Enabled` is `true`, so series trailers are saved in a `Trailers` folder inside the series folder.

### Result
The **Series Trailers** profile applies to all TV series. When the `Download Missing Trailers` task runs, it downloads one trailer for each series where this profile does not already have one. To get a trailer for each season too, see [Example 7](#example-7-season-trailers-profile).

## Example 3: Spanish Movie Trailers Profile

- Click `Add New` on the `Profiles` page, pick `Movies`, name the profile `Spanish Movie Trailers`, and click `Create`.
- Set the below `Filter`s:

    | ID    | Filter By        | Condition         | Filter Value        |
    |:-----:|:----------------:|:-----------------:|:-------------------:|
    | 1     | Language         | Equals            | Spanish             |

- Change the following `Settings`:

    - Leave `Priority` at `0`. Both profiles download their own trailer for a Spanish movie, so the priority does not pick one of them. It only decides which profile goes first, and which one claims a trailer that is already on disk — see [Priority](settings/general.md#priority).
    - Set `Include Words in Title` to `Español`.
    - Set `Search Query` to `{title} {year} {is_movie} Tráiler en español`.
    - Set `Always Search` to `true`.
    - Set `Profile Enabled` to `true`.

!!! info ""
    Make sure to save the `Include Words in Title` and `Search Query` settings by clicking the `✔` (tick) icon next to the settings.

!!! tip "NOT a foolproof solution"
    This profile is not a foolproof solution to download only Spanish trailers, as it relies on:
    
    - `Language` field in Radarr/Sonarr to be set correctly. If the language is not set to Spanish, this profile will not match.
    - The `Include Words in Title` setting to match the title of the trailer. If the trailer does not have the word `Español` in its title, it will not be downloaded.
    - The `Search Query` setting to return Spanish trailers. If search results does not contain any Spanish trailers, OR if there are no Spanish trailers available, this profile will not download any trailers.

## Example 4: "Missing 1080p Trailer" View Filter

{{ version_badge("add", "0.11.3") }}

This example is a **view filter**, not a profile — it changes what the library pages show, and downloads nothing. It uses the [Download Filters](./filters.md#download-filters-view-filters-only) family to find media whose best trailer is below 1080p, so you can review and re-download them.

- Open the **Filters** dropdown on the Home, Movies, or Series page and click `Add New Filter`.
- Name the filter `Below 1080p`.
- Set the below `Filter`s:

    | ID    | Filter By             | Condition         | Filter Value        |
    |:-----:|:---------------------:|:-----------------:|:-------------------:|
    | 1     | Has Downloads         | Equals            | true                |
    | 2     | Download Resolution   | Less Than         | 1080                |

- Click `Create`. The view now lists every media item that has a trailer, where at least one downloaded trailer is below 1080p.

Two more quick recipes with the same fields:

- **Deleted trailer files**: `Download File Missing` `Equals` `true` — download records whose file was deleted from disk.
- **Owned by one profile**: `Download Profile` `Equals` + pick a profile — media whose downloads came from that profile.

## Example 5: Featurettes Profile

{{ version_badge("add", "0.14.0") }}

A profile that downloads the featurettes of your movies next to their trailers. It needs a [TMDB API key](../tmdb.md).

- Click `Add New` on the `Profiles` page and pick `Movies`.
- {{ version_badge("upd", "0.15.0") }} In `Start From`, pick the `Extras pack` [preset](index.md#presets).
- Name the profile `Movie Featurettes`, and click `Create`.

The preset sets these settings for you:

- `Video Type` is `Featurette`. A featurette comes from TMDB only, so `Search YouTube` is off.
- `Maximum Duration` is `1200`, because a featurette often runs longer than a trailer.
- `Folder Enabled` is `true`. The default `Folder Name` is `{video_type}`, so the file lands in a `Featurettes` folder that Plex and Jellyfin read.
- The default `File Name` is `{title} ({year})-{video_type}.{ext}`, so the file name ends in `-featurette`.

Then set `Profile Enabled` to `true`.

### Result

For every movie, this profile downloads the first featurette that TMDB lists, next to the trailer that the [Movie Trailers](#example-1-movie-trailers-profile) profile downloads. A movie that TMDB lists no featurette for waits, and its media details page says so. One profile downloads one featurette per movie.

!!! tip "Had a profile with `featurette` in its search query?"
    See [Switch an extras profile](settings/general.md#switch-an-extras-profile). Set its `Video Type` instead of making a new profile, and its existing files stay with it.

## Example 6: Trailers for Tagged Media

{{ version_badge("add", "0.15.0") }}

Download trailers only for the movies that you tagged `Favourites`. See [Tags](../../library/tags.md) to tag your media.

- Open the **Movie Trailers** profile.
- Click `Add/Edit Filters` and set the below `Filter`s:

    | ID    | Filter By        | Condition         | Filter Value        |
    |:-----:|:----------------:|:-----------------:|:-------------------:|
    | 1     | Tags             | Contains          | Favourites          |

### Result

The profile downloads trailers only for movies with the tag `Favourites`. When you tag another movie, the next `Download Missing Trailers` run downloads its trailer. A movie without the tag keeps the trailers that it has. The [Download Profiles](../../library/media-details/index.md#download-profiles-section) section of its media details page says that the filters of the profile do not match it.

## Example 7: Season Trailers Profile

{{ version_badge("add", "0.15.0") }}

A profile that downloads one trailer for each season of each series, next to the series trailer of [Example 2](#example-2-series-trailers-profile). It needs a [TMDB API key](../tmdb.md).

- Click `Add New` on the `Profiles` page, pick `Series`, name the profile `Season Trailers`, and click `Create`.
- Change the following `Settings`:

    - Set `Video For Each Season` to `true`. Trailarr turns `Search YouTube` off.
    - Set `Folder Enabled` to `true`, so each trailer goes into a `Trailers` folder inside its season folder.
    - Set `Profile Enabled` to `true`.

### Result

For each series, this profile downloads the first trailer that TMDB lists for each season, from season 1 to the last season, into `Season 01/Trailers/`, `Season 02/Trailers/` and so on. A season that TMDB lists no trailer for waits. See [Season Trailers](seasons.md).
