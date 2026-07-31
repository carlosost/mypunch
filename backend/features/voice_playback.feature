Feature: Hands-free voice-controlled playback (ADR-009)
  The trainer wears gloves; the app listens continuously and never requires touch.

  Scenario: Pause while playing
    Given a video is playing
    When the user says "pause"
    Then playback is paused

  Scenario: Resume with play
    Given a video is paused
    When the user says "play"
    Then playback resumes

  Scenario: Rewind jumps back five seconds
    Given a video is playing at 42.0 seconds
    When the user says "rewind"
    Then the playback position becomes 37.0 seconds

  Scenario: Rewind with a spoken amount (ADR-009 amendment 2026-07-31)
    Given a video is playing at 42.0 seconds
    When the user says "rewind 10"
    Then the playback position becomes 32.0 seconds

  Scenario: Interim then final transcript of one utterance nets one jump
    Given a video is playing at 42.0 seconds
    When the recognizer emits interim "rewind" then final "rewind 10" within 2.5 seconds
    Then the playback position becomes 32.0 seconds
    # not 27.0 — the explicit amount amends the interim jump, never stacks on it

  Scenario: Rewind clamps at the start
    Given a video is playing at 2.0 seconds
    When the user says "rewind"
    Then the playback position becomes 0.0 seconds

  Scenario: Forward jumps ahead five seconds
    Given a video is playing at 42.0 seconds
    When the user says "forward"
    Then the playback position becomes 47.0 seconds

  Scenario: Faster raises rate by a quarter, capped at 2x
    Given the playback rate is 1.75
    When the user says "faster"
    Then the playback rate becomes 2.0
    When the user says "faster"
    Then the playback rate remains 2.0

  Scenario: Normal resets the rate to 1x from any speed (ADR-009 amendment 2026-07-31)
    Given the playback rate is 1.75
    When the user says "normal"
    Then the playback rate becomes 1.0
    Given the playback rate is 0.5
    When the user says "normal speed"
    Then the playback rate becomes 1.0

  Scenario: Slower lowers rate by a quarter, floored at 0.5x
    Given the playback rate is 0.75
    When the user says "slower"
    Then the playback rate becomes 0.5
    When the user says "slower"
    Then the playback rate remains 0.5

  Scenario: Exit returns to the video library (ADR-009 amendment 2026-07-31)
    Given a video is playing at 42.0 seconds
    When the user says "exit"
    Then the watch position 42.0 is recorded
    And the app returns to the video library

  Scenario: Back never exits — it rewinds
    Given a video is playing
    When the user says "go back"
    Then the playback position moves back five seconds
    And the app stays on the player screen

  Scenario: One utterance never fires twice
    Given a video is playing at 42.0 seconds
    When the recognizer emits interim "rewind" and final "rewind" within 900 ms
    Then exactly one rewind is applied

  Scenario: Recognition restarts after the OS ends the session
    Given continuous listening is active
    When the speech session ends
    Then recognition is restarted automatically

  Scenario: Elapsed time counter (added 2026-07-31)
    Given a video is playing at 427.0 seconds of a 900 second clip
    Then the counter at the bottom of the screen reads "07:07 / 15:00"

  Scenario: Counter shows no garbage before the video reports its length
    Given the player has not yet loaded video metadata
    Then the counter reads "00:00 / 00:00"

  Scenario: Screen stays awake during a session
    Given the player screen is mounted
    Then the device keep-awake lock is held until the screen unmounts
