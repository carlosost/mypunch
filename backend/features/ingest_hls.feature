Feature: Inbox scan and HLS transcode pipeline
  Videos are pre-placed in the inbox folder by an external process (ADR-002).
  Scanning registers them and enqueues transcode jobs (ADR-003); the worker
  produces HLS output through the provider interfaces (ADR-001).

  Scenario: New mp4 in the inbox is registered and queued
    Given the inbox contains a file "jab-cross-drill.mp4"
    And no video is registered for "jab-cross-drill.mp4"
    When a scan is requested
    Then a video "Jab Cross Drill" exists with status "pending"
    And exactly one transcode job with status "queued" exists for that video

  Scenario: Re-scanning is idempotent
    Given the inbox contains a file "jab-cross-drill.mp4"
    And a video is already registered for "jab-cross-drill.mp4"
    When a scan is requested
    Then no new video is created
    And no new transcode job is created

  Scenario: QuickTime clips are accepted (ADR-002 amendment 2026-07-31)
    Given the inbox contains a file "manopla-combo.MOV"
    When a scan is requested
    Then a video exists for "manopla-combo.MOV" with status "pending"

  Scenario: Non-video files are ignored
    Given the inbox contains a file "notes.txt"
    When a scan is requested
    Then no video is registered for "notes.txt"

  Scenario: Worker transcodes a queued job to HLS
    Given a video with status "pending" and a queued transcode job
    When the worker claims and runs the job
    Then the transcoder is invoked with the video source path
    And the video status becomes "ready"
    And the video hls_playlist_key is "hls/<video_id>/index.m3u8"
    And the job status becomes "done"

  Scenario: Transcode failure is recorded, not swallowed
    Given a video with status "pending" and a queued transcode job
    And the transcoder fails with "ffmpeg exited 1"
    When the worker claims and runs the job
    Then the job status becomes "failed" with error message "ffmpeg exited 1"
    And the video status becomes "failed"

  Scenario: Playback URL for a ready video on local storage
    Given a ready video with hls_playlist_key "hls/abc/index.m3u8"
    And the storage provider returns no public URL
    When the video detail is requested
    Then playback_url is "/v1/hls/<video_id>/index.m3u8"

  Scenario: Playback URL for a ready video on cloud storage
    Given a ready video with hls_playlist_key "hls/abc/index.m3u8"
    And the storage provider returns a public URL "https://cdn.example/x.m3u8"
    When the video detail is requested
    Then playback_url is "https://cdn.example/x.m3u8"

  Scenario: Streaming a segment of a video that is not ready
    Given a video with status "pending"
    When a HLS file is requested for that video
    Then the response is 409 with error code "NOT_READY"
