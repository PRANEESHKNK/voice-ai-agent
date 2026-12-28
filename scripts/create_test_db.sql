-- Docker runs this once, when the PostgreSQL volume is created. Pytest needs its own database.
CREATE DATABASE voice_agent_test OWNER voice;
