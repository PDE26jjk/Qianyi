## ADDED Requirements

### Requirement: Independent animation ranges
The add-on SHALL preserve every frame outside a recorded range and guard sequential simulation from seeks, reverse steps and loop wrap.

#### Scenario: Insert a segment before another
- **WHEN** frames 40 through 50 are recorded and the artist then records frames 1 through 10
- **THEN** both ranges are playable and no samples are invented for the gap

#### Scenario: Overwrite or seek
- **WHEN** recording replaces a portion of an earlier range
- **THEN** only written frames change, the displaced continuation is marked stale and a nonsequential seek stops recording before any write

### Requirement: Cache management
The add-on SHALL expose ranges and timeline marks, clear all or strictly later frames on explicit request, and support optional project-relative storage.

#### Scenario: Reopen a disk recording
- **WHEN** the artist reopens the saved project and enables playback
- **THEN** compatible cached frames are readable without running a simulation and incompatible or corrupted data cannot partially overwrite cloth

### Requirement: Verified restart
The add-on SHALL support resuming a compatible PDNewton recording at a cached frame while retaining the earlier poses.

#### Scenario: Resume between checkpoints
- **WHEN** the selected frame lies after its nearest valid checkpoint
- **THEN** the solver restores dynamic state, replays the intervening frames and records from the following frame

#### Scenario: Invalid starting point
- **WHEN** the frame is missing, stale, incompatible or lacks a usable checkpoint
- **THEN** resume reports the reason and does not replace any samples
