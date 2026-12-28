# Three-minute demo script

**Before you record**
1. Start the databases, backend and frontend. Choose **Reset demo data**.
2. Open two terminals: one in the project folder, one with `docker compose exec mongo mongosh voice_agent`.
3. Run `docker compose cp scripts/queries.sql postgres:/tmp/q.sql`.
4. Open the simulator and expand **Example replies**. Practise once: the calls take most of the time.

| Time | Show | Say |
|---|---|---|
| 0:00 | Dashboard | "Ten visits are booked for tomorrow. Three agents in one LangGraph call the customers, collect details and build the schedule." |
| 0:15 | **Asha Verma (C001):** `7`, then `1`, `My washing machine is not draining`, `Near City Mall`, `yes` | "Case 1: a wrong key is saved, and the agent asks again. Then free text becomes JSON, and the visit is booked." |
| 0:45 | **Rohit Mehta (C002):** No answer. **Meena Iyer (C003):** `1`, `Actually, I will not be home`, `2` | "Case 2: silence never confirms a visit. Case 3: the earlier yes is removed. The free slot goes to the waiting list." |
| 1:10 | **Farah Khan (C005):** `3`, `Come sometime after lunch, maybe`, `2 to 4 PM`, `Not heating`, `Near City Mall` | "Case 4: a vague time is not guessed. Case 5: that slot is full, so it offers open ones." |
| 1:35 | **Vikram Singh (C006):** `1`, `मशीन में से जलने की बदबू आ रही है` | "Case 6: a burning smell in Hindi. Safety advice, no booking, urgent handoff." |
| 1:50 | **Lakshmi Nair (C007):** `How much will the repair cost?` **Arjun Das (C008):** `Do not call me again`, then call him again | "Case 7: no confirmed price, so no invented price. Case 8: the second call is blocked." |
| 2:10 | Agent workflow, choose the C006 call | "This is the real compiled graph. The Decision Agent was skipped." |
| 2:20 | Technician schedule, **Build schedule** | "Every decision has a one-line reason." |
| 2:30 | Terminal 1: `docker compose exec postgres psql -U voice voice_agent -f /tmp/q.sql` | "The schedule in PostgreSQL. The last query tries a double booking, and the database refuses it." |
| 2:42 | Terminal 2: paste queries 1 and 2 from `scripts/mongo_queries.js` | "In MongoDB: the cases sent to a human, and one saved transcript." |
| 2:52 | LangSmith traces | "One successful and one failed trace. Thank you." |

The time is tight. If you go over, record the calls at normal speed and cut the pauses.
