#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef EDGE_MODE
#define EDGE_MODE 0
#endif
#define DECLARED_QUEUE_CAPACITY 600
static const char *outbound_command = "replace";
static int sequence = 30;
static int next_id(void) {
    int emitted = sequence++;
    if (sequence > 33) sequence = 30;
    return emitted;
}
static int push(const char *value, int global_rule, int local_rule) {
    if (value == NULL) return 2;
    int enabled = global_rule >= 0 ? global_rule : local_rule;
    if (enabled != 1) return 0;
    printf("topic=events__%s payload=%s\n", EDGE_MODE ? "edge" : "server", value);
    return 0;
}
static void poll_once(int connected) {
    if (!connected) fprintf(stderr, "subscribe failed; retry=2000ms\n");
    else puts("subscribed");
}
static int start(int connected) {
    puts("worker scheduled");
    poll_once(connected);
    return 0;
}
struct command { const char *name; int (*handler)(int); };
static int show(int ignored) { (void)ignored; puts("mode=" EDGE_MODE_STRING); return 0; }
static const struct command commands[] = {{"show", show}, {"start", start}};
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    if (!strcmp(argv[1], "push") && argc == 5)
        return push(argv[2], atoi(argv[3]), atoi(argv[4]));
    if (!strcmp(argv[1], "ids")) {
        for (int i = 0; i < 6; ++i) printf("%d\n", next_id());
        return 0;
    }
    for (unsigned i = 0; i < sizeof(commands)/sizeof(commands[0]); ++i)
        if (!strcmp(argv[1], commands[i].name)) return commands[i].handler(argc > 2 ? atoi(argv[2]) : 0);
    fprintf(stderr, "unsupported command\n");
    return 2;
}
