# Explore process groups

!!! abstract "Summary"
    When imported samples record more than one processing step or tool, the
    **Process selection** matrix lets you include or omit spectra by material,
    batch, step, tool or time, and save only the selected rows with their
    aligned spectra, targets and metadata.

After importing a ZIP or opening My Dataset, **Process selection** appears when
complete typed sample metadata records more than one processing step or tool.
Click matrix groups to include or omit their spectra. Filter material, batch,
step, tool or recorded UTC time. Hover a group for its source and time range.
Missing metadata stays unrecorded; filenames and sample labels do not establish
genealogy or segment identity.

In **Load → Files or ZIP**, the preview and **Add to My Dataset** use the selected
sample IDs. Native import saves a portable dataset snapshot containing only
those rows, with aligned spectra, targets, units and metadata. Original files
remain unchanged until every requested selection has been validated.

On **My Dataset**, the matrix first changes the comparison preview. **Use
selection in Data Portfolio** transfers membership to the existing sample
inclusion controls. Select compatible Data Views, then name and save the
portfolio through the normal controls. Existing source exclusions cannot be
restored by this panel. Workflow modeling uses the saved canonical portfolio,
not an unsaved display filter.

This is a bounded, generic exploration panel inspired by the Steps Selection
matrix in public PR156. It does not infer process intervals, recipes or segment
boundaries, and has no OES-specific parser or workflow dependency. It builds on
the v0.7.5 measurement import's exact IDs, typed sample table and specimen-safe
baseline rather than replacing those authorities.

The first version supports complete sources with at most 10,000 observations
per file, up to 100 displayed batch rows and 40 step/tool columns. Filters can
narrow larger matrices; Select all includes recorded groups outside the display
window. Sources lacking exact unique sample IDs retain their existing preview.
Supported metadata columns are `material`/`sample_type`,
`batch_id`/`wafer_id`/`lot_id`/`specimen_id`,
`processing_step`/`measurement_step`/`step_id`/`segment_id`,
`metrology_tool`/`instrument`/`equipment_id`/`tool_id`, and
`timestamp_utc`/`timestamp`/`acquired_at`/`time_utc` (first present column wins).
A time filter omits missing or unparseable times. These are display mappings;
they do not grant specimen independence or redefine scientific metadata.
