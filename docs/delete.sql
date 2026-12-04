BEGIN;

DELETE FROM question_usage
WHERE adventure_id IN (
    SELECT id FROM adventures
    WHERE phone_number = '+447850030537'
      AND (
          LOWER(TRIM(player_name)) = 'robert'
          OR (id = 4 AND (player_name IS NULL OR TRIM(player_name) = ''))
      )
);

DELETE FROM episode_completions
WHERE adventure_id IN (
    SELECT id FROM adventures
    WHERE phone_number = '+447850030537'
      AND (
          LOWER(TRIM(player_name)) = 'robert'
          OR (id = 4 AND (player_name IS NULL OR TRIM(player_name) = ''))
      )
);

DELETE FROM adventures
WHERE phone_number = '+447850030537'
  AND (
      LOWER(TRIM(player_name)) = 'robert'
      OR (id = 4 AND (player_name IS NULL OR TRIM(player_name) = ''))
  );

COMMIT;