# Radio firmware

The sketch owns bounded request parsing and serial replies. RadioJobs owns radio stack calls and their timing. Keep control commands responsive during observation. The worker and serial loop synchronize complete frames; a driver callback must not block serial control. Explicitly document when cancellation takes effect and whether a long-lived peripheral survives the job.

Build for the pinned board configuration before claiming support. Identify the intended physical board and check an existing recovery image before replacing firmware. Preserve raw images outside version control. Qualify an image on hardware before claiming that image ran an experiment.
