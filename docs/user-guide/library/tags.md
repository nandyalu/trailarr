# Tags

{{ version_badge("add", "0.14.4") }}

Tags are your own labels for media items. For example, put a `Reviewed` tag on each item after you check its trailer. Then filter a view to see the items that you did not review yet.

Tags belong to you. Trailarr never creates, renames or deletes a tag, and no task adds a tag to an item or takes it off. A sync with Radarr, Sonarr or Plex does not change your tags either. When Radarr or Sonarr removes an item that Plex still has, the item keeps its tags.

## Create a tag

You can create a tag in three places:

- **Settings > Tags**: type a name and click `Add Tag`.
- **The details page of a media item**: click `Add Tag`, type a name in the `New tag` box and click `Add`. Trailarr creates the tag and puts it on the item.
- **The Edit view of a library page**: click `Tag`, select `New tag…` and type a name. Trailarr creates the tag and puts it on the selected items.

A tag name can have at most 50 characters. Trailarr removes the spaces at the start and at the end, and changes each run of spaces to one space. The case of the letters does not make a different tag: `Reviewed` and `reviewed` are one tag. On the details page and in the Edit view, if you type the name of a tag that exists, Trailarr uses that tag. In **Settings > Tags**, Trailarr refuses the name and tells you that the tag exists.

## Tag many items at once

1. On the Home, Movies or Series page, click `Edit`. See [Edit View](index.md#edit-view).
2. Select the media items.
3. Click `Tag`, select the tag and click `Add Tag`. Or click `Untag`, select the tag and click `Remove Tag`. The `Untag` dialog lists only the tags that the selected items have.

Trailarr changes all the selected items in one request, so a large selection is fast.

## Tag one item

On the [details page](media-details/index.md) of a media item, the `Tags` row shows the tags of the item. Click the `×` on a tag to take it off the item. Click `Add Tag` to put a tag on the item.

## See the tags in a view

The **Expanded** and **Table** views can show the tags of each item. Open `Configure Fields` and turn on `Tags`. See [Views](index.md#views).

## Filter by tag

Create a view filter with the `Tags` field. It is in the `Media` group of the filter editor. See [Tag Filters](../settings/profiles/filters.md#tag-filters).

| Condition | Matches a media item that |
|:----------|:--------------------------|
| `Contains` | has the selected tag. |
| `Not Contains` | does not have the selected tag. |
| `Is Empty` | has no tags. |
| `Is Not Empty` | has at least one tag. |

A filter stores the tag itself, not its name. So when you rename a tag, the views that use it keep working.

!!! note "Tags in Trailer Profiles"
    {{ version_badge("add", "0.15.0") }}
    A Trailer Profile can filter on tags too, so that it downloads trailers only for the items with a tag. See [Example 6](../settings/profiles/examples.md#example-6-trailers-for-tagged-media).

## Rename or delete a tag

Go to **Settings > Tags**.

- **Rename:** click the pencil, type the new name and press `Enter`. The items keep the tag, and the views that use it keep working.
- **Delete:** click the bin. The dialog says how many items have the tag. When you confirm, Trailarr deletes the tag and takes it off those items. Trailers and media items do not change. The filter editor shows the deleted tag as `Deleted [id]`. No item has a deleted tag, so a `Contains` filter on it matches no item, and a `Not Contains` filter on it matches every item. Edit or delete the views that use it.
