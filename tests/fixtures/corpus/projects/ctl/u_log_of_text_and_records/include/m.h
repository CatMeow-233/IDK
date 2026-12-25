#ifndef M_H
#define M_H
#include <stdbool.h>
#include <stddef.h>
struct event {
    unsigned id;
    unsigned length;
};
struct log {
    unsigned char *bytes;
    size_t used;
    size_t room;
};
bool log_write(struct log *l, const void *data, size_t size);
bool log_event(struct log *l, unsigned id, const char *text);
#endif
