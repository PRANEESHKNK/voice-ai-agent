// MongoDB queries for the demo.
// Docker:  docker compose exec -T mongo mongosh --quiet voice_agent < scripts/mongo_queries.js

// 1. Cases sent to a human, urgent cases first
db.human_escalations.find(
  { status: "open" },
  { _id: 0, customer_name: 1, priority: 1, code: 1, reason: 1, held_slot: 1 }
).sort({ priority: -1, created_at: -1 })

// 2. One saved transcript with its execution path
db.call_transcripts.findOne({ outcome: "human_handoff" })

// 3. The latest agent decisions with their one-line reasons
db.agent_decisions.find({}, { _id: 0, customer_id: 1, decision: 1, reason: 1 }).sort({ created_at: -1 }).limit(10)

// 4. Why cases go to a human
db.human_escalations.aggregate([
  { $group: { _id: "$code", cases: { $sum: 1 } } },
  { $sort: { cases: -1 } }
])
