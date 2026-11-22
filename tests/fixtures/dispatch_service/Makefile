CC ?= cc
CFLAGS ?= -std=c11 -Wall -Wextra
all: relay
relay: src/relay.c
	$(CC) $(CFLAGS) -DEDGE_MODE=1 -DEDGE_MODE_STRING='"edge"' $< -o $@
check: relay
	python3 tests/smoke.py
clean:
	rm -f relay
