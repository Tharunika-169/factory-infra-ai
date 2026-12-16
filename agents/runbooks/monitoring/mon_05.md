# Data pipeline lag
Symptoms: Data pipeline ingestion lag high above, sudden jump spike, persistent still abnormal.
Likely causes: ingestion backlog, slow database, network congestion.
Steps:
1. Check the ingestion service queue.
2. Check database load.
3. Restart the consumer if stuck.
