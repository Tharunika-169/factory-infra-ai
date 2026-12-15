# Several sensors frozen together
Symptoms: several monitoring sensors frozen together, neighbours also frozen, same readings repeated on more than one sensor at once, shared communication loss.
Likely causes: gateway or network down, communication lost so the last value repeats, PLC offline, shared power supply failure.
Steps:
1. Check the gateway, network switch and PLC that serve these sensors.
2. Check power to the shared cabinet or I/O card.
3. Treat all affected readings as unknown until communication is restored.
