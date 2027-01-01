# Download Manager

[Visual tour](../Visual_Tour.md#model-managers)　/　[Smart Model Loader](Models.md#smart-model-loader)　/　[Registry Manager](Registry.md)

Use **RvTools → RvTools Download Manager** or the download icon in the sidebar to choose individual files from CivitAI or Hugging Face. To put a file directly into a loader, [open the manager from that field](#fill-a-loader-field) instead.

[Inspect a source](#inspect-a-source) · [Choose destinations](#choose-where-files-go) · [Start transfers](#start-and-review-transfers) · [Fill a loader field](#fill-a-loader-field)

## Inspect a source

In **Files**, select the provider, enter the **Locator** and click **Get File List**. You can explore the list without starting a download. The screenshots use a sample repository called `example/north-pier`. Use your own repository or model link to follow along.

| Provider | What to enter |
|---|---|
| Hugging Face | An `owner/repository` name or a repository or file URL. **Revision** accepts a branch, tag or commit. |
| CivitAI | A model-version link, download URL, AIR reference or SHA-256. For a model with multiple versions, copy the link for the exact version. |

[![Download Manager showing the source fields and three selected files from an example repository](../images/controls/download-files.webp)](../images/controls/download-files.webp)

<details>
<summary>Read the numbered notes for the Files tab</summary>

1. **Choose a provider**　Choose CivitAI or Hugging Face in Files. The provider determines which links and IDs work.
2. **Locator and revision**　For Hugging Face, enter owner/repository. Set a branch, tag or commit if you need a specific revision.
3. **Get File List**　Inspect the available files and their sizes. This step only reads the provider listing.
4. **Select files**　Tick only the files you need. The header checkbox selects supported files on the current page.
5. **Check each row**　Read the size and expected digest. Scroll right to check the destination for each file.
6. **Add to queue**　Confirm the count before adding your selection. These three jobs will wait for you to start them.

</details>

When a CivitAI link, AIR or SHA-256 identifies a specific file, the default sort puts matching rows first and marks them **Matches your locator**. Check the filename and precision before ticking the box.

**Missing a file?** Clear Search, turn off **Compatible only** and enable **Unsupported / informational**. With both filters on, the list includes unverified files in compatible formats. Read the reason beside a disabled row. Files without a verifiable identity or compatible destination cannot be queued. If the inspection expires, click **Get File List** again and recheck the selection.

## Choose where files go

Scroll the file table to the right. Choose a **Destination category** for any ambiguous row, then check its **Destination folder**. Here the three selected files share the subfolder name `NorthPier` but go into three different model folders.

[![The right side of the file list showing separate checkpoint, VAE and LoRA destinations](../images/controls/download-destinations.webp)](../images/controls/download-destinations.webp)

<details>
<summary>Read the numbered notes for destination settings</summary>

1. **Destination category**　Choose the model type the loader expects. This determines which folders are available.
2. **Destination folder**　Choose a registered folder in that category. Check the folder carefully when several locations have similar names.
3. **Safe subfolder**　NorthPier creates a subfolder under each selected destination. Leave it empty to use the folder itself.
4. **Local filename**　This LoRA arrives as harbor.safetensors. Keep the correct extension when changing a name.
5. **Conflict policy**　Rename keeps both files if the name is taken. Skip keeps the existing file. Overwrite replaces it.

</details>

The selected LoRA has the remote name `harbor-lora.safetensors` and the local name `harbor.safetensors`. With **rename**, a name collision produces a second filename. With **skip**, the existing file stays in place even if its contents differ. Choose **overwrite** only when you intend to replace that file.

## Start and review transfers

Click **Add Selected to Queue** in Files. Open **Queue**, select the jobs and check their destinations. **Start Selected** begins the transfers. The example stops at `ready` so you can see exactly what will be downloaded.

[![Queue view with three ready jobs, destination paths, Start Selected and bundle controls](../images/controls/download-queue.webp)](../images/controls/download-queue.webp)

<details>
<summary>Read the numbered notes for the download queue</summary>

1. **Start Selected**　Tick the jobs you want, then start them. A ready job has a destination but has not started transferring.
2. **Queue**　Switch here after adding files. This list persists when you close the manager.
3. **Bundles**　Export selected jobs to JSON. Import a bundle to prepare the same files for download on another setup.
4. **Destination**　Check the registered folder, relative path and conflict policy together. The checkpoint, VAE and LoRA each go to a different root.
5. **State and progress**　Follow each transfer here. Refresh Queue reloads the list if you return after a break.

</details>

| What you see | Next action |
|---|---|
| Start Selected is disabled | Select only `ready`, `failed` or `cancelled` jobs. Deselect completed or active rows and check for unconfirmed folders. |
| Unconfirmed folder | Older queues and changes to registered folders can require confirmation. Check the displayed folder and conflict policy, especially **overwrite**. **Confirm folder** records that choice and leaves the job stopped. If the folder is wrong, restore its registration or queue the file again with the correct folder. |
| Destination busy | Retry after model loading and the prompt queue finish. RvTools keeps the staged data for verification. |
| A queued or transferring job | **Cancel** stops that job. **Retry** is available after cancellation or failure. |
| A failed or cancelled job with a retained partial file | Retry the same job to resume where supported. **Delete Partial** discards its unfinished data. A different job can use **rename** to keep both downloads separate. |
| An older job shows **Recover partial** | Check the folder, filename and partial size. Use **Recover partial** only if you recognize the unfinished file as part of this download. You can then **Retry** or **Delete Partial**. If the file belongs to another download, leave it in place and use a different destination. |
| A folder is no longer registered | **Remove Selected** forgets the inactive job. Any files in the missing folder stay there. |
| A completed job | Check the destination and local SHA-256. **Remove Selected** clears the queue record and leaves the downloaded file on disk. |
| Skipped · existing file matches source | The existing file passed verification and can fill the selected loader field. |
| Skipped · existing file differs from source | The original file stays in place and the loader field stays unchanged. Add the file again with **rename** to keep both versions. |

**Export Bundle** saves up to 128 selected jobs in a JSON file. The 1 MiB request limit includes the import wrapper. For larger selections, export several bundles. The weights stay on disk. **Import Bundle** adds jobs in the ready state using locally registered folders. Review each destination and conflict policy before starting.

## Fill a loader field

In [Smart Model Loader](Models.md#smart-model-loader), expand **Source / integrity** below the model field and click **Open in Download Manager**. If the field already has a source reference, the manager inspects it on opening. Check the target named above Search.

[![A Download Manager opened from Smart Model Loader with the checkpoint selected under Use in caller](../images/controls/download-caller.webp)](../images/controls/download-caller.webp)

<details>
<summary>Read the numbered notes for Use in caller</summary>

1. **Use in caller**　This column appears when you open the manager from a loader field. Use the round button to choose its file.
2. **Compatible files**　Pick a category accepted by that field. Here the loader expects a checkpoint.
3. **Queue selection**　The square checkboxes select files to download. Here the checkpoint is both selected and marked for the loader.
4. **Other files**　You can queue other components together. Only the chosen compatible file can fill the original field.

</details>

When several selected files fit the field, pick one with the round **Use in caller** control. Add the selection to the queue and start it as usual. Keep the workflow open and leave the target field unchanged. RvTools fills it after the file passes verification. If you opened the manager from the sidebar, select the downloaded file in the loader yourself.

If CivitAI supplies a verified file hash without an AIR reference, the loader receives the local filename and hash. Keep the model link if you plan to download it again on another machine.

[↑ Download Manager](#download-manager)　·　[Provider credentials](../Installation.md#configure-a-new-installation)　·　[Next · Registry Manager →](Registry.md)
