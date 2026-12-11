# Profiles
Profiles allow you to define how and when trailers should be downloaded and processed in Trailarr.

Profiles are made up of three things:

- Media Type: {{ version_badge("add", "0.15.0") }} each profile is for movies or for series. See [Movie or Series](#movie-or-series).
- Settings: Audio, Video, File and Search settings
- Filters: Conditions that determine when the profile should be applied to a media item.

!!! tip ""
    This might probably be too much information, you can skip to the [Usage](#usage) section to understand how profiles are used in Trailarr or directly to the [Examples](examples.md) page.

You can create different profiles for different types of media or situations. 

For example, you can create a movie profile with high-quality trailers, a series profile with specific audio settings, or a profile that only applies to media in a certain `language`. A series profile can also download a [trailer for each season](seasons.md).

Profiles are located in the `Settings > Profiles` page of the Trailarr app [http://localhost:7889/settings/profiles](http://localhost:8000/settings/profiles){:target="_blank"}.

!!! tip
    The next sections will explain what each of the settings and filters do, how to create a profile, and how to use profiles in Trailarr.



## Movie or Series {: #movie-or-series }

{{ version_badge("add", "0.15.0") }}

Each profile is for movies or for series, never both. A movie profile matches only movies, and a series profile matches only series. Trailarr checks this before it reads the filters of the profile, so a profile filter does not use `Is Movie` anymore. You set it with the [Media Type](settings/general.md#media-type) setting.

### What the upgrade to v0.15.0 did

The upgrade gave each existing profile a media type. For each profile, it used the first of these that applies:

1. **An `Is Movie` filter.** The profile takes the media type from its value, and the upgrade removes the filter, because the media type does its work now. The two profiles that Trailarr creates on a new install, `Movie Trailers` and `Series Trailers`, have this filter.
2. **A `Connection` filter.** A `Connection` condition with `Equals` that names a Radarr connection makes a movie profile. One that names a Sonarr connection makes a series profile. When the conditions name a Radarr and a Sonarr, they do not decide.
3. **The name of the profile.** A name with `movie`, `movies`, `film` or `films` makes a movie profile. A name with `series`, `tv`, `show`, `shows`, `season` or `seasons` makes a series profile. Only whole words count, and a name with words of both kinds does not decide.
4. **Nothing says which.** The upgrade sets the profile to `Movies` and **disables it**, so that it does not download trailers for the wrong media. The profile gets a `Needs review` mark on the `Profiles` page.

The log of the upgrade names each profile and says why it got its media type.

### Review a disabled profile {: #review-a-disabled-profile }

While a profile has the `Needs review` mark, Trailarr names it in the log each time it starts. To review it:

1. Open the profile from the `Profiles` page. A note at the top says that the profile needs a review.
2. Set the [Media Type](settings/general.md#media-type) to `Movies` or `Series`. The mark goes away.
3. Turn on [Profile Enabled](settings/general.md#profile-enabled).

!!! warning "A profile for movies and series"
    A profile that downloaded trailers for both movies and series must become two profiles. Set the media type of the profile to the kind that has more of its downloads. Then click `Duplicate Profile` and set the copy to the other kind. Each download stays with the profile that made it, and the copy owns no downloads yet. So the copy downloads a trailer for each item that it matches, also for an item that has a trailer from the old profile. Trailarr cannot move a download to another profile. To get no second trailer for these items, give the copy a filter that leaves them out, or keep it disabled.

### View Profiles

A list of existing profiles can be viewed in the `Profiles` page.

Click on any of the profiles to view its details.


### Create Profile

{{ version_badge("upd", "0.15.0") }}

Click `Add New` on the `Profiles` page. A dialog opens:

1. Pick `Movies` or `Series`. This is the [Media Type](settings/general.md#media-type) of the profile.
2. Pick a preset in `Start From`, or keep `Default settings`. See [Presets](#presets).
3. Type a name for the profile.
4. Click `Create`. Trailarr opens the new profile.

The new profile starts **disabled**. It has no filters yet, so it matches every movie or every series. Add its [filters](filters.md), check its settings, and then turn on [Profile Enabled](settings/general.md#profile-enabled).

### Presets {: #presets }

{{ version_badge("add", "0.15.0") }}

A preset changes some settings of a new profile. Every other setting keeps its default value, and you can change each setting later.

| Preset              | What it sets |
|:--------------------|:-------------|
| `Compact 1080p`     | 1080p `H.264` video and `AAC` audio in an `MP4` file. The files are small, and almost every player plays them with no conversion. |
| `Original language` | The [Trailer Language](settings/general.md#original-language) `original`, so each trailer is in the language that its movie or series was made in. The [Search Query](settings/search.md#search-query) gets `{language}`. Needs a [TMDB API key](../tmdb.md). |
| `Extras pack`       | A `Featurette` profile. The featurettes come from TMDB only ([Search YouTube](settings/search.md#search-youtube) off), go into a `Featurettes` folder, and can be up to 20 minutes long. |

### Export and Import {: #export-and-import }

{{ version_badge("add", "0.15.0") }}

To copy a profile to another Trailarr, or to keep a copy of it:

- **Export:** open the profile and click `Export Profile` at the end of the page. Trailarr saves a JSON file, for example `trailarr-profile-movie-trailers.json`.
- **Import:** click `Import` on the `Profiles` page and pick the file. Trailarr creates a new profile from it and opens it. A message says which tags the import created, and which settings it did not know.

What the file holds:

- Every setting of the profile, and its filters. It holds no ids, so the import always creates a new profile, with the same name.
- The **name** of each tag in a [tag filter](filters.md#tag-filters), not its id. The import uses the tag with that name, or creates it.
- A format number and the version of Trailarr that wrote it. A Trailarr that does not know the format refuses the file and tells you to update. A setting from a later version that this version does not know is left out, and the message names it.

The import checks the whole file before it saves anything, so a file that is not valid creates no profile and no tag. A tag filter on a tag that was deleted before the export has no name, so the import refuses it: remove that filter from the file, or type a tag name in it.

### Edit Profiles

To edit an existing profile, click on the relevant profile in the `Profiles` page.

!!! info "Edit Profile Name"
    To edit a profile name, click on the `✏️` (pencil) icon next to the profile name on the profile details page.

!!! tip "Edit the JSON directly"
    You can also edit the profile JSON directly with the `Advanced Editor` button at the very end of the profile details page. This is useful for advanced users who want to edit the profile settings directly.

!!! tip "Duplicate Profile"
    Click `Duplicate Profile` at the end of the profile details page, type a name, and click `Duplicate`. Trailarr creates a new profile with the same media type, settings and filters, and opens it.

### Delete Profiles

To delete a profile, open the Profile edit page and click on the `Delete` button at the top right corner.

!!! warning "Downloads are owned by the profile that made them"
    {{ version_badge("upd", "0.10.0") }}
    Deleting a profile does not delete its downloaded trailers, but the ownership link is lost — its downloads show their profile as `Deleted`. If you later create a similar profile, the new profile does not own those downloads and **will download its own trailers** for all matching media. Prefer editing an existing profile over deleting and recreating it.


## Usage

Trailarr uses profiles as follows:

- When downloading a trailer from the UI. A dialog will appear allowing you to select a profile from existing profiles. Filters will not be applied in this case, but a movie needs a movie profile and a series needs a series profile.
- When running the `Download Missing Trailers` task (which runs periodically). {{ version_badge("upd", "0.10.0") }}
    - If no profiles are available, the task will not run.
    - The task finds all profiles of the media type of each monitored media item that match all their filters, in order of [priority](settings/general.md#priority) (lowest number first).
    - {{ version_badge("add", "0.15.0") }} A series profile with [Video For Each Season](settings/general.md#video-for-each-season) wants one video for each season. See [Season Trailers](seasons.md).
    - A matching profile only downloads if it does not already **own a downloaded video** for that media item. Downloads are tracked per profile — a profile that already has its video never downloads again, so media can stay monitored forever without being re-downloaded.
    - If a trailer already exists on disk that Trailarr is not tracking, the matching profile with the lowest priority number claims it instead of downloading a duplicate.
    - Failed downloads back off before retrying: 1 day after the first failure, then 2 days, then 4, capped at weekly per media + profile. A successful download (including a manual one) resets the backoff.
    - Media items that do not match any profiles will not be processed.
    - Media items that match a profile but do not have a valid Media folder or have `monitor` set to `false` will not be processed.

The next sections will explain the settings and filters available in profiles. You can instead skip to the [Examples](examples.md) page to see some examples of profiles and how they can be used.


!!! tip "Multiple Profiles - Multiple Downloads"
    You can create multiple profiles to download multiple videos for the same media item — each matching profile downloads (and keeps track of) its own video. For example, one profile for a Spanish trailer and another for an English trailer will download both for every media item that matches both profiles.

    {{ version_badge("upd", "0.10.2") }} The old `Stop Monitoring` option has been removed — multiple profiles are the supported way to get multiple videos. See [Stop Monitoring](settings/general.md#stop-monitoring).


!!! help "Trailarr is evolving"
    Trailarr is still evolving and the profiles feature is still being developed. If you have any suggestions or feedback, please join our [Discord server](https://discord.gg/KKPr5kQEzQ){:target="_blank"} and join the discussion.

    Since `v0.15.0` a series profile can download a [trailer for each season](seasons.md).

    Since `v0.14.0` a profile has a [Video Type](settings/general.md#video-type), so it can download Featurettes, Clips, Teasers and other extras from TMDB. See [Example 5](examples.md#example-5-featurettes-profile).