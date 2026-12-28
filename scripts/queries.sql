-- PostgreSQL queries for the demo.
-- Docker:  docker compose exec -T postgres psql -U voice voice_agent < scripts/queries.sql
-- Times use Asia/Kolkata, so CURRENT_DATE is the same day as in the application.
SET timezone = 'Asia/Kolkata';

\echo '1. Tomorrow''s schedule by technician'
SELECT t.name                                   AS technician,
       a.time_slot,
       COALESCE(c.name, '- free -')             AS customer,
       v.appliance,
       v.address_landmark                       AS landmark,
       COALESCE(s.status, 'free')               AS slot_status,
       v.status                                 AS visit_status
FROM technicians t
JOIN technician_availability a ON a.technician_id = t.id
LEFT JOIN technician_schedule s
       ON (s.technician_id, s.visit_date, s.time_slot) = (a.technician_id, a.visit_date, a.time_slot)
LEFT JOIN appointments v ON v.id = s.appointment_id
LEFT JOIN customers c    ON c.id = v.customer_id
WHERE a.visit_date = CURRENT_DATE + 1
ORDER BY t.name, a.time_slot;

\echo '2. The same schedule, one row for each technician'
SELECT t.name AS technician,
       COUNT(*)                                       AS jobs,
       COUNT(*) FILTER (WHERE s.status = 'confirmed') AS confirmed,
       STRING_AGG(s.time_slot || ' ' || c.name, ', ' ORDER BY s.time_slot) AS visits
FROM technician_schedule s
JOIN technicians t  ON t.id = s.technician_id
JOIN appointments v ON v.id = s.appointment_id
JOIN customers c    ON c.id = v.customer_id
WHERE s.visit_date = CURRENT_DATE + 1
GROUP BY t.name
ORDER BY t.name;

\echo '3. Every customer response, including wrong keys and silence'
SELECT r.created_at::time(0) AS at, c.name, r.attempt, r.response_type, r.raw_input, r.interpreted_as
FROM call_responses r JOIN customers c ON c.id = r.customer_id
ORDER BY r.id DESC LIMIT 15;

\echo '4. Customers who must not get automated calls'
SELECT c.id, c.name, d.customer_words, d.created_at FROM do_not_call d JOIN customers c ON c.id = d.customer_id;

\echo '5. Proof: the database refuses a double booking (an error is expected here)'
INSERT INTO technician_schedule (technician_id, visit_date, time_slot, appointment_id, status)
SELECT technician_id, visit_date, time_slot, appointment_id, 'held' FROM technician_schedule LIMIT 1;
